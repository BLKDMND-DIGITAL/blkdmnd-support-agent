"""Session memory shared by text and voice.

One transcript per session_id, regardless of channel, so a customer can verify by text and then
ask a follow-up by voice (or the reverse). Two backends behind one interface:
- InMemorySessionStore: default; TTL-evicted; lost on restart (fine for a demo, noted in README)
- PostgresSessionStore: persists turns in the same Supabase Postgres when SESSION_BACKEND=postgres

Credentials (customer_id, PIN) live only in the per-session `context` dict on the server; they are
never written to transcripts (user text is redacted before it is stored).
"""
import json
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from typing import Literal, Protocol

from .config import pg_connect_timeout_s

Role = Literal["user", "assistant", "tool"]
Channel = Literal["text", "voice"]


@dataclass
class Turn:
    role: Role
    content: str
    channel: Channel = "text"
    ts: float = field(default_factory=time.time)


class SessionStore(Protocol):
    def append(self, session_id: str, turn: Turn) -> None: ...
    def history(self, session_id: str) -> list[Turn]: ...
    def context(self, session_id: str) -> dict[str, str]: ...


class InMemorySessionStore:
    def __init__(self, max_turns: int = 40, ttl_s: float = 3600, max_sessions: int = 1000) -> None:
        self.max_turns, self.ttl_s, self.max_sessions = max_turns, ttl_s, max_sessions
        self._turns: OrderedDict[str, list[Turn]] = OrderedDict()
        self._ctx: dict[str, dict[str, str]] = {}
        self._seen: dict[str, float] = {}

    def _touch(self, sid: str) -> None:
        now = time.monotonic()
        for old in [s for s, t in self._seen.items() if now - t > self.ttl_s]:
            self._drop(old)
        self._seen[sid] = now
        self._turns.setdefault(sid, [])
        self._turns.move_to_end(sid)
        while len(self._turns) > self.max_sessions:
            self._drop(next(iter(self._turns)))

    def _drop(self, sid: str) -> None:
        self._turns.pop(sid, None)
        self._ctx.pop(sid, None)
        self._seen.pop(sid, None)

    def append(self, session_id: str, turn: Turn) -> None:
        self._touch(session_id)
        turns = self._turns[session_id]
        turns.append(turn)
        del turns[: max(0, len(turns) - self.max_turns)]

    def history(self, session_id: str) -> list[Turn]:
        return list(self._turns.get(session_id, []))

    def context(self, session_id: str) -> dict[str, str]:
        self._touch(session_id)
        return self._ctx.setdefault(session_id, {})


class PostgresSessionStore(InMemorySessionStore):
    """Write-through: transcripts persisted to Postgres; context (credentials) stays in memory only."""

    DDL = ("create table if not exists session_turns (id bigserial primary key, session_id text "
           "not null, role text not null, channel text not null, content text not null, "
           "ts double precision not null); create index if not exists session_turns_sid on "
           "session_turns (session_id, id)")

    def __init__(self, dsn: str, max_turns: int = 40) -> None:
        import psycopg

        super().__init__(max_turns=max_turns)
        self.conn = psycopg.connect(dsn, autocommit=True, connect_timeout=pg_connect_timeout_s())
        self.conn.execute(self.DDL)

    def append(self, session_id: str, turn: Turn) -> None:
        super().append(session_id, turn)
        self.conn.execute("insert into session_turns (session_id, role, channel, content, ts) "
                          "values (%s, %s, %s, %s, %s)",
                          (session_id, turn.role, turn.channel, turn.content, turn.ts))

    def history(self, session_id: str) -> list[Turn]:
        rows = self.conn.execute(
            "select role, channel, content, ts from (select * from session_turns where session_id "
            "= %s order by id desc limit %s) t order by id", (session_id, self.max_turns)).fetchall()
        return [Turn(r[0], r[2], r[1], r[3]) for r in rows]


def to_json(turns: list[Turn]) -> str:
    return json.dumps([asdict(t) for t in turns])


def make_memory(backend: str, dsn: str | None) -> SessionStore:
    if backend == "postgres" and dsn:
        return PostgresSessionStore(dsn)
    return InMemorySessionStore()
