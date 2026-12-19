"""The real SDK against a fake HTTP transport: request shape and response handling, offline."""

import json

import pytest

anthropic = pytest.importorskip("anthropic")
httpx2 = pytest.importorskip("httpx2")

from evalkit.providers.anthropic_provider import AnthropicProvider  # noqa: E402
from evalkit.providers.base import ToolOutcome  # noqa: E402

TOOLS = [{"name": "read_file", "description": "d", "input_schema": {"type": "object"}}]
TOOL_USE = {"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {"path": "a.py"}}


def provider_replying(*replies):
    requests = []
    queue = list(replies)

    def handler(request):
        requests.append((request, json.loads(request.content)))
        content, stop_reason = queue.pop(0)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-5",
                "content": content,
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 100},
            },
        )

    client = anthropic.Anthropic(
        api_key="test-only",
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return AnthropicProvider(client), requests


def test_tool_round_trip():
    thinking = {"type": "thinking", "thinking": "", "signature": "opaque"}
    provider, requests = provider_replying(
        ([thinking, TOOL_USE], "tool_use"), ([{"type": "text", "text": "42"}], "end_turn")
    )
    session = provider.start("t", "question?", TOOLS)

    first = session.next_turn([])
    second = session.next_turn([ToolOutcome("toolu_1", {"content": "x"}, is_error=False)])

    assert [(c.name, c.arguments) for c in first.tool_calls] == [("read_file", {"path": "a.py"})]
    assert first.usage.cost_usd == pytest.approx((1000 * 4 + 100 * 20) / 1e6)
    assert (second.text, second.tool_calls) == ("42", [])

    request, body = requests[1]
    assert body["model"] == "claude-opus-5-5"
    assert body["output_config"] == {"effort": "medium"}
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in request.headers["anthropic-beta"]
    # Thinking blocks go back untouched, followed by one user message holding the results.
    assert body["messages"][1]["content"][0] == thinking
    assert body["messages"][2]["content"][0]["tool_use_id"] == "toolu_1"


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
def test_tool_calls_from_an_unfinished_turn_are_not_executed(stop_reason):
    provider, _ = provider_replying(([TOOL_USE], stop_reason))

    turn = provider.start("t", "q", TOOLS).next_turn([])

    assert turn.tool_calls == []
    assert turn.stop_reason == stop_reason
