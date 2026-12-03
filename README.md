# blkdmnd-support-agent

**A customer-support AI agent with tools, RAG, guardrails and live voice: a case study by Greg Dukes · [BLKDMND](https://github.com/BLKDMND-DIGITAL)**

![Refund chain with live status chips and the observability drawer](docs/img/01-refund-chain-and-drawer.png)

> **How this was built:** I designed the architecture, set the constraints and made the calls. AI coding agents wrote most of the code under my direction. The decisions and trade-offs are in [`docs/CASE_STUDY.md`](docs/CASE_STUDY.md).

**Live demo:** [blkdmnd-support-agent-git-doc-bb4819-blkdmnds-projects-c3c9a4c0.vercel.app](https://blkdmnd-support-agent-git-doc-bb4819-blkdmnds-projects-c3c9a4c0.vercel.app) · API: [blkdmnd-support-agent-api.onrender.com](https://blkdmnd-support-agent-api.onrender.com)

```bash
scripts/demo.sh   # one command, mock mode, no API keys → http://localhost:3000
```

## The problem
Support bots tend to fail in one of two ways. Some only chat and can't *do* anything. Others act confidently on things they don't know. The goal here was an agent that:
- **acts:** it verifies the customer, looks up the policy for their tier, then issues a refund, updates the account or files a ticket, and chains those steps on its own
- **knows when not to answer:** RAG with confidence guardrails, so a weak or ungrounded answer goes to a human instead of being made up
- **talks:** chat that streams word by word, and voice you can interrupt, both sharing one memory
- **shows its work:** every step's latency, tokens and estimated cost are visible
- **fails gracefully** when the model times out, a tool breaks or a rate limit hits

The demo company, "Halo Storage", is **fictional**. All customers, PINs and policies are made up.

## Architecture

```mermaid
flowchart LR
  subgraph Web["Next.js 15 / React 19"]
    Chat[Chat + status chips]
    Drawer[Observability drawer]
    Voice[Voice panel<br/>AudioWorklet 16 kHz · waveforms · barge-in]
  end
  subgraph API["FastAPI (Python 3.12)"]
    Orch[Orchestrator<br/>turn timeout · rate limit]
    subgraph Graph["LangGraph StateGraph"]
      Plan[plan] --> Act[act: run tool]
      Act --> Plan
      Plan --> Respond[respond]
      Plan --> Ask[ask]
      Plan --> Esc[escalate]
    end
    Tools[Tool registry<br/>verify_identity · get_policy_by_tier<br/>issue_refund · update_account<br/>create_escalation_ticket]
    RAG[RAG<br/>H2 chunker · embedder · vector store]
    Guard[Guardrails<br/>similarity τ · grounding · LLM judge]
    LLM[ResilientLLM<br/>timeout · retry · breaker · fallback]
    Mem[(Session memory<br/>text + voice)]
  end
  PG[(Postgres + pgvector)]
  Gem[Gemini API / Gemini Live]
  Chat -- "POST /api/chat (SSE)" --> Orch
  Voice -- "WS /ws/voice (PCM16)" --> Orch
  Orch --> Graph
  Orch -- "events + spans" --> Drawer
  Act --> Tools
  Tools --> RAG --> PG
  Respond --> Guard
  Plan --> LLM --> Gem
  Orch --> Mem
```

A more detailed agent graph lives in [`docs/agent-graph.md`](docs/agent-graph.md), and the running server also serves it at `GET /api/graph`.

## Key decisions & trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| **LangGraph, with a swappable planner** (rule-based mock or Gemini function calling) | The graph stays the same in both modes, and tool declarations are generated from the same Pydantic models that validate tool arguments | More structure than a single prompt loop |
| **Safety rules in code, not the prompt**: policy before answering, no refund without verified identity, 6-step cap, PINs redacted everywhere | Refunds move money, and prompts can be ignored | Less flexible, on purpose |
| **Chunking by H2 section**, with ~260-word windows, 40-word overlap and `tiers[]` tags | A rule stays with its conditions, and retrieval is filtered by the customer's tier. IDs, PINs and amounts are stripped from queries before embedding, because they caused false escalations | Policies are expected to be Markdown with headings |
| **Two-layer guardrail plus judge**: similarity threshold → lexical grounding → Gemini LLM judge (real mode only), combined into a confidence score | Covers both "nothing relevant found" and "answer not supported by what was found" | Sometimes escalates something a human would answer. That's the safer kind of mistake |
| **SSE for chat, WebSocket for voice** | Chat only needs server→browser events, and voice needs audio both ways | Two transports to maintain |
| **Voice relayed through the backend** | The key stays server-side, and voice shares tools and memory with chat | One extra network hop |
| **Barge-in on both ends** | The browser stops playback instantly, and the server's voice-activity detection cancels the reply | Two places to keep in sync |
| **ResilientLLM**: timeout, exponential backoff with jitter, circuit breaker, fallback model | Free tiers time out and rate-limit. The UI shows "degraded" when the fallback answers | Slower answers when the primary model struggles |
| **Keyless mock mode by default** | Anyone can run it, and tests are deterministic | The hashing embedder is far weaker than real embeddings, so it gets its own threshold |
| **Free-tier deploy target** (Render, Vercel, Supabase) | No paid plan required | Cold starts. The UI shows a "waking backend" message. Cost figures are *estimates at paid list prices* |

Production touches:
- Per-client token-bucket rate limiting (HTTP 429 + `Retry-After`), proxy-aware when `TRUST_PROXY=true`
- Per-IP voice session caps
- A per-turn timeout
- `/health?deep=1`
- On-demand fault injection, via the UI's Simulate menu (tool failure, LLM timeout, rate limit)
- CI running ruff, mypy, pytest, tsc, web tests, next build and gitleaks

## What's verified, and what isn't

Mock-mode numbers below are from local runs with no API key. The Gemini rows were measured locally against the live API, with an in-memory vector store (not the hosted database).

| Area | Result |
|---|---|
| API: agent graph, tools, guardrails, memory, rate limits, timeouts, faults, voice protocol | ✅ **61 pytest tests pass**, including pgvector against an embedded Postgres + pgvector 0.6.2 |
| Web unit tests: SSE parser, state, metrics, audio | ✅ **6 pass** |
| End-to-end in headless Chrome with a fake microphone: refund chain, drawer latency, off-topic escalation, tool-failure banner, voice reusing the chat identity, barge-in, no page errors | ✅ **8/8 checks pass** |
| Guardrail threshold, tuned on a 20-question labeled set (11 in-scope, 9 out-of-scope) | At τ = 0.10, **91% of in-scope answered, 100% of out-of-scope escalated**. ⚠️ This uses the *offline hashing embedder*. It's a mock-mode result, not a claim about real embeddings |
| Gemini embeddings + similarity threshold | ✅ Same 20-question set, real `gemini-embedding-001` (768-d) vectors in a local in-memory index. At **τ = 0.55**: precision 100%, recall 100%, out-of-scope escalated 100%. In-scope similarities were 0.60–0.74; out-of-scope 0.40–0.46. A 0.72 bar was too high on this set (it would have answered only about 36% of in-scope questions). Re-measure with `python -m scripts.eval_guardrails` if the corpus or embedder changes. |
| Gemini planner, tools, LLM judge | ✅ Local SSE smokes against the live API (`local_build`). Primary `gemini-3.6-flash` returned 503/429 (high demand / rate limits); the existing fallback `gemini-3.5-flash-lite` answered, with `degraded=true`. Refund chain: verified identity, policy retrieval above 0.55, $25 refund approved (Pro limit $50), LLM judge supported. An out-of-scope sports question escalated immediately. A Pro-plan policy question was judged supported. |
| Gemini Live voice | ✅ Local `/ws/voice` reached `ready` in `gemini-live` mode (`gemini-2.5-flash-native-audio-preview-12-2025`). A text turn called the shared support agent, the judge supported the Pro-plan answer, and native audio plus a transcript streamed back. Live websockets need API version `v1alpha` or `v1beta` (v1 returns 404). Microphone barge-in against Live was not re-tested in this run. |
| Hosted API (Render free) | ✅ `https://blkdmnd-support-agent-api.onrender.com`: `/health`, refund chain, out-of-scope escalation, grounded policy answer and a Gemini Live voice `ready` all checked against the hosted URL (`live_verified`). It currently runs with in-memory vector and session stores; the Supabase pgvector path is covered by tests but not yet connected on the hosted instance. The free tier sleeps when idle, so the first request can be slow. |
| Hosted web (Vercel) | ✅ Preview (branch `docs/live-demo`, Next.js 15.5.29): https://blkdmnd-support-agent-git-doc-bb4819-blkdmnds-projects-c3c9a4c0.vercel.app. Public (Vercel Authentication off). The production alias `https://blkdmnd-support-agent-blkdmnds-projects-c3c9a4c0.vercel.app` returns 404 until this branch is merged to `main` and production is redeployed. |
| Speech in mock mode | ⚠️ Speech-to-text and text-to-speech are **stubs**, labeled in the UI. Audio streaming, voice-activity detection and barge-in are real |

## Run it

**Demo (one command):** `scripts/demo.sh`. It needs `uv`, Node 20+ and Python 3.12, and installs dependencies on first run. The demo script is in [`docs/DEMO.md`](docs/DEMO.md).

**Development:**
```bash
cd apps/api && uv venv -p 3.12 && uv pip install -e ".[dev,agent]" && .venv/bin/uvicorn app.main:app --reload
cd apps/web && npm install && npm run dev
```

**All checks:** `scripts/check.sh` runs ruff, mypy, pytest, tsc, web tests, next build and gitleaks. Add `E2E=1` for the browser test.

**Mock → real:** set `GEMINI_API_KEY` to switch the planner, embeddings, judge and voice to Gemini. Set `DATABASE_URL` with `VECTOR_BACKEND=pgvector` and `SESSION_BACKEND=postgres` for Postgres. All settings are in [`.env.example`](.env.example). Never commit `.env`.

## Repo map
```
apps/api   FastAPI · agent/ (graph, planner, orchestrator) · tools/ · rag/ · llm/ · voice/ · guardrails · memory · obs
apps/web   Next.js · components/ (Chat, StatusTimeline, ObservabilityDrawer, VoicePanel) · lib/ · e2e/
docs       CASE_STUDY · DEMO · LOOM_SCRIPT · DEPLOY · agent-graph · img/
```

## License
MIT © 2026 Greg Dukes / BLKDMND
