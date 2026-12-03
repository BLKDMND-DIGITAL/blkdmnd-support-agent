# Deploying

A click-by-click runbook, including the Render and Vercel settings, is in [`DEPLOY_RUNBOOK.md`](DEPLOY_RUNBOOK.md). This page is the short map.

The API runs in **mock mode** with no `GEMINI_API_KEY`. A key is required for the real planner, embeddings, the LLM judge, and Gemini Live voice. Never commit keys or a database URI. Put them only in the host's dashboard.

| # | Service | What to do | Env vars |
|---|---|---|---|
| 1 | **GitHub** | Public repo `BLKDMND-DIGITAL/blkdmnd-support-agent`. Protect `main` so the CI checks `api`, `web` and `secrets` must pass. Turn on secret scanning and push protection. | none |
| 2 | **Gemini** | A free AI Studio key, entered only in Render's dashboard. | `GEMINI_API_KEY` |
| 3 | **Supabase** | A project already exists (`blkdmnd-support-agent`, us-east-1, ref `lagxehlzuoxjeooskbnd`) with the schema applied and 14 policy chunks loaded using the offline 768-d embedder. Re-ingest after a Gemini key is set so those vectors are replaced. | `DATABASE_URL` (session pooler URI, port 5432) |
| 4 | **Render** | Free web service from `render.yaml`, root `apps/api`, health check `/health`. | `GEMINI_API_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS=https://<vercel-domain>`, `VECTOR_BACKEND=pgvector`, `SESSION_BACKEND=postgres`, `TRUST_PROXY=true`, plus the optional tuning values in `.env.example` |
| 5 | **Vercel Hobby** | Project root `apps/web`. If the import fails, `cd apps/web && vercel deploy --prod`. | `NEXT_PUBLIC_API_URL=https://<render-service>.onrender.com` |
| 6 | **Verify** | `python -m scripts.smoke_remote https://<render-service>.onrender.com`, then walk [`DEMO.md`](DEMO.md) by hand (voice needs a real microphone). If Gemini is on, confirm `SIMILARITY_THRESHOLD` with `python -m scripts.eval_guardrails` after a hosted ingest (local default: 0.55). | none |
| 7 | **Keep-warm (optional)** | During a demo window, set the repo variable `API_URL` and run the `keep-warm` workflow manually, or turn on its schedule. | `API_URL` (repo variable, not a secret) |

The real-Gemini paths (text planner, embeddings, LLM judge, Gemini Live voice) have been exercised locally against the live API (see the README *What's verified* table). The default `SIMILARITY_THRESHOLD` is **0.55**, from that local embedding eval. A hosted deploy still needs step 6; re-tune the threshold after a hosted ingest if the score distribution shifts.
