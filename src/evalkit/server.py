"""MCP server exposing the repository tools over stdio."""

import argparse
import json
import logging
import sys
from pathlib import Path

import anyio
import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from evalkit.errors import ToolError
from evalkit.tools import TOOL_SPECS, RepoTools
from evalkit.workspace import Workspace, scratch_copy

log = logging.getLogger("evalkit.server")


def _result(payload: dict, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload))],
        structured_content=payload,
        is_error=is_error,
    )


def build_server(tools: RepoTools) -> Server:
    async def list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=spec.name,
                    description=spec.description,
                    input_schema=spec.schema,
                    annotations=types.ToolAnnotations(
                        read_only_hint=spec.read_only, open_world_hint=False
                    ),
                )
                for spec in TOOL_SPECS
            ]
        )

    async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            payload = await anyio.to_thread.run_sync(
                tools.call, params.name, params.arguments or {}
            )
        except ToolError as exc:
            return _result({"error": {"code": exc.code, "message": exc.message}}, is_error=True)
        except Exception:
            log.exception("tool %s failed", params.name)
            error = {"code": "internal_error", "message": "the tool failed; see server logs"}
            return _result({"error": error}, is_error=True)
        return _result(payload)

    return Server("evalkit-repo", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve(tools: RepoTools) -> None:
    server = build_server(tools)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="repository to expose")
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="edit the directory itself instead of a throwaway copy",
    )
    parser.add_argument("--test-timeout", type=float, default=30.0, metavar="SECONDS")
    args = parser.parse_args(argv)
    # stdout carries the protocol, so logs go to stderr.
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(name)s: %(message)s")
    logging.getLogger("mcp").setLevel(logging.WARNING)
    if not args.repo.is_dir():
        parser.error(f"not a directory: {args.repo}")

    scratch = None if args.in_place else scratch_copy(args.repo)
    try:
        workspace = Workspace(scratch.name if scratch else args.repo)
        log.info("serving %s", workspace.root)
        anyio.run(serve, RepoTools(workspace, args.test_timeout))
    finally:
        if scratch:
            scratch.cleanup()


if __name__ == "__main__":
    main()
