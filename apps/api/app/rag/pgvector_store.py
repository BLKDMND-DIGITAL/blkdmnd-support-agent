"""pgvector-backed VectorStore (Supabase Postgres in production, embedded Postgres in tests).

Schema lives in supabase/migrations/0001_pgvector.sql. Cosine distance with an HNSW index;
tier filtering happens in SQL so only chunks for the caller's tier are ever returned.
"""
from collections.abc import Sequence

import numpy as np

from ..config import pg_connect_timeout_s
from .chunker import Chunk
from .embed import Embedder
from .store import Hit

SCHEMA_SQL = """
create extension if not exists vector;
create table if not exists policy_chunks (
  id text primary key,
  doc text not null,
  section text not null,
  tiers text[] not null,
  content text not null,
  embedding vector({dim}) not null
);
create index if not exists policy_chunks_embedding_hnsw
  on policy_chunks using hnsw (embedding vector_cosine_ops);
"""

SEARCH_SQL = """
select id, doc, section, tiers, content, 1 - (embedding <=> %(q)s) as similarity
from policy_chunks
where %(tier)s::text is null or %(tier)s::text = any(tiers)
order by embedding <=> %(q)s
limit %(k)s
"""


class PgVectorStore:
    def __init__(self, dsn: str, embedder: Embedder) -> None:
        import psycopg
        from pgvector.psycopg import register_vector

        self.embedder = embedder
        self.conn = psycopg.connect(dsn, autocommit=True, connect_timeout=pg_connect_timeout_s())
        self.conn.execute("create extension if not exists vector")
        register_vector(self.conn)

    def ensure_schema(self) -> None:
        self.conn.execute(SCHEMA_SQL.format(dim=int(self.embedder.dim)))

    def upsert(self, chunks: Sequence[Chunk]) -> int:
        vecs = self.embedder.embed([c.text for c in chunks])
        with self.conn.cursor() as cur:
            cur.executemany(
                "insert into policy_chunks (id, doc, section, tiers, content, embedding) "
                "values (%s, %s, %s, %s, %s, %s) on conflict (id) do update set "
                "doc = excluded.doc, section = excluded.section, tiers = excluded.tiers, "
                "content = excluded.content, embedding = excluded.embedding",
                [(c.id, c.doc, c.section, c.tiers, c.text, np.asarray(v)) for c, v in zip(chunks, vecs, strict=True)],
            )
        return len(chunks)

    def count(self) -> int:
        row = self.conn.execute("select count(*) from policy_chunks").fetchone()
        return int(row[0]) if row else 0

    def search(self, query: str, k: int = 3, tier: str | None = None) -> list[Hit]:
        q = np.asarray(self.embedder.embed([query])[0])
        rows = self.conn.execute(SEARCH_SQL, {"q": q, "tier": tier, "k": k}).fetchall()
        return [Hit(Chunk(id=r[0], doc=r[1], section=r[2], tiers=list(r[3]), text=r[4]), float(r[5]))
                for r in rows]
