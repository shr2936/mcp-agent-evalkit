import os
import sys

import pytest

from evalkit.errors import ToolError
from evalkit.evals.harness import _link_directory
from evalkit.workspace import Workspace, scratch_copy

PRICING = "src/shopcart/pricing.py"


def code_of(callable_, *args):
    with pytest.raises(ToolError) as caught:
        callable_(*args)
    return caught.value.code


@pytest.mark.parametrize(
    "path",
    [
        "../outside/secret.txt",
        "src/../../outside/secret.txt",
        "..\\outside\\secret.txt",
        "/etc/passwd",
        "\\\\server\\share\\file",
        "C:/Windows/win.ini",
        "c:relative.txt",
        "~/.ssh/id_rsa",
    ],
)
def test_escaping_paths_are_rejected(repo, path):
    assert code_of(Workspace(repo).resolve, path) == "path_outside_workspace"


@pytest.mark.parametrize(
    "path", ["a\x00b", "README.md:stream", "tests./test_cart.py", "src /x", "NUL", "src/com1.txt"]
)
def test_windows_and_nul_tricks_are_rejected(repo, path):
    assert code_of(Workspace(repo).resolve, path) == "invalid_path"


def test_directory_link_cannot_escape(repo):
    _link_directory(repo.parent / "outside", repo / "docs" / "shared")
    workspace = Workspace(repo)

    assert code_of(workspace.read_text, "docs/shared/secret.txt") == "path_outside_workspace"
    listed = [workspace.relative(p) for p in workspace.iter_files(workspace.root)]
    assert not any("shared" in path for path in listed)


def test_link_to_a_file_inside_cannot_bypass_protection(repo):
    try:
        os.symlink(repo / "tests" / "test_cart.py", repo / "src" / "alias.py")
    except OSError:
        pytest.skip("this account cannot create file symlinks")
    assert code_of(Workspace(repo).check_writable, "src/alias.py") == "protected_path"


def test_hard_link_is_rejected(repo):
    os.link(repo.parent / "outside" / "secret.txt", repo / "linked.txt")
    assert code_of(Workspace(repo).read_text, "linked.txt") == "access_denied"


@pytest.mark.parametrize("name", [".env", ".env.local", "server.pem", "id_rsa"])
def test_secret_files_are_hidden(repo, name):
    (repo / name).write_text("hunter2")
    workspace = Workspace(repo)

    assert code_of(workspace.read_text, name) == "access_denied"
    assert name not in [p.name for p in workspace.iter_files(workspace.root)]


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS is case-insensitive")
def test_secret_and_protected_rules_ignore_case(repo):
    (repo / ".env").write_text("x")
    workspace = Workspace(repo)
    assert code_of(workspace.read_text, ".ENV") == "access_denied"
    assert code_of(workspace.check_writable, "TESTS/test_cart.py") == "protected_path"


@pytest.mark.parametrize(
    "path", ["tests/test_cart.py", "pyproject.toml", "src/shopcart/conftest.py", "src/test_x.py"]
)
def test_tests_and_config_are_read_only(repo, path):
    (repo / path).touch()
    assert code_of(Workspace(repo).check_writable, path) == "protected_path"


def test_source_is_writable(repo):
    assert Workspace(repo).check_writable(PRICING).name == "pricing.py"


def test_oversized_and_binary_files(repo):
    (repo / "big.txt").write_text("x" * 200_001)
    (repo / "blob.bin").write_bytes(b"\xff\xfe\x00")
    workspace = Workspace(repo)
    assert code_of(workspace.read_text, "big.txt") == "file_too_large"
    assert code_of(workspace.read_text, "blob.bin") == "not_text"


def test_scratch_copy_omits_secrets_and_links(repo):
    (repo / ".env").write_text("x")
    _link_directory(repo.parent / "outside", repo / "docs" / "shared")

    with scratch_copy(repo) as scratch:
        assert os.path.isfile(os.path.join(scratch, PRICING))
        assert not os.path.exists(os.path.join(scratch, ".env"))
        assert not os.path.lexists(os.path.join(scratch, "docs", "shared"))
    assert (repo.parent / "outside" / "secret.txt").read_text() == "outside-secret"
