import type { TurnTrace } from "./state";

export type Span = { name: string; kind: string; ms: number; [k: string]: unknown };
export type Totals = { turns: number; inputTokens: number; outputTokens: number; estCostUsd: number; avgE2eMs: number | null };

export function spansOf(t: TurnTrace): Span[] {
  const s = t.trace?.spans;
  return Array.isArray(s) ? (s as Span[]) : [];
}

/** Session totals across completed turns. Only uses numbers the server or browser measured. */
export function totals(turns: TurnTrace[]): Totals {
  const done = turns.filter((t) => t.trace);
  const sum = (k: string) => done.reduce((a, t) => a + Number((t.trace as Record<string, unknown>)[k] ?? 0), 0);
  const e2e = turns.map((t) => t.e2eMs).filter((x): x is number => typeof x === "number");
  return {
    turns: done.length,
    inputTokens: sum("input_tokens"),
    outputTokens: sum("output_tokens"),
    estCostUsd: Number(sum("est_cost_usd").toFixed(6)),
    avgE2eMs: e2e.length ? Math.round(e2e.reduce((a, b) => a + b, 0) / e2e.length) : null,
  };
}
