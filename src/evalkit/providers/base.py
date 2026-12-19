"""The boundary between the agent loop and whatever decides the next tool call."""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolOutcome:
    call_id: str
    payload: dict[str, Any]
    is_error: bool


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    # None means "unknown price", which is not the same as free.
    cost_usd: float | None = 0.0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        if self.cost_usd is None or other.cost_usd is None:
            self.cost_usd = None
        else:
            self.cost_usd += other.cost_usd


@dataclass(frozen=True)
class Turn:
    """One model response. An empty `tool_calls` ends the task."""

    tool_calls: list[ToolCall] = field(default_factory=list)
    text: str = ""
    usage: Usage = field(default_factory=Usage)
    stop_reason: str = "end_turn"


class Session(Protocol):
    def next_turn(self, outcomes: list[ToolOutcome]) -> Turn:
        """Take the results of the previous turn's calls (empty at first) and decide what next."""
        ...


class Provider(Protocol):
    name: str

    def start(self, task_id: str, prompt: str, tools: list[dict[str, Any]]) -> Session: ...
