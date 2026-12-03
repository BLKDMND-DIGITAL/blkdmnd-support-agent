"""Pick the embedder and vector store from settings. Keyless/local by default."""
from pathlib import Path

from ..config import Settings
from .embed import Embedder, HashingEmbedder
from .store import InMemoryVectorStore, VectorStore, load_policies

POLICIES = Path(__file__).resolve().parent.parent.parent / "data" / "policies"
EMBED_DIM = 768  # matches gemini-embedding-001 with output_dimensionality=768 and the SQL schema


def make_embedder(s: Settings) -> Embedder:
    if s.mock_mode:
        return HashingEmbedder(dim=EMBED_DIM)
    from .gemini_embed import GeminiEmbedder

    return GeminiEmbedder(s.gemini_api_key or "", s.gemini_embed_model, EMBED_DIM)


def make_store(s: Settings) -> tuple[VectorStore, int]:
    embedder = make_embedder(s)
    if s.vector_backend == "pgvector" and s.database_url:
        from .pgvector_store import PgVectorStore

        pg = PgVectorStore(s.database_url, embedder)
        return pg, pg.count()
    mem = InMemoryVectorStore(embedder)
    return mem, load_policies(mem, POLICIES)
