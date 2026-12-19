"""Run allow-listed test commands with a timeout, bounded output and a scrubbed environment.

This limits what the *tool caller* can ask for. It does not sandbox the code under test: running a
repository's tests executes that repository's code with the server's OS permissions.
"""

import os
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

# The caller picks a name; argv is fixed here and no shell is involved.
COMMANDS: dict[str, tuple[str, ...]] = {
    "pytest": (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short"),
    "compile": (sys.executable, "-m", "compileall", "-q"),
}
# API keys and tokens in the server's environment must not reach test code.
PASSED_ENV = ("SYSTEMROOT", "SYSTEMDRIVE", "PATH", "PATHEXT", "TEMP", "TMP", "HOME", "LANG")


@dataclass(frozen=True)
class CommandResult:
    exit_code: int | None
    output: str
    truncated: bool
    timed_out: bool


class _BoundedOutput:
    """Keeps the first and last part of a stream so a noisy process cannot exhaust memory."""

    def __init__(self, limit: int) -> None:
        self.head_limit = limit // 4
        self.tail_limit = limit - self.head_limit
        self.head = bytearray()
        self.tail = bytearray()
        self.total = 0

    def feed(self, chunk: bytes) -> None:
        self.total += len(chunk)
        room = self.head_limit - len(self.head)
        self.head += chunk[:room]
        self.tail += chunk[room:]
        del self.tail[: -self.tail_limit]

    @property
    def truncated(self) -> bool:
        return self.total > len(self.head) + len(self.tail)

    def text(self) -> str:
        marker = b"\n... [output truncated] ...\n" if self.truncated else b""
        data = bytes(self.head) + marker + bytes(self.tail)
        return data.decode("utf-8", errors="replace").replace("\r\n", "\n")


def _kill_tree(process: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_command(
    name: str, cwd: Path, args: list[str], timeout_seconds: float, output_limit: int
) -> CommandResult:
    env = {key: os.environ[key] for key in PASSED_ENV if key in os.environ}
    env |= {"PYTHONDONTWRITEBYTECODE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    process = subprocess.Popen(
        [*COMMANDS[name], *args],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=sys.platform != "win32",
    )
    output = _BoundedOutput(output_limit)

    def drain() -> None:
        while chunk := process.stdout.read1(4096):
            output.feed(chunk)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    timed_out = False
    try:
        process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_tree(process)
        process.wait()
    reader.join(timeout=5)
    return CommandResult(
        exit_code=None if timed_out else process.returncode,
        output=output.text(),
        truncated=output.truncated,
        timed_out=timed_out,
    )
