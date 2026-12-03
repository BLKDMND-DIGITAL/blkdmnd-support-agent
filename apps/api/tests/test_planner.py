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
