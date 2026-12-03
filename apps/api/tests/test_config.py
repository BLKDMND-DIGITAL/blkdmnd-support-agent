import traceback

import pytest

from app.config import pg_connect_timeout_s


def test_pg_connect_timeout_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PG_CONNECT_TIMEOUT_S", raising=False)
    assert pg_connect_timeout_s() == 20


def test_pg_connect_timeout_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PG_CONNECT_TIMEOUT_S", "45")
    assert pg_connect_timeout_s() == 45
    assert pg_connect_timeout_s("1") == 1
    assert pg_connect_timeout_s("120") == 120


@pytest.mark.parametrize("raw", ["", " ", "abc", "0", "-1", "121", "20.5"])
def test_pg_connect_timeout_rejects_invalid(raw: str) -> None:
    with pytest.raises(ValueError, match="PG_CONNECT_TIMEOUT_S must be an integer between 1 and 120") as exc:
        pg_connect_timeout_s(raw)
    assert "postgresql" not in str(exc.value).lower()
    assert "://" not in str(exc.value)


def test_pg_connect_timeout_error_does_not_echo_dsn() -> None:
    with pytest.raises(ValueError) as exc:
        pg_connect_timeout_s("postgresql://user:secret@host/db")
    msg = str(exc.value)
    assert "secret" not in msg and "postgresql" not in msg.lower() and "host" not in msg
    assert exc.value.__cause__ is None
    assert exc.value.__suppress_context__ is True
    # tb=None omits this test's call site, which itself contains the fixture DSN.
    rendered = "".join(traceback.format_exception(exc.type, exc.value, None))
    assert "secret" not in rendered and "postgresql://" not in rendered.lower()
