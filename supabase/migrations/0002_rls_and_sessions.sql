-- Session transcript table (the API also creates this on startup) plus tight grants.
-- RLS is enabled with no policies on purpose: the API connects as the database role
-- (which bypasses RLS). anon and authenticated are revoked, so the Data API cannot
-- read policies or transcripts. search_path is pinned on the match function.
create table if not exists session_turns (
  id bigserial primary key,
  session_id text not null,
  role text not null,
  channel text not null,
  content text not null,
  ts double precision not null
);
create index if not exists session_turns_sid on session_turns (session_id, id);

alter table policy_chunks enable row level security;
alter table session_turns enable row level security;

revoke all on table policy_chunks from anon, authenticated;
revoke all on table session_turns from anon, authenticated;

create or replace function match_policy_chunks(query_embedding vector(768), match_count int, tier text)
returns table (id text, content text, similarity float)
language sql
stable
set search_path = public
as $$
  select id, content, 1 - (embedding <=> query_embedding) as similarity
  from policy_chunks
  where tier is null or tier = any(tiers)
  order by embedding <=> query_embedding
  limit match_count;
$$;

revoke all on function match_policy_chunks(vector, int, text) from public, anon, authenticated;
