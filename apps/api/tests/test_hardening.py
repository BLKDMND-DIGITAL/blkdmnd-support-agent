import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main
from app.ratelimit import client_key


def test_client_key_uses_forwarded_for_only_when_trusted() -> None:
    assert client_key("10.0.0.1", "203.0.113.5, 10.0.0.1", trust_proxy=True) == "203.0.113.5"
    assert client_key("10.0.0.1", "203.0.113.5", trust_proxy=False) == "10.0.0.1"
    assert client_key(None, None, trust_proxy=True) == "anon"


def test_deep_health_touches_vector_store() -> None:
    assert TestClient(main.app).get("/health?deep=1").json()["ok"] is True


def test_turn_timeout_emits_error_and_done(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agent import orchestrator

    async def slow(*_a: object, **_k: object):  # type: ignore[no-untyped-def]
        await asyncio.sleep(5)
        yield ("values", {})

    monkeypatch.setattr(main.settings, "turn_timeout_s", 0.05)
    monkeypatch.setattr(orchestrator.GRAPH, "astream", slow)
    from tests.test_api import _events

    ev = _events("what does pro include", "s-timeout")
    assert any(t == "error" and d["kind"] == "turn_timeout" for t, d in ev)
    assert ev[-1][0] == "done"
