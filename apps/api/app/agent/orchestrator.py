"""Turn runner: wires per-request dependencies into the LangGraph agent and yields AgentEvents.

Used by the chat SSE endpoint and the voice WebSocket, so both channels share the
same agent, tools, guardrails and session memory.
"""
import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

from ..config import Settings
from ..events import AgentEvent
from ..llm.base import ResilientLLM
from ..memory import SessionStore, Turn
from ..obs import Trace
from ..rag.store import VectorStore
from ..tools.registry import ToolContext
from .graph import GRAPH, AgentState, Deps
from .planner import GeminiPlanner, MockPlanner, Planner, redact

log = logging.getLogger(__name__)


def make_planner(settings: Settings, llm: ResilientLLM) -> Planner:
    return MockPlanner() if settings.mock_mode else GeminiPlanner(llm)


async def run_agent(message: str, session_id: str, *, settings: Settings, llm: ResilientLLM,
                    store: VectorStore, memory: SessionStore, channel: str = "text",
                    tool_failure_rate: float | None = None) -> AsyncIterator[AgentEvent]:
    trace = Trace()
    history = [f"{t.role} ({t.channel}): {t.content}" for t in memory.history(session_id)]
    # Credentials are captured into session context by the tools; transcripts store a redacted copy.
    memory.append(session_id, Turn("user", redact(message), channel))  # type: ignore[arg-type]
    tools = ToolContext(
        session_ctx=memory.context(session_id), store=store,
        failure_rate=settings.tool_failure_rate if tool_failure_rate is None else tool_failure_rate,
        latency_ms=settings.tool_latency_ms)
    deps = Deps(planner=make_planner(settings, llm), llm=llm, tools=tools, trace=trace,
                threshold=(settings.mock_similarity_threshold if settings.mock_mode
                           else settings.similarity_threshold),
                max_steps=settings.max_agent_steps, token_delay_s=settings.token_delay_ms / 1000,
                use_judge=not settings.mock_mode)
    state: AgentState = {"message": message, "history": history, "done": [], "steps": 0}
    final: dict[str, Any] = {}
    try:
        async with asyncio.timeout(settings.turn_timeout_s):
            stream = GRAPH.astream(state, config={"configurable": {"deps": deps}, "recursion_limit": 50},
                                   stream_mode=["custom", "values"])
            async for mode, chunk in stream:
                if mode == "custom":
                    yield AgentEvent(type=chunk["type"], data=chunk["data"])
                else:
                    final = chunk
    except TimeoutError:
        yield AgentEvent(type="error", data={"kind": "turn_timeout", "message": "This is taking "
                                             "too long. I've stopped; please try again."})
    except Exception as e:  # last-resort guard: never leave the UI hanging
        log.exception("agent turn failed")
        yield AgentEvent(type="error", data={"kind": "internal", "message": "Something went wrong; "
                                             "please retry.", "detail": type(e).__name__})
    text = final.get("final_text", "")
    if text:
        memory.append(session_id, Turn("assistant", text, channel))  # type: ignore[arg-type]
    yield AgentEvent(type="trace", data=trace.summary())
    yield AgentEvent(type="done", data={"escalated": bool(final.get("escalated")),
                                        "reason": final.get("escalation_reason"),
                                        "steps": final.get("steps", 0),
                                        "degraded": bool(final.get("degraded")),
                                        "text": text})
