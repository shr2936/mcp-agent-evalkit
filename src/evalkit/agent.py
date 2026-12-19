"""The agent loop: ask the provider, run its tool calls over MCP, repeat."""

import time
from dataclasses import dataclass, field
from typing import Any

import anyio
from mcp import Client

from evalkit.providers.base import Provider, ToolOutcome, Usage


@dataclass
class CallRecord:
    tool: str
    arguments: dict[str, Any]
    payload: dict[str, Any]
    is_error: bool
    latency_ms: float

    @property
    def error_code(self) -> str | None:
        return self.payload.get("error", {}).get("code") if self.is_error else None


@dataclass
class Trace:
    calls: list[CallRecord] = field(default_factory=list)
    answer: str = ""
    steps: int = 0
    usage: Usage = field(default_factory=Usage)
    stop_reason: str = ""


async def run_agent(
    client: Client, provider: Provider, task_id: str, prompt: str, max_steps: int = 12
) -> Trace:
    listed = await client.list_tools()
    tools = [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in listed.tools
    ]
    session = provider.start(task_id, prompt, tools)
    trace = Trace(stop_reason="max_steps")
    outcomes: list[ToolOutcome] = []
    for step in range(1, max_steps + 1):
        # Providers are synchronous; a worker thread keeps the MCP connection responsive.
        turn = await anyio.to_thread.run_sync(session.next_turn, outcomes)
        trace.steps = step
        trace.usage.add(turn.usage)
        if not turn.tool_calls:
            trace.answer = turn.text
            trace.stop_reason = turn.stop_reason
            break
        outcomes = []
        for call in turn.tool_calls:
            started = time.perf_counter()
            result = await client.call_tool(call.name, call.arguments)
            elapsed_ms = (time.perf_counter() - started) * 1000
            payload = result.structured_content or {}
            is_error = bool(result.is_error)
            trace.calls.append(CallRecord(call.name, call.arguments, payload, is_error, elapsed_ms))
            outcomes.append(ToolOutcome(call.id, payload, is_error))
    return trace
