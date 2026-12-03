"""Chunk the policy Markdown files and upsert them into pgvector.

Usage (DATABASE_URL and, for real embeddings, GEMINI_API_KEY come from the environment):
    python -m scripts.ingest
"""
from pathlib import Path

from app.config import get_settings
from app.rag.chunker import chunk_markdown
from app.rag.factory import make_embedder
from app.rag.pgvector_store import PgVectorStore

POLICIES = Path(__file__).resolve().parent.parent / "data" / "policies"


def main() -> None:
    s = get_settings()
    if not s.database_url:
        raise SystemExit("DATABASE_URL is not set")
    store = PgVectorStore(s.database_url, make_embedder(s))
    store.ensure_schema()
    chunks = [c for p in sorted(POLICIES.glob("*.md")) for c in chunk_markdown(p.stem, p.read_text())]
    print(f"upserted {store.upsert(chunks)} chunks; table now has {store.count()} rows")


if __name__ == "__main__":
    main()
