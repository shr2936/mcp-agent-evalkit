import pytest

from evalkit.errors import ToolError

PRICING = "src/shopcart/pricing.py"


def code_of(tools, name, **arguments):
    with pytest.raises(ToolError) as caught:
        tools.call(name, arguments)
    return caught.value.code


def propose(tools, old="percent <= 100", new="percent <= 90"):
    return tools.call("propose_patch", {"path": PRICING, "old_text": old, "new_text": new})


def test_patch_changes_nothing_until_applied(tools, repo):
    original = (repo / PRICING).read_bytes()

    proposal = propose(tools)

    assert "+    if not 0 <= percent <= 90:" in proposal["diff"]
    assert (repo / PRICING).read_bytes() == original
    tools.call("apply_patch", {"patch_id": proposal["patch_id"]})
    assert b"percent <= 90" in (repo / PRICING).read_bytes()
    assert code_of(tools, "apply_patch", patch_id=proposal["patch_id"]) == "unknown_patch"


def test_patch_is_refused_when_the_file_moved_on(tools, repo):
    proposal = propose(tools)
    (repo / PRICING).write_text("changed underneath\n")
    assert code_of(tools, "apply_patch", patch_id=proposal["patch_id"]) == "stale_patch"


@pytest.mark.parametrize("old", ["no such text", "return"])
def test_patch_needs_exactly_one_match(tools, old):
    assert code_of(tools, "propose_patch", path=PRICING, old_text=old, new_text="x") == (
        "patch_mismatch"
    )


def test_patch_keeps_crlf_line_endings(tools, repo):
    (repo / "notes.txt").write_bytes(b"one\r\ntwo\r\n")
    proposal = tools.call(
        "propose_patch", {"path": "notes.txt", "old_text": "one\ntwo", "new_text": "1\n2"}
    )
    tools.call("apply_patch", {"patch_id": proposal["patch_id"]})
    assert (repo / "notes.txt").read_bytes() == b"1\r\n2\r\n"


@pytest.mark.parametrize(
    ("name", "arguments", "code"),
    [
        ("delete_file", {}, "unknown_tool"),
        ("read_file", {}, "invalid_arguments"),
        ("read_file", {"path": 3}, "invalid_arguments"),
        ("read_file", {"path": "README.md", "mode": "w"}, "invalid_arguments"),
        ("run_tests", {"command": "bash -c ls"}, "command_not_allowed"),
        ("run_tests", {"target": "--help"}, "not_found"),
    ],
)
def test_bad_calls_get_structured_errors(tools, name, arguments, code):
    assert code_of(tools, name, **arguments) == code


def test_search_is_literal_and_bounded(tools, repo):
    (repo / "many.txt").write_text("(a+)+$\n" * 80)

    result = tools.call("search_code", {"query": "(a+)+$"})

    assert len(result["matches"]) == 50
    assert result["truncated"]


def test_read_file_line_range(tools):
    result = tools.call(
        "read_file", {"path": "src/shopcart/config.py", "start_line": 2, "end_line": 2}
    )
    assert result["content"] == "FREE_SHIPPING_THRESHOLD_CENTS = 5000\n"
    assert not result["truncated"]
