"""Planners decide the agent's next step. Two implementations share one contract:

- MockPlanner: deterministic rules (keyless; used in tests and mock mode)
- GeminiPlanner: Gemini function calling over the tool registry's declarations

Hard business rules are NOT left to the model; the graph enforces them in code (see graph.py):
policy retrieval before any answer, verified identity before money moves, a step cap, and
escalation on any failure.
"""
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from ..llm.base import ResilientLLM, ToolCall
from ..tools.registry import TOOLS

ID_RE = re.compile(r"\b(C-\d{4})\b", re.IGNORECASE)
PIN_RE = re.compile(r"\bpin[:\s#]*(\d{4})\b", re.IGNORECASE)
AMT_RE = re.compile(r"\$\s?(\d+(?:\.\d{1,2})?)|(\d+(?:\.\d{1,2})?)\s?(?:usd|dollars)\b", re.IGNORECASE)
EMAIL_RE = re.compile(r"\bemail\b.*?\bto\s+([\w.+-]+@[\w-]+\.[\w.]+)", re.IGNORECASE)
HUMAN_RE = re.compile(r"\b(human|real person|agent|representative|supervisor)\b", re.IGNORECASE)


def redact(text: str) -> str:
    """Mask PINs anywhere they appear (transcripts, prompts, traces, tickets)."""
    return PIN_RE.sub("pin ****", text)


def sanitize_query(text: str) -> str:
    """Strip credentials and amounts before embedding (privacy + better retrieval)."""
    return " ".join(PIN_RE.sub(" ", ID_RE.sub(" ", AMT_RE.sub(" refund amount ", text))).split())


@dataclass
class Decision:
    action: Literal["tool", "respond", "ask", "escalate"]
    call: ToolCall | None = None
    text: str = ""
    reason: str = ""
    tokens: tuple[int, int] = (0, 0)
    degraded: bool = False


@dataclass
class PlanView:
    """What a planner is allowed to see."""

    message: str
    history: list[str]
    session_ctx: dict[str, str]
    done: list[dict[str, Any]] = field(default_factory=list)  # [{name, args, result|error}]
    identity: dict[str, Any] | None = None

    def called(self, name: str) -> bool:
        return any(d["name"] == name for d in self.done)


class Planner(Protocol):
    async def decide(self, v: PlanView) -> Decision: ...


class MockPlanner:
    async def decide(self, v: PlanView) -> Decision:
        msg = v.message
        verified = bool(v.identity and v.identity.get("verified"))
        if HUMAN_RE.search(msg) and not v.called("create_escalation_ticket"):
            return Decision("escalate", reason="customer asked for a human")
        cid = (m.group(1) if (m := ID_RE.search(msg)) else v.session_ctx.get("customer_id"))
        pin = (m.group(1) if (m := PIN_RE.search(msg)) else v.session_ctx.get("pin"))
        if cid and pin and not v.called("verify_identity"):
            return Decision("tool", ToolCall("verify_identity", {"customer_id": cid.upper(), "pin": pin}))
        if v.called("verify_identity") and not verified:
            return Decision("ask", text="I couldn't verify that customer ID and PIN. "
                                        "Could you double-check them?")
        if not v.called("get_policy_by_tier"):
            tier = v.identity.get("tier") if verified and v.identity else None
            query = sanitize_query(msg) or msg
            if EMAIL_RE.search(msg):  # rewrite account-change intents into policy language
                query = "changing account details email address verified customers"
            return Decision("tool", ToolCall("get_policy_by_tier", {"query": query, "tier": tier}))
        amt = AMT_RE.search(msg)
        if "refund" in msg.lower() and amt and not v.called("issue_refund"):
            if not verified:
                return Decision("ask", text="I can help with that refund. Please share your "
                                            "customer ID and 4-digit PIN first.")
            amount = float(amt.group(1) or amt.group(2))
            return Decision("tool", ToolCall("issue_refund", {"amount_usd": amount}))
        em = EMAIL_RE.search(msg)
        if em and not v.called("update_account"):
            if not verified:
                return Decision("ask", text="To change account details I need your customer ID "
                                            "and PIN.")
            return Decision("tool", ToolCall("update_account", {"field": "email", "value": em.group(1)}))
        return Decision("respond")


PLANNER_SYSTEM = """You are the planning brain of the Halo Storage support agent (a fictional demo
company). Decide the single next step. Call exactly one tool, or reply with the word READY when
enough information has been gathered to answer.
Rules: verify identity (verify_identity) before discussing billing or taking any account action;
always retrieve policy (get_policy_by_tier, using the verified tier) before answering; only call
issue_refund for an explicit refund request with an amount; call create_escalation_ticket if the
customer asks for a human or the request is out of scope. Never invent customer IDs or PINs.
Do not re-call a tool that already succeeded this turn; after a successful issue_refund or
update_account, reply READY so the customer-facing answer can be drafted. Stay within a tight
step budget."""



def _fill_identity_args(args: dict[str, Any], v: PlanView) -> dict[str, Any]:
    """Overwrite verify_identity credentials from the raw message or session, not the model."""
    out = dict(args)
    if (m := ID_RE.search(v.message)):
        out["customer_id"] = m.group(1).upper()
    elif v.session_ctx.get("customer_id"):
        out["customer_id"] = v.session_ctx["customer_id"]
    if (m := PIN_RE.search(v.message)):
        out["pin"] = m.group(1)
    elif v.session_ctx.get("pin"):
        out["pin"] = v.session_ctx["pin"]
    return out


class GeminiPlanner:
    def __init__(self, llm: ResilientLLM) -> None:
        self.llm = llm

    async def decide(self, v: PlanView) -> Decision:
        prompt = ("CONVERSATION (most recent last):\n" + "\n".join(v.history[-8:]) +
                  f"\n\nCURRENT MESSAGE: {redact(v.message)}\n"
                  f"KNOWN SESSION FACTS: {json.dumps({k: ('****' if k == 'pin' else val) for k, val in v.session_ctx.items()})}\n"
                  f"TOOL RESULTS THIS TURN: {json.dumps(v.done)[:4000]}")
        res = await self.llm.generate(PLANNER_SYSTEM, prompt,
                                      tools=[t.declaration() for t in TOOLS.values()])
        tokens = (res.input_tokens, res.output_tokens)
        if res.tool_calls:
            call = res.tool_calls[0]
            if call.name == "verify_identity":
                # The model only ever sees "pin ****", so never trust a PIN or ID it invents.
                call.args = _fill_identity_args(call.args, v)
            if call.name == "create_escalation_ticket":
                return Decision("escalate", reason=str(call.args.get("reason", "model escalated")),
                                tokens=tokens, degraded=res.degraded)
            # Lite / degraded models sometimes re-retrieve policy until the step cap fires
            # after a successful refund. Collapse a repeat of an already-successful tool
            # into READY so the graph can draft the answer.
            if any(d["name"] == call.name and "result" in d for d in v.done):
                return Decision("respond", tokens=tokens, degraded=res.degraded)
            return Decision("tool", call, tokens=tokens, degraded=res.degraded)
        return Decision("respond", tokens=tokens, degraded=res.degraded)
