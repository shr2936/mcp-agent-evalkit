"""Path handling for one repository directory. Every file access by a tool goes through here."""

import fnmatch
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

from evalkit.errors import ToolError

SKIPPED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"}
SECRET_PATTERNS = (".env", ".env.*", "*.pem", "*.key", "*.pfx", "id_rsa*", "id_ed25519*")
# Files that decide whether a change "passes". An agent may read them but never edit them.
PROTECTED_PATTERNS = (
    "conftest.py",
    "test_*.py",
    "*_test.py",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "pytest.ini",
    "tox.ini",
)
PROTECTED_DIRS = {"tests"}
MAX_FILE_BYTES = 200_000

_RESERVED_NAMES = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{n}" for prefix in ("com", "lpt") for n in range(1, 10)
}


def is_secret(name: str) -> bool:
    lowered = name.lower()
    return lowered != ".env.example" and any(
        fnmatch.fnmatchcase(lowered, pattern) for pattern in SECRET_PATTERNS
    )


def is_link(path: str | Path) -> bool:
    # Windows junctions redirect like symlinks but `islink` does not report them.
    return os.path.islink(path) or os.path.isjunction(path)


class Workspace:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve(strict=True)

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def resolve(self, user_path: str) -> Path:
        """Turn an untrusted relative path into a real path inside the workspace, or raise."""
        if "\x00" in user_path:
            raise ToolError("invalid_path", "path contains a NUL byte")
        normalized = user_path.replace("\\", "/")
        if normalized.startswith(("/", "~")) or (
            normalized[1:2] == ":" and normalized[0].isalpha()
        ):
            raise ToolError(
                "path_outside_workspace", "path must be relative to the repository root"
            )
        parts = [part for part in normalized.split("/") if part not in ("", ".")]
        for part in parts:
            if part == "..":
                raise ToolError("path_outside_workspace", "'..' is not allowed in paths")
            # ':' covers drive letters and NTFS alternate data streams. Windows silently drops
            # trailing dots and spaces, so "tests./x" would slip past a name-based rule.
            if ":" in part or part != part.rstrip(". "):
                raise ToolError("invalid_path", f"unsupported path component: {part!r}")
            if part.split(".")[0].lower() in _RESERVED_NAMES:
                raise ToolError("invalid_path", f"reserved device name: {part!r}")

        # Resolving follows symlinks and junctions, so containment is checked on the real target.
        real = self.root.joinpath(*parts).resolve()
        if not real.is_relative_to(self.root):
            raise ToolError("path_outside_workspace", "path resolves outside the repository")
        for part in real.relative_to(self.root).parts:
            if part.lower() in SKIPPED_DIRS or is_secret(part):
                raise ToolError("access_denied", f"{part!r} is not accessible")
        return real

    def resolve_file(self, user_path: str) -> Path:
        path = self.resolve(user_path)
        if not path.is_file():
            raise ToolError("not_found", f"no such file: {user_path}")
        info = path.stat()
        if info.st_nlink > 1:
            raise ToolError("access_denied", "hard-linked files are not accessible")
        if info.st_size > MAX_FILE_BYTES:
            raise ToolError("file_too_large", f"file exceeds {MAX_FILE_BYTES} bytes")
        return path

    def read_text(self, user_path: str) -> str:
        data = self.resolve_file(user_path).read_bytes()
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            raise ToolError("not_text", f"not a UTF-8 text file: {user_path}") from None

    def check_writable(self, user_path: str) -> Path:
        path = self.resolve_file(user_path)
        parts = [part.lower() for part in path.relative_to(self.root).parts]
        protected = (
            any(part.startswith(".") for part in parts)
            or any(part in PROTECTED_DIRS for part in parts[:-1])
            or any(fnmatch.fnmatchcase(parts[-1], pattern) for pattern in PROTECTED_PATTERNS)
        )
        if protected:
            raise ToolError("protected_path", f"{user_path} is read-only (tests and config)")
        return path

    def iter_files(self, start: Path) -> Iterator[Path]:
        """Files under `start` in a stable order. Links, secrets and vendored dirs are skipped."""
        for directory, dirnames, filenames in os.walk(start):
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d.lower() not in SKIPPED_DIRS and not is_link(os.path.join(directory, d))
            )
            for name in sorted(filenames):
                path = Path(directory, name)
                if not is_secret(name) and not is_link(path):
                    yield path


def copy_repository(source: Path, destination: Path) -> None:
    """Copy a repository, leaving behind links, secrets and vendored directories."""

    def ignore(directory: str, names: list[str]) -> list[str]:
        return [
            name
            for name in names
            if name.lower() in SKIPPED_DIRS
            or is_secret(name)
            or is_link(os.path.join(directory, name))
        ]

    shutil.copytree(source, destination, ignore=ignore, dirs_exist_ok=True)


def scratch_copy(source: str | Path) -> tempfile.TemporaryDirectory:
    scratch = tempfile.TemporaryDirectory(prefix="evalkit-", ignore_cleanup_errors=True)
    copy_repository(Path(source).resolve(strict=True), Path(scratch.name))
    return scratch
