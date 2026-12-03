# Demo script (3–4 minutes, mock mode)

Everything below works with **no API keys**. Start it with one command:

```bash
scripts/demo.sh        # installs deps on first run, then serves http://localhost:3000 (API on :8000)
```

Mock mode means a rule-based planner, offline hashing embeddings and **stubbed** speech-to-text and text-to-speech. The stubs are labeled in the UI. Audio streaming, voice-activity detection and barge-in are real. Screenshots below come from the automated headless-Chrome run (`E2E=1 SHOTS_DIR=$PWD/docs/img scripts/check.sh`; set `E2E_API_PORT`/`E2E_WEB_PORT` if 8010/3010 are busy).

| Time | Beat | What to do | What to point out |
|---|---|---|---|
| 0:00–0:20 | **Intro** | Show the page. The header pill reads `API up · mock`. | One agent behind chat and voice. Fictional "Halo Storage" data. No keys needed. |
| 0:20–1:10 | **Refund chain** | Click the suggestion *"I'm C-1001, pin 4321. Please refund $25 for my last charge."* | The status chips stream live: `verify_identity` → `get_policy_by_tier` → guardrail similarity → `issue_refund` → grounding check. The refund respects the tier limit, and the answer quotes policy. |
| 1:10–1:40 | **Observability drawer** | Look at the right-hand panel. Expand **prompt** on the `answer` span. | Per-span latency, tokens, the *estimated* cost, the PIN shown as `***`, the guardrail verdicts, and the LLM judge marked *skipped in mock mode*. |
| 1:40–2:05 | **Off-topic escalation** | Click *"Who won the football game last night?"* | Top similarity falls below the threshold, so the agent creates a human-escalation ticket instead of guessing. |
| 2:05–2:35 | **Tool failure** | Set **Simulate → tool_failure**, then send `C-1001 pin 4321 refund $5`. Set Simulate back to *No fault*. | The tool errors mid-conversation, the user sees a calm banner, and the case escalates with a ticket. Nothing crashes. |
| 2:35–3:30 | **Voice + barge-in** | Click **Start voice**. Next to *"Refund $20 for my last charge"*, click **send**. While the agent "speaks" (tone), talk over it. | Same session, so no re-verification is needed. The waveforms move both ways. Talking over the agent stops playback instantly and marks the reply `[interrupted]`. |
| 3:30–3:50 | **Wrap** | Point at the README's *verified vs not* table. | Mock mode is fully tested. The real-Gemini paths are written but not yet exercised against the live API. |

## Screenshots

| | |
|---|---|
| ![Refund chain and observability drawer](img/01-refund-chain-and-drawer.png) | ![Out-of-scope escalation](img/02-out-of-scope-escalation.png) |
| ![Tool-failure banner](img/03-tool-failure-banner.png) | ![Voice barge-in](img/04-voice-barge-in.png) |

## Troubleshooting
- **Port in use:** run `API_PORT=8001 WEB_PORT=3001 scripts/demo.sh`.
- **Voice needs a microphone permission prompt** in a normal browser. The automated test uses a fake mic.
- **Barge-in in mock mode** triggers on any loud audio. There's no real speech recognition without a key.
