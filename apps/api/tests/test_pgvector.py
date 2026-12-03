"""Integration test against a real Postgres + pgvector, embedded via pgserver (no Docker/cloud)."""
from pathlib import Path

import pytest

from app.guardrails import retrieval_gate
from app.rag.chunker import chunk_markdown
from app.rag.embed import HashingEmbedder

pgserver = pytest.importorskip("pgserver")
POL = Path(__file__).resolve().parent.parent / "data" / "policies"


@pytest.fixture(scope="module")
def store(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    from app.rag.pgvector_store import PgVectorStore

    srv = pgserver.get_server(str(tmp_path_factory.mktemp("pg")), cleanup_mode="stop")
    s = PgVectorStore(srv.get_uri(), HashingEmbedder(dim=768))
    s.ensure_schema()
    chunks = [c for p in sorted(POL.glob("*.md")) for c in chunk_markdown(p.stem, p.read_text())]
    s.upsert(chunks)
    s.upsert(chunks)  # idempotent
    yield s
    s.conn.close()


def test_ingest_is_idempotent(store) -> None:  # type: ignore[no-untyped-def]
    n = sum(len(chunk_markdown(p.stem, p.read_text())) for p in POL.glob("*.md"))
    assert store.count() == n


def test_pgvector_matches_in_memory_ranking_and_tier_filter(store) -> None:  # type: ignore[no-untyped-def]
    from app.rag.store import InMemoryVectorStore, load_policies

    mem = InMemoryVectorStore(HashingEmbedder(dim=768))
    load_policies(mem, POL)
    hits = store.search("refund limit for pro tier", k=3, tier="pro")
    assert [h.chunk.id for h in hits] == [h.chunk.id for h in mem.search("refund limit for pro tier", 3, "pro")]
    assert any(h.chunk.doc == "refunds" for h in hits)
    assert all("pro" in h.chunk.tiers for h in hits)
    assert retrieval_gate(hits, 0.10).ok
    assert not retrieval_gate(store.search("who won the football game", k=3), 0.10).ok
