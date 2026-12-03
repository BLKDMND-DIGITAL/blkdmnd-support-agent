# Deploy runbook

Do these steps in order once the GitHub repo exists. This guide targets the **free tiers** of Render, Vercel and Supabase. If a host asks for a paid upgrade, stop and use the local demo (`scripts/demo.sh`) instead.

The backend can run in **mock mode** with no Gemini key. A key is required for the real planner, embeddings, the LLM judge, and Gemini Live voice.

## Already in place
- A Supabase project named `blkdmnd-support-agent` exists in **us-east-1** (project ref `lagxehlzuoxjeooskbnd`). Schema is applied (`vector`, `policy_chunks` at 768 dimensions, `session_turns`). Row Level Security is on; `anon` / `authenticated` have no grants (the API uses the database role, not the Data API). The knowledge base has 14 policy chunks, embedded with the **offline hashing embedder** (same 768 dimensions as `gemini-embedding-001`). Those vectors must be replaced by a re-ingest once a Gemini key is set.
- The database password and connection string are **not** stored in git. Paste the URI into a mode-600 file *outside* the git repo, and into Render. Never print it, never commit it.

## 0. Preconditions
1. **GitHub:** public repo `BLKDMND-DIGITAL/blkdmnd-support-agent`. Protect `main` so the `api`, `web` and `secrets` checks must pass. Turn on secret scanning and push protection.
2. **Gemini (optional for a mock-mode live demo, required for real mode):** an AI Studio key, entered only in Render's dashboard, never in git.
3. **Database URI:** in the Supabase dashboard, *Project Settings → Database → Connect*, copy the **Session pooler** URI (port **5432**, user `postgres.<ref>`). Do **not** use the transaction-mode URI on port 6543 — this app keeps a long-lived psycopg connection with a pgvector codec. Render's free tier needs the pooler's IPv4 host, not the direct `db.<ref>.supabase.co` host (often IPv6-only). Save the URI in that local mode-600 file and in Render.

## 1. Render — free web service (API)

Use the repo-root `render.yaml` blueprint, or create the service by hand with the same values.

| Setting | Value |
|---|---|
| Service type | Web |
| Name | `blkdmnd-support-agent-api` |
| Runtime | Python |
| Instance plan | **Free** |
| Root directory | `apps/api` |
| Build command | `pip install -e ".[gemini,pgvector,agent]" && python -m scripts.ingest` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/health` |

Environment:

| Key | Value | Notes |
|---|---|---|
| `PYTHON_VERSION` | `3.12.7` | |
| `GEMINI_API_KEY` | *(dashboard secret)* | Leave unset for mock mode. Never commit. |
| `DATABASE_URL` | *(dashboard secret)* | Session pooler URI from step 0.3. |
| `VECTOR_BACKEND` | `pgvector` | |
| `SESSION_BACKEND` | `postgres` | |
| `TRUST_PROXY` | `true` | So rate limits key on the real client IP. |
| `ALLOWED_ORIGINS` | `https://<vercel-domain>` | Set after step 2, then apply it. Until then, the API will reject browser calls from Vercel. |
| `SIMILARITY_THRESHOLD` | `0.55` | Used only in Gemini mode. Mock mode uses `0.10` automatically. 0.55 was measured on a local Gemini embedding eval; re-tune after a hosted ingest if scores shift. |
| `RATE_LIMIT_PER_MIN` | `20` | |
| `TOOL_LATENCY_MS` | `0` | |

The build runs `python -m scripts.ingest`. With a Gemini key, that overwrites the hashing embeddings with real 768-d Gemini vectors. Without a key, it re-upserts the hashing vectors (same as what's already loaded).

Wait for the first deploy. Free instances can take a few minutes, and they sleep after about 15 minutes idle. `GET /health` should return `"ok": true`. `GET /health?deep=1` also queries the vector store.

## 2. Vercel Hobby (web)

1. New project, import `BLKDMND-DIGITAL/blkdmnd-support-agent`.
2. Framework: Next.js. **Root directory:** `apps/web`. Leave the build/output commands at Next.js defaults.
3. Environment (Production): `NEXT_PUBLIC_API_URL=https://blkdmnd-support-agent-api.onrender.com` (use the real Render URL if it differs).
4. Deploy.
5. If the import fails, use the CLI on the Hobby plan: `cd apps/web && vercel deploy --prod`. You'll be asked to log in.
6. Copy the deployment hostname (for example `https://blkdmnd-support-agent.vercel.app`). Put that exact origin in Render's `ALLOWED_ORIGINS` and apply it.

## 3. Verify
1. From `apps/api`: `python -m scripts.smoke_remote https://<render-service>.onrender.com`. A cold start can take about a minute; the script allows for that.
2. Open the Vercel URL. Confirm the header pill: `API up · mock` or `API up · gemini`.
3. Walk [`DEMO.md`](DEMO.md) / [`LOOM_SCRIPT.md`](LOOM_SCRIPT.md) by hand. Voice needs a real microphone.
4. If Gemini is on, run `python -m scripts.eval_guardrails` after a hosted ingest and set `SIMILARITY_THRESHOLD` on Render to the measured value if it differs from the 0.55 default in `render.yaml`.
5. Optional, during a demo window: set the GitHub repo variable `API_URL` to the Render origin and run the `keep-warm` workflow manually (or uncomment its schedule). Don't leave a schedule running indefinitely on a free account.
