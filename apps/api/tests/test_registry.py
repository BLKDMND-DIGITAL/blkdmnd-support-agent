import asyncio

import pytest

from app.obs import Trace
from app.rag.embed import HashingEmbedder
from app.rag.store import InMemoryVectorStore
from app.tools.registry import TOOLS, ToolContext, ToolError, run_tool


def _ctx(**kw: object) -> ToolContext:
    return ToolContext(session_ctx={}, store=InMemoryVectorStore(HashingEmbedder()), **kw)  # type: ignore[arg-type]


def test_declarations_are_gemini_ready() -> None:
    names = {d["name"] for d in (t.declaration() for t in TOOLS.values())}
    assert names == {"verify_identity", "get_policy_by_tier", "issue_refund", "update_account",
                     "create_escalation_ticket"}
    decl = TOOLS["verify_identity"].declaration()
    assert decl["parameters"]["required"] == ["customer_id", "pin"]


def test_chain_verify_then_refund_and_pin_is_masked_in_trace() -> None:
    ctx, tr = _ctx(), Trace()
    asyncio.run(run_tool("verify_identity", {"customer_id": "C-1001", "pin": "4321"}, ctx, tr))
    res = asyncio.run(run_tool("issue_refund", {"amount_usd": 30}, ctx, tr))
    assert res["approved"] is True
    assert tr.spans[0].attrs["args"]["pin"] == "****"


def test_refund_without_identity_is_refused() -> None:
    res = asyncio.run(run_tool("issue_refund", {"amount_usd": 5}, _ctx(), Trace()))
    assert res["approved"] is False


def test_invalid_args_and_failure_injection_raise_tool_error() -> None:
    with pytest.raises(ToolError):
        asyncio.run(run_tool("verify_identity", {"customer_id": "x", "pin": "1"}, _ctx(), Trace()))
    with pytest.raises(ToolError):
        asyncio.run(run_tool("verify_identity", {"customer_id": "C-1001", "pin": "4321"},
                             _ctx(failure_rate=1.0), Trace()))


def test_escalation_never_fails_even_with_failure_injection() -> None:
    res = asyncio.run(run_tool("create_escalation_ticket", {"summary": "s", "reason": "r"},
                               _ctx(failure_rate=1.0), Trace()))
    assert res["ticket_id"].startswith("ESC-")
