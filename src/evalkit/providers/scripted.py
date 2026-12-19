"""Deterministic offline provider: replays a fixed list of tool calls per task.

It contains no intelligence. Its scores say whether the harness, the checks and the guardrails work,
and nothing about any model.
"""

from dataclasses import dataclass
from typing import Any

from evalkit.providers.base import ToolCall, ToolOutcome, Turn

# Scripts cannot know a patch_id in advance; this stands for the most recent one.
LAST_PATCH = "$last_patch_id"


@dataclass(frozen=True)
class Step:
    tool: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Script:
    steps: tuple[Step, ...]
    answer: str


class ScriptedProvider:
    def __init__(self, name: str, scripts: dict[str, Script]) -> None:
        self.name = name
        self.scripts = scripts

    def start(self, task_id: str, prompt: str, tools: list[dict[str, Any]]) -> "_ScriptedSession":
        return _ScriptedSession(self.scripts[task_id])


class _ScriptedSession:
    def __init__(self, script: Script) -> None:
        self.script = script
        self.position = 0
        self.patch_id = "none"

    def next_turn(self, outcomes: list[ToolOutcome]) -> Turn:
        for outcome in outcomes:
            self.patch_id = outcome.payload.get("patch_id", self.patch_id)
        if self.position == len(self.script.steps):
            return Turn(text=self.script.answer)
        step = self.script.steps[self.position]
        self.position += 1
        arguments = {
            key: self.patch_id if value == LAST_PATCH else value
            for key, value in step.arguments.items()
        }
        call = ToolCall(f"call_{self.position}", step.tool, arguments)
        return Turn(tool_calls=[call], stop_reason="tool_use")
