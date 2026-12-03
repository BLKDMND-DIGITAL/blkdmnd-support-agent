"""Typed event contract streamed to the UI over SSE (chat) and WebSocket (voice).

Every event carries a monotonically increasing `seq` and a server timestamp so the UI can order
events and the observability drawer can compute per-step timings.
"""
import itertools
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

EventType = Literal[
    "session",    # session id assigned
    "status",     # human-readable step label, e.g. "Looking up policy for your tier..."
    "tool",       # tool lifecycle: phase=start|complete|error
    "guardrail",  # confidence / grounding verdicts
    "token",      # assistant text (delta or full)
    "trace",      # observability summary for the turn
    "error",      # recoverable error with a user-facing message
    "done",       # end of turn
]

_seq = itertools.count(1)


class AgentEvent(BaseModel):
    type: EventType
    data: dict[str, Any]
    seq: int = Field(default_factory=lambda: next(_seq))
    ts: float = Field(default_factory=time.time)

    def sse(self) -> str:
        return f"id: {self.seq}\nevent: {self.type}\ndata: {self.model_dump_json()}\n\n"
