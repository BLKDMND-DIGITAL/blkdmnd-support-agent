"""Tool registry: one typed definition per tool, shared by the chat agent (LangGraph), the Gemini
function-calling planner and the Gemini Live voice session.

Each tool has:
- a Pydantic args model (validated input, and the JSON schema sent to Gemini as a function declaration)
- a human-readable status label streamed to the UI ("Checking your identity and plan...")
- an async handler that receives a ToolContext (session state, vector store, settings)

`run_tool` wraps every call with a timeout, optional fault injection, and an observability span.
"""
import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..obs import Trace
from ..rag.store import VectorStore
from . import mock_tools as T


@dataclass
class ToolContext:
    session_ctx: dict[str, str]
    store: VectorStore
    failure_rate: float = 0.0
    latency_ms: int = 0
    identity: T.Identity | None = None
    last_hits: list[Any] = field(default_factory=list)


class VerifyIdentityArgs(BaseModel):
    customer_id: str = Field(pattern=r"^C-\d{4}$", description="Customer ID, e.g. C-1001")
    pin: str = Field(pattern=r"^\d{4}$", description="4-digit account PIN")


class PolicyArgs(BaseModel):
    query: str = Field(min_length=1, max_length=500, description="What policy info is needed")
    tier: Literal["basic", "pro", "enterprise"] | None = Field(
        default=None, description="Customer tier; filters policies to that tier")


class RefundArgs(BaseModel):
    amount_usd: float = Field(gt=0, le=10_000, description="Refund amount in USD")
    reason: str = Field(default="customer request", max_length=200)


class UpdateAccountArgs(BaseModel):
    field: Literal["email", "name"]
    value: str = Field(min_length=1, max_length=200)


class EscalationArgs(BaseModel):
    summary: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=300)
    priority: Literal["low", "normal", "high"] = "normal"



def _gemini_schema(node: Any) -> Any:
    """Strip JSON Schema keywords the Gemini SDK Schema model rejects (e.g. exclusiveMinimum).

    Pydantic emits exclusiveMinimum/exclusiveMaximum from Field(gt=...)/Field(lt=...). The Gemini
    function-declaration schema only allows inclusive minimum/maximum, so we fold those across.
    Tool-arg validation still uses the original Pydantic models.
    """
    if isinstance(node, list):
        return [_gemini_schema(x) for x in node]
    if not isinstance(node, dict):
        return node
    excl_min = node.get("exclusiveMinimum")
    excl_max = node.get("exclusiveMaximum")
    out: dict[str, Any] = {k: _gemini_schema(v) for k, v in node.items()
                           if k not in {"exclusiveMinimum", "exclusiveMaximum"}}
    if excl_min is not None and "minimum" not in out and not isinstance(excl_min, bool):
        out["minimum"] = excl_min
    if excl_max is not None and "maximum" not in out and not isinstance(excl_max, bool):
        out["maximum"] = excl_max
    return out


Handler = Callable[[ToolContext, Any], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args: type[BaseModel]
    label: str
    handler: Handler

    def declaration(self) -> dict[str, Any]:
        """Gemini function declaration (OpenAPI-style JSON schema)."""
        schema = self.args.model_json_schema()
        schema.pop("title", None)
        return {"name": self.name, "description": self.description,
                "parameters": _gemini_schema(schema)}


class ToolError(Exception):
    """Raised when a tool fails (timeout, simulated outage, or bad input)."""


async def _verify(ctx: ToolContext, a: VerifyIdentityArgs) -> dict[str, Any]:
    T._maybe_fail(ctx.failure_rate)
    ident = T.verify_identity(a.customer_id.upper(), a.pin)
    ctx.identity = ident
    if ident.verified and ident.customer_id:
        ctx.session_ctx.update(customer_id=ident.customer_id, pin=a.pin)
    return ident.model_dump()


async def _policy(ctx: ToolContext, a: PolicyArgs) -> dict[str, Any]:
    T._maybe_fail(ctx.failure_rate)
    hits = await asyncio.to_thread(ctx.store.search, a.query, 3, a.tier)
    ctx.last_hits = hits
    return {"tier": a.tier, "hits": [{"id": h.chunk.id, "score": round(h.score, 3),
                                      "text": h.chunk.text} for h in hits]}


async def _refund(ctx: ToolContext, a: RefundArgs) -> dict[str, Any]:
    T._maybe_fail(ctx.failure_rate)
    ident = ctx.identity or T.Identity(verified=False, reason="not verified")
    return T.issue_refund(ident, a.amount_usd).model_dump()


async def _update(ctx: ToolContext, a: UpdateAccountArgs) -> dict[str, Any]:
    T._maybe_fail(ctx.failure_rate)
    ident = ctx.identity or T.Identity(verified=False)
    return T.update_account(ident, a.field, a.value)


async def _escalate(ctx: ToolContext, a: EscalationArgs) -> dict[str, Any]:
    # Escalation never fails on purpose: it is the safety net for every other failure.
    cid = ctx.identity.customer_id if ctx.identity else ctx.session_ctx.get("customer_id")
    return T.create_escalation_ticket(a.summary, a.reason, cid, a.priority).model_dump()


TOOLS: dict[str, ToolSpec] = {t.name: t for t in [
    ToolSpec("verify_identity", "Check a customer ID and PIN; returns the customer's plan tier "
             "and whether their contract is active.", VerifyIdentityArgs,
             "Checking your identity and plan...", _verify),
    ToolSpec("get_policy_by_tier", "Search Halo Storage support policies and troubleshooting "
             "guides, filtered to the customer's tier.", PolicyArgs,
             "Looking up policy for your tier...", _policy),
    ToolSpec("issue_refund", "Issue a mock refund for the verified customer, enforced against "
             "the tier's self-serve limit and contract status.", RefundArgs,
             "Issuing refund...", _refund),
    ToolSpec("update_account", "Update an account field (email or name) for the verified "
             "customer.", UpdateAccountArgs, "Updating account...", _update),
    ToolSpec("create_escalation_ticket", "Hand the case to a human specialist with a structured "
             "ticket.", EscalationArgs, "Escalating to a human...", _escalate),
]}


async def run_tool(name: str, raw_args: dict[str, Any], ctx: ToolContext, trace: Trace,
                   timeout_s: float = 3.0) -> dict[str, Any]:
    spec = TOOLS.get(name)
    if spec is None:
        raise ToolError(f"unknown tool {name}")
    span = trace.span(name, "tool", args={k: ("****" if k == "pin" else v)
                                          for k, v in raw_args.items()})
    try:
        args = spec.args.model_validate(raw_args)
        if ctx.latency_ms:
            await asyncio.sleep(random.uniform(0.5, 1.5) * ctx.latency_ms / 1000)
        result = await asyncio.wait_for(spec.handler(ctx, args), timeout_s)
    except T.ToolFailure as e:
        span.finish(error=str(e))
        raise ToolError(f"{name}: simulated upstream failure") from e
    except TimeoutError as e:
        span.finish(error="timeout")
        raise ToolError(f"{name}: timed out after {timeout_s}s") from e
    except ValueError as e:  # pydantic ValidationError subclasses ValueError
        span.finish(error="invalid arguments")
        raise ToolError(f"{name}: invalid arguments") from e
    span.finish(ok=True)
    return result
