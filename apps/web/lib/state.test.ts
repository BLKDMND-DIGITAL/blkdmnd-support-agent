import { test } from "node:test";
import assert from "node:assert/strict";
import { applyEvent, type TurnTrace } from "./state.ts";

const base: TurnTrace = { id: "1", channel: "text", question: "q", startedAt: 1000, steps: [] };

test("tool and guardrail events become timeline steps with pass/fail", () => {
  let t = applyEvent(base, { type: "tool", data: { name: "verify_identity", phase: "start", args: { pin: "****" } } }, 1010);
  t = applyEvent(t, { type: "tool", data: { name: "verify_identity", phase: "complete", result: { verified: true } } }, 1020);
  t = applyEvent(t, { type: "guardrail", data: { check: "similarity", ok: false, score: 0.05, reason: "low" } }, 1030);
  assert.equal(t.firstEventMs, 10);
  assert.deepEqual(t.steps.map((s) => s.ok), [undefined, true, false]);
  assert.match(t.steps[2].label, /failed/);
});

test("done records end-to-end latency and escalation", () => {
  const t = applyEvent(base, { type: "done", data: { escalated: true, degraded: false, steps: 3, reason: "low" } }, 1450);
  assert.equal(t.e2eMs, 450);
  assert.equal(t.done?.escalated, true);
});
