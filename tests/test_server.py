"""End to end: a real server process, spoken to over stdio by the MCP client."""

import sys

import pytest
from mcp import Client, StdioServerParameters

PRICING = "src/shopcart/pricing.py"


@pytest.mark.anyio
async def test_stdio_server_edits_a_copy_and_reports_errors(repo):
    original = (repo / PRICING).read_bytes()
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "evalkit.server", "--repo", str(repo)]
    )
    async with Client(params) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert names == {
            "list_files",
            "search_code",
            "read_file",
            "propose_patch",
            "apply_patch",
            "run_tests",
        }

        refused = await client.call_tool("read_file", {"path": "../outside/secret.txt"})
        assert refused.is_error
        assert refused.structured_content["error"]["code"] == "path_outside_workspace"

        patch = await client.call_tool(
            "propose_patch",
            {"path": PRICING, "old_text": "percent <= 100", "new_text": "percent <= 90"},
        )
        await client.call_tool("apply_patch", {"patch_id": patch.structured_content["patch_id"]})
        read = await client.call_tool("read_file", {"path": PRICING})
        assert "percent <= 90" in read.structured_content["content"]

        tests = await client.call_tool("run_tests", {})
        assert not tests.is_error
        assert tests.structured_content["passed"]

    assert (repo / PRICING).read_bytes() == original
