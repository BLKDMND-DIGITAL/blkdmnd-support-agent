-- Policy chunks with pgvector. 768 dims = gemini-embedding-001 with output_dimensionality=768.
create extension if not exists vector;

create table if not exists policy_chunks (
  id text primary key,
  doc text not null,
  section text not null,
  tiers text[] not null,
  content text not null,
  embedding vector(768) not null
);

create index if not exists policy_chunks_embedding_hnsw
  on policy_chunks using hnsw (embedding vector_cosine_ops);

-- Tier-filtered cosine search.
create or replace function match_policy_chunks(query_embedding vector(768), match_count int, tier text)
returns table (id text, content text, similarity float)
language sql stable as $$
  select id, content, 1 - (embedding <=> query_embedding) as similarity
  from policy_chunks
  where tier is null or tier = any(tiers)
  order by embedding <=> query_embedding
  limit match_count;
$$;
