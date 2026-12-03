from pathlib import Path

from app.guardrails import retrieval_gate
from app.rag.chunker import chunk_markdown
from app.rag.embed import HashingEmbedder
from app.rag.store import InMemoryVectorStore, load_policies

POL = Path(__file__).resolve().parent.parent / "data" / "policies"


def _store() -> InMemoryVectorStore:
    s = InMemoryVectorStore(HashingEmbedder(dim=768))
    load_policies(s, POL)
    return s


def test_chunker_keeps_sections_and_tags_tiers() -> None:
    chunks = chunk_markdown("refunds", (POL / "refunds.md").read_text())
    limits = next(c for c in chunks if c.section == "Self-serve refund limits by tier")
    assert set(limits.tiers) == {"basic", "pro", "enterprise"}
    assert "50 USD" in limits.text


def test_in_scope_passes_and_out_of_scope_escalates() -> None:
    s = _store()
    assert retrieval_gate(s.search("what is the refund limit for pro tier"), 0.10).ok
    assert not retrieval_gate(s.search("what's the weather in Paris tomorrow"), 0.10).ok


def test_long_section_is_windowed_with_overlap() -> None:
    body = " ".join(f"w{i}" for i in range(600))
    chunks = chunk_markdown("long", f"# Doc\n\n## Big\n{body}\n", max_words=260, overlap=40)
    assert len(chunks) == 3
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert first[-40:] == second[-260:][:40]  # 40-word overlap between consecutive windows


def test_tier_specific_chunk_is_filtered() -> None:
    s = _store()
    hits = s.search("trash retention days for deleted files", k=5, tier="basic")
    assert all("basic" in h.chunk.tiers for h in hits)
