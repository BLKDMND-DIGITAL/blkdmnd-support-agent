import time

import pytest

from app.memory import InMemorySessionStore, Turn


def test_ttl_and_capacity_eviction() -> None:
    m = InMemorySessionStore(max_turns=3, ttl_s=0.05, max_sessions=2)
    for i in range(5):
        m.append("a", Turn("user", f"m{i}"))
    assert [t.content for t in m.history("a")] == ["m2", "m3", "m4"]
    m.append("b", Turn("user", "x"))
    m.append("c", Turn("user", "y"))
    assert m.history("a") == []  # LRU evicted beyond max_sessions
    time.sleep(0.06)
    m.append("d", Turn("user", "z"))
    assert m.history("b") == []  # TTL expired


def test_session_endpoint_is_redacted_and_cross_channel() -> None:
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.test_api import _events

    _events("C-1001 pin 4321 what does pro include", "s-xch")
    body = TestClient(app).get("/api/session/s-xch").json()
    assert body["verified_customer"] == "C-1001"
    assert "4321" not in str(body) and body["turns"][0]["content"].endswith("what does pro include")


pgserver = pytest.importorskip("pgserver")


def test_postgres_session_store_persists(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from app.memory import PostgresSessionStore

    srv = pgserver.get_server(str(tmp_path / "pg"), cleanup_mode="stop")
    a = PostgresSessionStore(srv.get_uri())
    a.append("s1", Turn("user", "hello", "text"))
    a.append("s1", Turn("assistant", "hi", "voice"))
    b = PostgresSessionStore(srv.get_uri())  # simulates a server restart
    assert [(t.role, t.channel) for t in b.history("s1")] == [("user", "text"), ("assistant", "voice")]
