# Loom script — blkdmnd-support-agent (4:00–4:30 spoken)

A first-person recording script. Loom's free plan caps videos at **5 minutes**. This is written to land between **4:00 and 4:30** at a normal pace (about 140–150 words/minute). The mock-mode path is **about 4:15**.

**Before you hit record**
- Start the app from the live demo (https://blkdmnd-support-agent-git-doc-bb4819-blkdmnds-projects-c3c9a4c0.vercel.app) or locally with `scripts/demo.sh`. Do a dry run of every click, then **New session** so the recording starts clean.
- Grant the browser microphone permission beforehand, so the prompt doesn't eat time.
- The header pill tells you the mode: `API up · mock` or `API up · gemini`.
- Lines marked **[MOCK]** and **[GEMINI]** are alternatives. Say only the one that matches the pill. If a Gemini beat can't run, use the mock line. Don't invent a result.
- Every number here comes from local **mock-mode** test runs. Don't quote any other figures.

**On-screen cues** are in *italics*. **Say** is spoken.

---

### 0:00–0:22 · The problem
**On screen:** the app at rest — header, empty chat, observability drawer open on the right, voice panel idle.

**Say:**
Hi, I'm Greg Dukes. This is a customer-support agent I designed for a fictional company, Halo Storage. I wanted an agent that can actually *do* things — verify a customer, look up policy, issue a refund — and that hands off to a human when it isn't sure. Chat and voice share one memory, and every step shows up in this drawer.

**[MOCK]** This is mock mode: no API keys, a rule-based planner, and labeled stand-ins for speech. The audio stream and interruptions are real.
**[GEMINI]** This is running on Gemini: the planner, the embeddings, and live voice.

---

### 0:22–1:05 · Refund chain
**On screen:** click *"I'm C-1001, pin 4321. Please refund $25 for my last charge."* Let the status chips stream. Don't talk over the first second of motion.

**Say:**
A 25-dollar refund for a Pro customer. Watch the chips: it verifies identity, looks up the policy for that tier, checks its confidence, and only then issues the refund. Three tools in a chain. The limit comes from the policy, and the answer quotes it.

---

### 1:05–1:32 · Observability drawer
**On screen:** the right-hand drawer from that turn. Point at the KPI row and the span table, then at the masked PIN. Optionally expand **prompt** on the `answer` span. Point at the guardrail verdicts.

**Say:**
This drawer is how I see inside the agent. End-to-end latency, tokens, and an *estimated* cost — that's at paid list prices, even on the free tier. The PIN is masked in the trace, so it doesn't leak into logs.

**[MOCK]** Grounding passed, and the AI fact-check is marked skipped — that judge only runs when Gemini is on.
**[GEMINI]** Grounding passed, and the Gemini judge also ran on this answer.

---

### 1:32–1:55 · Off-topic escalation
**On screen:** click *"Who won the football game last night?"* Wait for the ticket and the red similarity chip.

**Say:**
Now an off-topic question: who won the game last night? There's no Halo Storage policy for that, so the agent doesn't guess. Similarity falls below the bar, it files a ticket, and a human would take it from here.

---

### 1:55–2:18 · Tool-failure banner
**On screen:** set **Simulate** to `tool_failure`. Send `C-1001 pin 4321 refund $5`. Wait for the warning banner and the escalation. Set **Simulate** back to *No fault* before voice.

**Say:**
I also wanted failure to look calm. This menu can break a tool on purpose. Verify errors, the user gets a clear banner, and the case escalates. It doesn't hang, and it doesn't pretend the refund went through.

---

### 2:18–3:00 · Voice and barge-in
**On screen:** **Start voice**. Accept the mic prompt if it appears. Point at *Same session as chat*. Click **send** next to *"Refund $20 for my last charge."* While the agent is speaking, talk over it — a short "sorry, hold on" is enough. Point at the waveforms and the `[interrupted]` line, then **Stop voice**.

**Say:**
Voice uses the same session, so I don't have to verify again. A 20-dollar refund, this time by voice. You'll see waveforms on both sides.

**[MOCK]** Speech-to-text and the voice are stubs — that's a tone, and the UI says so. What *is* real is the audio stream, voice-activity detection, and interruption.
**[GEMINI]** This is Gemini Live. It calls the same support agent as a tool, so voice and chat share one brain.

If I talk over it… it stops. That's barge-in on both ends: the browser cuts playback immediately, and the server cancels the reply.

---

### 3:00–3:28 · Architecture
**On screen:** the README mermaid diagram. Or open **Agent graph** in the drawer, then cut to the README if that's cleaner.

**Say:**
The web app is Next.js: chat over server-sent events, voice over a WebSocket, and this drawer. The backend is FastAPI. A LangGraph loop plans, acts, then answers, asks, or escalates. The planner is swappable — rules in mock mode, Gemini function calling in real mode. Safety rules live in code, not the prompt: policy before answering, no refund without a verified identity, a six-step cap, PINs always redacted. Voice goes through our server so the key stays off the browser and voice can share tools and memory with chat.

The stack is the one I already work in day to day: GitHub for the repo, Vercel for the web app, Supabase for Postgres and pgvector, Gemini for the models, and my own agent workflow for building. This project plugged into that setup rather than needing anything new. I'm not claiming it has run in production for any length of time or had real users; it's a demo with fictional data.

---

### 3:28–3:50 · Guardrails
**On screen:** the README *What's verified* table, or the escalation turn in the drawer.

**Say:**
Two layers, then a judge: a similarity bar on retrieval, then a grounding check that the answer is supported by the documents we found. In Gemini mode, an LLM judge also runs. I measured the bar on 20 labeled questions, 11 in-scope and 9 out-of-scope. In mock mode, with the offline hashing embedder, 0.10 answers 91 percent of in-scope questions and escalates 100 percent of the out-of-scope ones. That's mock mode only. On real Gemini embeddings I set the bar at 0.55: 100 percent precision, 100 percent recall, and 100 percent of out-of-scope questions escalated on that same 20-question set.

---

### 3:50–4:08 · Production readiness and tests
**On screen:** the same *What's verified* table. Don't start a new test run on camera.

**Say:**
Production-wise: timeouts, retries, a circuit breaker, a fallback model, rate limits, and a per-turn time limit. Locally, in mock mode: 61 API tests pass, including pgvector against embedded Postgres; 6 web unit tests pass; and 8 of 8 end-to-end checks pass in headless Chrome — this refund chain, the drawer, escalation, the failure banner, shared memory, and barge-in. Against live Gemini I also confirmed the refund chain, an out-of-scope escalation, a grounded policy answer, and a Gemini Live voice turn. When the primary model was busy, the fallback answered and the UI marked the turn as degraded.

**[GEMINI]** Those automated counts are from mock mode. The Gemini paths are written and type-checked, and what you just watched is the live check.

---

### 4:08–4:20 · How it was built
**On screen:** the app, or the README opening paragraph.

**Say:**
One honest note: I designed the architecture, set the constraints, and made the calls. AI coding agents wrote most of the code under my direction. The README says exactly what's verified and what isn't. Thanks for watching.

---

## Timing checklist (aim 4:15; hard cap 5:00)

| Beat | Target | If you're running long |
|---|---|---|
| Problem | 0:22 | Drop "chat and voice share one memory." |
| Refund chain | 0:43 | Don't name every chip. |
| Drawer | 0:27 | Skip expanding the prompt. |
| Escalation | 0:23 | One sentence: "no policy, so we escalate." |
| Tool failure | 0:23 | Don't restate the ticket. |
| Voice | 0:42 | One barge-in; skip "both ends." |
| Architecture | 0:28 | Skip the hop trade-off. |
| Guardrails | 0:22 | Keep 91 / 100 and the mock-mode caveat. They're the point. |
| Tests + close | 0:30 | Don't improvise extra metrics. |

## If something breaks on camera
- **Backend waking up:** say "free-tier cold start, about a minute," wait, or cut and resume.
- **No mic / permission prompt:** skip barge-in, say so, and go to architecture. Don't fake an interruption.
- **A turn errors:** show the banner and continue. That's in character.
- **Wrong mode:** don't claim Gemini if the pill says mock, or the other way around.
