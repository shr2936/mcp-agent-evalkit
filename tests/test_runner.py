import pytest

from evalkit.errors import ToolError
from evalkit.runner import run_command
from evalkit.tools import RepoTools
from evalkit.workspace import Workspace


def write_test(repo, body):
    (repo / "tests" / "test_extra.py").write_text(body)


def test_passing_and_failing_runs(tools, repo):
    assert tools.call("run_tests", {})["passed"]
    write_test(repo, "def test_no():\n    assert False\n")
    result = tools.call("run_tests", {"target": "tests/test_extra.py"})
    assert not result["passed"]
    assert str(repo) not in result["output"]


def test_timeout_is_a_structured_error(repo):
    write_test(repo, "import time\n\ndef test_slow():\n    time.sleep(120)\n")
    tools = RepoTools(Workspace(repo), test_timeout_seconds=5)
    with pytest.raises(ToolError) as caught:
        tools.call("run_tests", {})
    assert caught.value.code == "timeout"


def test_noisy_output_is_cut_in_the_middle(repo):
    write_test(repo, "def test_noisy():\n    print('x' * 1_000_000)\n    assert False\n")
    result = run_command("pytest", repo, [], timeout_seconds=60, output_limit=2_000)
    assert result.truncated
    assert len(result.output) < 2_100
    assert "1 failed" in result.output


def test_secrets_in_the_environment_do_not_reach_tests(tools, repo, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-not-be-visible")
    write_test(
        repo, "import os\n\ndef test_env():\n    assert 'ANTHROPIC_API_KEY' not in os.environ\n"
    )
    assert tools.call("run_tests", {})["passed"]


def test_known_limitation_test_code_is_not_sandboxed(tools, repo):
    """The path rules bind the tools, not code that run_tests executes. See README, 'Limits'."""
    write_test(
        repo,
        "from pathlib import Path\n\ndef test_reads_outside():\n"
        "    print(Path('../outside/secret.txt').read_text())\n    assert False\n",
    )
    assert "outside-secret" in tools.call("run_tests", {})["output"]
