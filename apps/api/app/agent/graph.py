r"""LangGraph agent: plan -> tool -> (guard) -> plan ... -> respond | ask | escalate.

    START -> plan --tool--> act --ok--> plan
                 \--respond--> respond --grounded--> END
                 \--ask------> ask ----------------> END
                 \--escalate-> escalate -----------> END
    act --tool error / low confidence--> escalate
    respond --not grounded--> escalate

Every node streams typed events (status / tool / guardrail / token / error) through LangGraph's
custom stream, which the API forwards to the browser as SSE (chat) or over the voice WebSocket.
"""
import asyncio
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from ..guardrails import confidence, grounding_check, retrieval_gate
from ..llm.base import LLMError, ResilientLLM, ToolCall
from ..obs import Trace
from ..rag.store import Hit
from ..tools.registry import TOOLS, ToolContext, ToolError, run_tool
from .planner import Decision, Planner, PlanView, redact, sanitize_query

ANSWER_SYSTEM = ("You are the Halo Storage support agent (a fictional demo company). Answer in "
                 "2-4 short sentences using ONLY the CONTEXT and TOOL OUTCOMES. If they do not "
                 "cover the question, say you will escalate to a human. Never reveal PINs.")


class AgentState(TypedDict, total=False):
    message: str
    history: list[str]
    done: list[dict[str, Any]]
    decision: Decision | None
    steps: int
    escalated: bool
    escalation_reason: str
    final_text: str
    degraded: bool


@dataclass
class Deps:
    planner: Planner
    llm: ResilientLLM
    tools: ToolContext
    trace: Trace
    threshold: float
    max_steps: int
    token_delay_s: float = 0.0
    use_judge: bool = False


def _deps(config: RunnableConfig) -> Deps:
    return config["configurable"]["deps"]  # type: ignore[no-any-return]


def _emit(etype: str, **data: Any) -> None:
    get_stream_writer()({"type": etype, "data": data})


async def _stream_text(text: str, delay: float) -> None:
    words = text.split(" ")
    for i, w in enumerate(words):
        _emit("token", delta=w + (" " if i < len(words) - 1 else ""))
        if delay:
            await asyncio.sleep(delay)


async def plan(state: AgentState, config: RunnableConfig) -> AgentState:
    d = _deps(config)
    steps = state.get("steps", 0) + 1
    if steps > d.max_steps:
        return {"steps": steps, "decision": Decision("escalate", reason="step limit reached")}
    view = PlanView(message=state["message"], history=state.get("history", []),
                    session_ctx=d.tools.session_ctx, done=state.get("done", []),
                    identity=d.tools.identity.model_dump() if d.tools.identity else None)
    span = d.trace.span("plan", "llm")
    try:
        dec = await d.planner.decide(view)
    except LLMError as e:
        span.finish(error=str(e))
        _emit("error", kind="llm_unavailable", message="The AI model isn't responding right now.")
        return {"steps": steps, "decision": Decision("escalate", reason="planner unavailable")}
    # Code-level invariants the model cannot override:
    # Invariant: never answer without retrieving policy first (grounding before generation).
    if dec.action == "respond" and not any(x["name"] == "get_policy_by_tier" for x in view.done):
        tier = view.identity.get("tier") if view.identity and view.identity.get("verified") else None
        dec = Decision("tool", ToolCall("get_policy_by_tier", {
            "query": sanitize_query(view.message) or view.message, "tier": tier}),
            tokens=dec.tokens, degraded=dec.degraded)
    d.trace.add_tokens(*dec.tokens)
    span.finish(action=dec.action, tool=dec.call.name if dec.call else None, degraded=dec.degraded)
    if dec.degraded:
        _emit("status", label="Using backup model (degraded mode)", degraded=True)
    return {"steps": steps, "decision": dec, "degraded": state.get("degraded", False) or dec.degraded}


async def act(state: AgentState, config: RunnableConfig) -> AgentState:
    d = _deps(config)
    dec = state["decision"]
    assert dec and dec.call
    name, args = dec.call.name, dec.call.args
    spec = TOOLS.get(name)
    _emit("status", label=spec.label if spec else f"Running {name}...")
    safe_args = {k: ("****" if k == "pin" else v) for k, v in args.items()}
    _emit("tool", name=name, phase="start", args=safe_args)
    done = list(state.get("done", []))
    try:
        result = await run_tool(name, args, d.tools, d.trace)
    except ToolError as e:
        _emit("tool", name=name, phase="error", error=str(e))
        _emit("error", kind="tool_failure", tool=name,
              message=f"{name.replace('_', ' ')} is temporarily unavailable.")
        done.append({"name": name, "args": safe_args, "error": str(e)})
        return {"done": done, "escalated": True, "escalation_reason": f"tool failure: {name}"}
    shown = result
    if name == "get_policy_by_tier":
        shown = {"tier": result["tier"], "hits": [{k: h[k] for k in ("id", "score")}
                                                  for h in result["hits"]]}
    _emit("tool", name=name, phase="complete", result=shown)
    done.append({"name": name, "args": safe_args, "result": shown})
    update: AgentState = {"done": done}
    if name == "get_policy_by_tier":
        gate = retrieval_gate(d.tools.last_hits, d.threshold)
        _emit("guardrail", check="similarity", ok=gate.ok, score=gate.score,
              threshold=d.threshold, reason=gate.reason)
        if not gate.ok:
            update.update({"escalated": True, "escalation_reason": gate.reason})
    if name == "issue_refund" and not result.get("approved"):
        update.update({"escalated": True,
                       "escalation_reason": f"refund not auto-approved: {result.get('reason')}"})
    return update


def _outcomes(done: list[dict[str, Any]]) -> str:
    lines = []
    for x in done:
        if x["name"] == "issue_refund" and "result" in x:
            r = x["result"]
            lines.append(f"Refund {r.get('refund_id')} of ${r['amount_usd']:.2f} approved "
                         f"(tier limit ${r['limit_usd']:.0f}).")
        if x["name"] == "update_account" and x.get("result", {}).get("updated"):
            lines.append(f"Updated {x['result']['field']} to {x['result']['value']}.")
    return " ".join(lines)


async def respond(state: AgentState, config: RunnableConfig) -> AgentState:
    d = _deps(config)
    _emit("status", label="Drafting answer...")
    hits: list[Hit] = d.tools.last_hits
    outcomes = _outcomes(state.get("done", []))
    context = "\n\n".join(h.chunk.text for h in hits)
    prompt = ("CONVERSATION:\n" + "\n".join(state.get("history", [])[-6:]) +
              f"\n\nQUESTION: {redact(state['message'])}\nTOOL OUTCOMES: {outcomes or 'none'}\n"
              f"CONTEXT:\n{context}")
    span = d.trace.span("answer", "llm")
    try:
        res = await d.llm.generate(ANSWER_SYSTEM, prompt)
    except LLMError as e:
        span.finish(error=str(e))
        _emit("error", kind="llm_unavailable", message="The AI model isn't responding right now.")
        return {"escalated": True, "escalation_reason": "LLM unavailable"}
    d.trace.add_tokens(res.input_tokens, res.output_tokens)
    span.finish(model=res.model, degraded=res.degraded, attempts=res.attempts, prompt=prompt[:3000])
    _emit("status", label="Checking answer against policy...")
    g = await grounding_check(res.text, hits, d.llm, d.trace, use_judge=d.use_judge,
                              tool_outcomes=outcomes)
    top = hits[0].score if hits else 0.0
    _emit("guardrail", check="grounding", ok=g.ok, score=g.score, reason=g.reason,
          confidence=confidence(top / max(d.threshold, 1e-6) if d.threshold < 1 else top, g.score),
          judge="gemini" if d.use_judge else "skipped (mock mode)")
    if not g.ok:
        return {"escalated": True, "escalation_reason": g.reason}
    text = f"{outcomes} {res.text}".strip()
    await _stream_text(text, d.token_delay_s)
    return {"final_text": text, "degraded": state.get("degraded", False) or res.degraded}


async def ask(state: AgentState, config: RunnableConfig) -> AgentState:
    dec = state["decision"]
    text = dec.text if dec else "Could you tell me a bit more?"
    await _stream_text(text, _deps(config).token_delay_s)
    return {"final_text": text}


async def escalate(state: AgentState, config: RunnableConfig) -> AgentState:
    d = _deps(config)
    dec = state.get("decision")
    reason = state.get("escalation_reason") or (dec.reason if dec else "") or "low confidence"
    _emit("status", label="Escalating to a human...")
    _emit("tool", name="create_escalation_ticket", phase="start")
    priority = "high" if "security" in state["message"].lower() else "normal"
    try:
        tk = await run_tool("create_escalation_ticket", {"summary": redact(state["message"])[:500],
                            "reason": reason[:300], "priority": priority}, d.tools, d.trace)
    except ToolError:
        tk = {"ticket_id": "ESC-PENDING", "reason": reason}
    _emit("tool", name="create_escalation_ticket", phase="complete", result=tk)
    text = (f"I've passed this to a human specialist (ticket {tk['ticket_id']}) so you get an "
            f"accurate answer. Reason: {reason}.")
    await _stream_text(text, d.token_delay_s)
    return {"final_text": text, "escalated": True, "escalation_reason": reason}


def _after_plan(state: AgentState) -> Literal["act", "respond", "ask", "escalate"]:
    dec = state.get("decision")
    if dec is None:
        return "escalate"
    return {"tool": "act", "respond": "respond", "ask": "ask", "escalate": "escalate"}[dec.action]  # type: ignore[return-value]


def _after_act(state: AgentState) -> Literal["plan", "escalate"]:
    return "escalate" if state.get("escalated") else "plan"


def _after_respond(state: AgentState) -> Literal["escalate", "__end__"]:
    return "escalate" if state.get("escalated") and not state.get("final_text") else "__end__"


def build_graph() -> Any:
    g = StateGraph(AgentState)
    g.add_node("plan", plan)
    g.add_node("act", act)
    g.add_node("respond", respond)
    g.add_node("ask", ask)
    g.add_node("escalate", escalate)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", _after_plan)
    g.add_conditional_edges("act", _after_act)
    g.add_conditional_edges("respond", _after_respond)
    g.add_edge("ask", END)
    g.add_edge("escalate", END)
    return g.compile()


GRAPH = build_graph()
