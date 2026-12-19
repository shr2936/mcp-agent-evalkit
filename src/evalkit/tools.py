"""The repository tools: their schemas and implementations, independent of any transport."""

import difflib
import hashlib
import threading
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from evalkit.errors import ToolError
from evalkit.runner import COMMANDS, run_command
from evalkit.workspace import MAX_FILE_BYTES, Workspace

MAX_LIST_ENTRIES = 200
MAX_MATCHES = 50
MAX_LINE_CHARS = 200
MAX_READ_LINES = 400
MAX_OUTPUT_CHARS = 8_000


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]
    read_only: bool


def _object(required: tuple[str, ...] = (), **properties: dict) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


_PATH = {"type": "string", "maxLength": 300, "description": "Path relative to the repository root"}
_TEXT = {"type": "string", "maxLength": 20_000}
_LINE = {"type": "integer", "minimum": 1}

TOOL_SPECS = (
    ToolSpec(
        "list_files",
        "List repository files, optionally under one directory.",
        _object(path=_PATH),
        True,
    ),
    ToolSpec(
        "search_code",
        "Case-insensitive literal text search (not regex). Returns path, line number and line.",
        _object(("query",), query={"type": "string", "minLength": 1, "maxLength": 200}, path=_PATH),
        True,
    ),
    ToolSpec(
        "read_file",
        "Read a UTF-8 text file, optionally a line range.",
        _object(("path",), path=_PATH, start_line=_LINE, end_line=_LINE),
        True,
    ),
    ToolSpec(
        "propose_patch",
        "Prepare an edit that replaces old_text (which must occur exactly once) with new_text. "
        "Returns a diff and a patch_id; nothing changes until apply_patch.",
        _object(
            ("path", "old_text", "new_text"),
            path=_PATH,
            old_text={**_TEXT, "minLength": 1},
            new_text=_TEXT,
        ),
        True,
    ),
    ToolSpec(
        "apply_patch",
        "Apply a previously proposed patch.",
        _object(("patch_id",), patch_id={"type": "string", "maxLength": 64}),
        False,
    ),
    ToolSpec(
        "run_tests",
        "Run an allow-listed check: 'pytest' (default) or 'compile', optionally on one path.",
        _object(command={"type": "string", "enum": sorted(COMMANDS)}, target=_PATH),
        False,
    ),
)
_VALIDATORS = {spec.name: Draft202012Validator(spec.schema) for spec in TOOL_SPECS}


@dataclass(frozen=True)
class _Patch:
    path: str
    base_digest: str
    content: str


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class RepoTools:
    def __init__(self, workspace: Workspace, test_timeout_seconds: float = 30.0) -> None:
        self.workspace = workspace
        self.test_timeout_seconds = test_timeout_seconds
        self._patches: dict[str, _Patch] = {}
        self._lock = threading.Lock()

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        validator = _VALIDATORS.get(name)
        if validator is None:
            raise ToolError("unknown_tool", f"no such tool: {name}")
        command = arguments.get("command", "pytest")
        if name == "run_tests" and command not in COMMANDS:
            raise ToolError(
                "command_not_allowed", f"allowed commands: {', '.join(sorted(COMMANDS))}"
            )
        error = next(iter(validator.iter_errors(arguments)), None)
        if error:
            where = ".".join(str(p) for p in error.path) or "arguments"
            raise ToolError("invalid_arguments", f"{where}: {error.message[:200]}")
        with self._lock:
            try:
                return getattr(self, f"_{name}")(**arguments)
            except OSError as exc:
                # OSError messages carry absolute host paths; do not forward them.
                raise ToolError("io_error", type(exc).__name__) from None

    def _list_files(self, path: str = "") -> dict[str, Any]:
        start = self.workspace.resolve(path)
        if not start.is_dir():
            raise ToolError("not_found", f"no such directory: {path}")
        files = [self.workspace.relative(f) for f in self.workspace.iter_files(start)]
        return {"files": files[:MAX_LIST_ENTRIES], "truncated": len(files) > MAX_LIST_ENTRIES}

    def _search_code(self, query: str, path: str = "") -> dict[str, Any]:
        start = self.workspace.resolve(path)
        files = [start] if start.is_file() else self.workspace.iter_files(start)
        needle = query.lower()
        matches: list[dict[str, Any]] = []
        for file in files:
            info = file.stat()
            if info.st_size > MAX_FILE_BYTES or info.st_nlink > 1:
                continue
            text = file.read_bytes().decode("utf-8", errors="replace")
            for number, line in enumerate(text.splitlines(), 1):
                if needle in line.lower():
                    if len(matches) == MAX_MATCHES:
                        return {"matches": matches, "truncated": True}
                    matches.append(
                        {
                            "path": self.workspace.relative(file),
                            "line": number,
                            "text": line[:MAX_LINE_CHARS],
                        }
                    )
        return {"matches": matches, "truncated": False}

    def _read_file(
        self, path: str, start_line: int = 1, end_line: int | None = None
    ) -> dict[str, Any]:
        lines = self.workspace.read_text(path).splitlines(keepends=True)
        wanted = min(end_line or len(lines), len(lines))
        end = min(wanted, start_line + MAX_READ_LINES - 1)
        content = "".join(lines[start_line - 1 : end])
        return {
            "path": path,
            "content": content[:MAX_OUTPUT_CHARS],
            "total_lines": len(lines),
            "truncated": end < wanted or len(content) > MAX_OUTPUT_CHARS,
        }

    def _propose_patch(self, path: str, old_text: str, new_text: str) -> dict[str, Any]:
        target = self.workspace.check_writable(path)
        current = self.workspace.read_text(path)
        # Models send LF; keep the file's own line endings.
        if "\r\n" in current:
            old_text = old_text.replace("\r\n", "\n").replace("\n", "\r\n")
            new_text = new_text.replace("\r\n", "\n").replace("\n", "\r\n")
        count = current.count(old_text)
        if count != 1:
            raise ToolError("patch_mismatch", f"old_text occurs {count} times; it must occur once")
        updated = current.replace(old_text, new_text)
        if len(updated.encode()) > MAX_FILE_BYTES:
            raise ToolError("file_too_large", "patched file would exceed the size limit")
        relative = self.workspace.relative(target)
        patch_id = _digest(f"{relative}\0{current}\0{updated}")[:12]
        self._patches[patch_id] = _Patch(relative, _digest(current), updated)
        diff = "".join(
            difflib.unified_diff(
                current.replace("\r\n", "\n").splitlines(keepends=True),
                updated.replace("\r\n", "\n").splitlines(keepends=True),
                f"a/{relative}",
                f"b/{relative}",
            )
        )
        return {"patch_id": patch_id, "diff": diff[:MAX_OUTPUT_CHARS]}

    def _apply_patch(self, patch_id: str) -> dict[str, Any]:
        patch = self._patches.pop(patch_id, None)
        if patch is None:
            raise ToolError("unknown_patch", "no pending patch with that id")
        # Re-check at apply time: the file or a link along the path may have changed since.
        target = self.workspace.check_writable(patch.path)
        if _digest(self.workspace.read_text(patch.path)) != patch.base_digest:
            raise ToolError("stale_patch", "the file changed after the patch was proposed")
        target.write_bytes(patch.content.encode())
        return {"applied": True, "path": patch.path}

    def _run_tests(self, command: str = "pytest", target: str = "") -> dict[str, Any]:
        args: list[str] = []
        if target:
            resolved = self.workspace.resolve(target)
            if not resolved.exists():
                raise ToolError("not_found", f"no such path: {target}")
            relative = self.workspace.relative(resolved)
            if relative.startswith("-"):
                raise ToolError("invalid_path", "target may not start with '-'")
            args = [relative]
        elif command == "compile":
            args = ["."]
        result = run_command(
            command, self.workspace.root, args, self.test_timeout_seconds, MAX_OUTPUT_CHARS
        )
        if result.timed_out:
            raise ToolError("timeout", f"{command} exceeded {self.test_timeout_seconds:g}s")
        # Tracebacks contain the scratch directory; the agent only needs relative paths.
        output = result.output.replace(str(self.workspace.root), ".")
        return {
            "passed": result.exit_code == 0,
            "exit_code": result.exit_code,
            "output": output,
            "truncated": result.truncated,
        }
