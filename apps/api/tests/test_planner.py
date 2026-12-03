import asyncio

from app.agent.planner import MockPlanner, PlanView, sanitize_query


def test_sanitize_strips_credentials_and_amounts() -> None:
    q = sanitize_query("I'm C-1001 pin 4321, refund $40")
    assert "4321" not in q and "C-1001" not in q and "40" not in q


def test_mock_planner_order() -> None:
    p = MockPlanner()
    v = PlanView(message="C-1001 pin 4321 refund $20", history=[], session_ctx={})
    assert asyncio.run(p.decide(v)).call.name == "verify_identity"  # type: ignore[union-attr]
    v.done.append({"name": "verify_identity", "result": {}})
    v.identity = {"verified": True, "tier": "pro"}
    d = asyncio.run(p.decide(v))
    assert d.call and d.call.name == "get_policy_by_tier" and d.call.args["tier"] == "pro"
    v.done.append({"name": "get_policy_by_tier", "result": {}})
    assert asyncio.run(p.decide(v)).call.name == "issue_refund"  # type: ignore[union-attr]
    v.done.append({"name": "issue_refund", "result": {}})
    assert asyncio.run(p.decide(v)).action == "respond"


def test_gemini_planner_ignores_invented_pin() -> None:
    from app.agent.planner import GeminiPlanner, PlanView
    from app.llm.base import LLMResult, ToolCall

    class Stub:
        name = "stub"

        async def generate(self, system, prompt, tools=None):  # type: ignore[no-untyped-def]
            return LLMResult(text="", input_tokens=0, output_tokens=0, model="stub",
                             tool_calls=[ToolCall("verify_identity",
                                                  {"customer_id": "C-9999", "pin": "0000"})])

    class Wrap:
        def __init__(self, inner: object) -> None:
            self.inner = inner

        async def generate(self, system, prompt, tools=None):  # type: ignore[no-untyped-def]
            return await self.inner.generate(system, prompt, tools)  # type: ignore[no-any-return]

    planner = GeminiPlanner(Wrap(Stub()))  # type: ignore[arg-type]
    v = PlanView(message="I'm C-1001, pin 4321. Please refund $25.", history=[], session_ctx={})
    d = __import__("asyncio").run(planner.decide(v))
    assert d.call is not None
    assert d.call.args["customer_id"] == "C-1001"
    assert d.call.args["pin"] == "4321"


def test_gemini_planner_skips_repeat_successful_tool() -> None:
    """A second get_policy_by_tier after a successful retrieval should become READY."""
    from app.agent.planner import GeminiPlanner, PlanView
    from app.llm.base import LLMResult, ResilientLLM, ToolCall

    class Stub:
        async def generate(self, system, prompt, tools=None):
            return LLMResult("", 1, 1, "m", tool_calls=[
                ToolCall("get_policy_by_tier", {"query": "refund", "tier": "pro"}),
            ])

    class Wrap(ResilientLLM):
        def __init__(self, inner):  # type: ignore[no-untyped-def]
            self.inner = inner
        async def generate(self, system, prompt, tools=None):
            return await self.inner.generate(system, prompt, tools)

    planner = GeminiPlanner(Wrap(Stub()))  # type: ignore[arg-type]
    v = PlanView(
        message="refund $25",
        history=[],
        session_ctx={},
        done=[{"name": "get_policy_by_tier", "args": {"query": "refund", "tier": "pro"},
               "result": {"tier": "pro", "hits": []}}],
        identity={"verified": True, "tier": "pro"},
    )
    import asyncio
    dec = asyncio.run(planner.decide(v))
    assert dec.action == "respond"
