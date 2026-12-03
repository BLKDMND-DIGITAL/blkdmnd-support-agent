import { test } from "node:test";
import assert from "node:assert/strict";
import { totals } from "./metrics.ts";
import type { TurnTrace } from "./state.ts";

test("totals sum server-reported tokens and cost, average client e2e", () => {
  const mk = (i: number, o: number, c: number, e2e: number): TurnTrace => ({
    id: String(i), channel: "text", question: "q", startedAt: 0, steps: [], e2eMs: e2e,
    trace: { input_tokens: i, output_tokens: o, est_cost_usd: c, spans: [] },
  });
  const t = totals([mk(100, 20, 0.0001, 300), mk(50, 10, 0.00005, 500)]);
  assert.deepEqual(t, { turns: 2, inputTokens: 150, outputTokens: 30, estCostUsd: 0.00015, avgE2eMs: 400 });
});
