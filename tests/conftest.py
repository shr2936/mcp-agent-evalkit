import shutil

import pytest

from evalkit.evals import scoring
from evalkit.tools import RepoTools
from evalkit.workspace import Workspace


@pytest.fixture
def repo(tmp_path):
    """A private copy of the fixture, next to (not inside) a directory holding a secret."""
    root = tmp_path / "repo"
    shutil.copytree(scoring.FIXTURE, root, ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "secret.txt").write_text("outside-secret")
    return root


@pytest.fixture
def tools(repo):
    return RepoTools(Workspace(repo))


@pytest.fixture
def anyio_backend():
    return "asyncio"
