import json
from typing import Any

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _events(msg: str, sid: str = "t1", headers: dict[str, str] | None = None) -> list[tuple[str, dict[str, Any]]]:
    r = client.post("/api/chat", json={"message": msg, "session_id": sid}, headers=headers or {})
    assert r.status_code == 200
    out = []
    for block in r.text.strip().split("\n\n"):
        lines = block.splitlines()
        out.append((lines[1][7:], json.loads(lines[2][6:])["data"]))
    return out


def _done(ev: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    assert ev[-1][0] == "done"
    return ev[-1][1]


def _tools_completed(ev: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [d["name"] for t, d in ev if t == "tool" and d["phase"] == "complete"]


def test_health() -> None:
    body = client.get("/health").json()
    assert body["ok"] is True and body["mode"] == "mock"


def test_event_contract_has_seq_and_session_first() -> None:
    r = client.post("/api/chat", json={"message": "refund policy", "session_id": "s-contract"})
    blocks = r.text.strip().split("\n\n")
    first = json.loads(blocks[0].splitlines()[2][6:])
    assert first["type"] == "session" and first["data"]["session_id"] == "s-contract"
    seqs = [json.loads(b.splitlines()[2][6:])["seq"] for b in blocks]
    assert seqs == sorted(seqs)


def test_rejects_bad_session_id() -> None:
    r = client.post("/api/chat", json={"message": "hi", "session_id": "../etc"})
    assert r.status_code == 422


def test_refund_chain_three_tools_and_streamed_tokens() -> None:
    ev = _events("I'm C-1001 pin 4321, please refund $40 for my last charge", "s-refund")
    assert _tools_completed(ev)[:3] == ["verify_identity", "get_policy_by_tier", "issue_refund"]
    d = _done(ev)
    assert d["escalated"] is False and "Refund RF-" in d["text"]
    deltas = "".join(x["delta"] for t, x in ev if t == "token")
    assert deltas == d["text"]
    assert "4321" not in json.dumps(ev)  # PIN never leaves the server


def test_over_limit_refund_escalates() -> None:
    d = _done(_events("C-1002 pin 1111 refund $40 please", "s-over"))
    assert d["escalated"] is True and "limit" in d["reason"]


def test_out_of_scope_escalates() -> None:
    ev = _events("who won the football game last night", "s-oos")
    assert any(t == "guardrail" and d["check"] == "similarity" and d["ok"] is False for t, d in ev)
    assert _done(ev)["escalated"] is True


def test_refund_without_identity_asks_for_credentials() -> None:
    d = _done(_events("please refund $20 for my last charge", "s-ask"))
    assert d["escalated"] is False and "PIN" in d["text"]


def test_session_memory_reuses_identity() -> None:
    _events("C-1001 pin 4321 what does the pro tier include", "s-mem")
    ev = _events("refund $20 for my last charge", "s-mem")
    assert "issue_refund" in _tools_completed(ev)


def test_human_request_escalates() -> None:
    assert _done(_events("I want to talk to a real person", "s-human"))["escalated"] is True


def test_update_email_after_verification() -> None:
    ev = _events("C-1001 pin 4321 change my email to ava.new@example.com", "s-upd")
    assert "update_account" in _tools_completed(ev)


def test_demo_fault_tool_failure_degrades_gracefully() -> None:
    ev = _events("C-1001 pin 4321 refund $20", "s-fail", {"X-Demo-Fault": "tool_failure"})
    assert any(t == "error" and d["kind"] == "tool_failure" for t, d in ev)
    assert _done(ev)["escalated"] is True


def test_demo_fault_llm_rate_limit_uses_fallback() -> None:
    ev = _events("what does the pro tier include", "s-429", {"X-Demo-Fault": "llm_rate_limit"})
    d = _done(ev)
    assert d["degraded"] is True and d["escalated"] is False


def test_trace_has_spans_tokens_and_cost() -> None:
    ev = _events("C-1001 pin 4321 refund $10", "s-trace")
    tr = next(d for t, d in ev if t == "trace")
    assert tr["input_tokens"] > 0 and tr["est_cost_usd"] >= 0
    assert {s["kind"] for s in tr["spans"]} >= {"tool", "llm"}


def test_graph_endpoint_returns_mermaid() -> None:
    m = client.get("/api/graph").json()["mermaid"]
    for node in ("plan", "act", "respond", "ask", "escalate"):
        assert node in m


def test_rate_limit_returns_429(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app import main
    from app.ratelimit import RateLimiter

    monkeypatch.setattr(main, "limiter", RateLimiter(1))
    client.post("/api/chat", json={"message": "hi there refund policy"})
    r = client.post("/api/chat", json={"message": "hi there refund policy"})
    assert r.status_code == 429 and "Retry-After" in r.headers
