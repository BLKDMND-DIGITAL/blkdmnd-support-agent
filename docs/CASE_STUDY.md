# Case study: blkdmnd-support-agent

A customer-support agent that can *do* work — verify a customer, look up the policy for their plan, issue a refund — and that hands the conversation to a human when it isn't confident. Chat and voice share one memory, and every step is visible.

I designed the architecture, set the constraints and made the calls. AI coding agents wrote most of the code under my direction.

The demo company, "Halo Storage", is fictional. All customers, PINs and policies are made up. The [README](../README.md) has the architecture diagram, how to run the app, and the full "what's verified" table. This page is the reasoning behind the design.

## Decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| **LangGraph, with a swappable planner** (rule-based mock or Gemini function calling) | The graph stays the same in both modes. Tool declarations are generated from the same Pydantic models that validate tool arguments, so the menu the model sees can't drift from the code | More structure than a single prompt loop |
| **Safety rules in code, not the prompt**: policy before answering, no refund without a verified identity, a 6-step cap, PINs redacted everywhere | Refunds move money, and prompts can be ignored | Less flexible, on purpose |
| **Chunking by H2 section**, with ~260-word windows, 40-word overlap and `tiers[]` tags | A rule stays with its conditions, and retrieval is filtered by the customer's tier. IDs, PINs and amounts are stripped from the query before embedding — they diluted similarity and caused false escalations | Policies are expected to be Markdown with headings |
| **Two-layer guardrail, plus a judge**: similarity threshold → lexical grounding → Gemini LLM judge (real mode only), combined into a confidence score | Covers both "nothing relevant found" and "answer not supported by what was found" | Sometimes escalates something a human would answer. That's the safer kind of mistake |
| **SSE for chat, WebSocket for voice** | Chat only needs server→browser events; voice needs audio both ways | Two transports to maintain |
| **Voice relayed through the backend** | The API key stays server-side, and voice shares tools and memory with chat | One extra network hop |
| **Barge-in on both ends** | The browser stops playback instantly; the server's voice-activity detection cancels the reply | Two places to keep in sync |
| **ResilientLLM**: timeout, exponential backoff with jitter, circuit breaker, fallback model | Free-tier model calls time out and rate-limit. The UI shows "degraded" when the fallback answers | Slower answers when the primary model struggles |
| **Keyless mock mode by default** | Anyone can run it, and tests are deterministic | The hashing embedder is much weaker than real embeddings, so it gets its own threshold |
| **Free-tier hosting target** (Render, Vercel, Supabase) | A public demo shouldn't require a paid plan | Cold starts. The UI shows a "waking backend" message. Cost figures in the drawer are *estimates at paid list prices* |

## Guardrails

The confidence bar was measured, not guessed, on a labeled set of 20 questions (11 in-scope, 9 out-of-scope) in `apps/api/tests/fixtures/guardrail_eval.json`.

In **mock mode**, with the offline hashing embedder, a threshold of **0.10** answers **91%** of in-scope questions and escalates **100%** of out-of-scope ones. That is a mock-mode result only. It is not a claim about real Gemini embeddings.

In Gemini mode, the threshold is **0.55**, measured on the same 20-question set with real Gemini embeddings: precision 100%, recall 100%, out-of-scope escalated 100%. An LLM judge also runs, and it is given both the retrieved policy text and any tool outcomes (for example an approved refund) so a correct tool-backed answer is not rejected. Re-measure with `python -m scripts.eval_guardrails` if the corpus or embedder changes.

A second layer checks that the answer is actually supported by the retrieved policy text or those tool outcomes. Low confidence creates a structured escalation ticket instead of a made-up answer.

## What's verified, and what isn't

Mock-mode counts from local runs with no API key:

- **61** API tests pass, including pgvector against an embedded Postgres
- **6** web unit tests pass
- **8/8** headless-Chrome end-to-end checks pass (refund chain, drawer latency, off-topic escalation, tool-failure banner, voice reusing chat identity, barge-in, no page errors)

The Gemini embeddings, planner, LLM judge, and Gemini Live voice have also been exercised locally against the live API (see the README table). Primary `gemini-3.6-flash` was often unavailable (503/429); the fallback `gemini-3.5-flash-lite` answered in degraded mode. Speech-to-text and text-to-speech in mock mode are stubs, labeled in the UI; the audio stream, voice-activity detection and barge-in are real.

## Try it

```bash
scripts/demo.sh   # mock mode, no API keys → http://localhost:3000
```

A 3–4 minute click-through is in [`DEMO.md`](DEMO.md). A spoken recording script is in [`LOOM_SCRIPT.md`](LOOM_SCRIPT.md). Deploy steps are in [`DEPLOY_RUNBOOK.md`](DEPLOY_RUNBOOK.md).
