import type { AgentEvent } from "./sse";

export type Channel = "text" | "voice";
export type Msg = { id: string; role: "user" | "assistant" | "system"; text: string; channel: Channel; pending?: boolean };
export type Step = { label: string; kind: "status" | "tool" | "guardrail" | "error"; ok?: boolean; ts: number; detail?: string };
export type TurnTrace = {
  id: string;
  channel: Channel;
  question: string;
  startedAt: number;
  firstEventMs?: number;
  e2eMs?: number;
  steps: Step[];
  trace?: Record<string, unknown>;
  done?: { escalated: boolean; degraded: boolean; reason?: string | null; steps: number };
};

/** Pure reducer from agent events to a step timeline (unit-tested). */
export function applyEvent(t: TurnTrace, ev: AgentEvent, now: number): TurnTrace {
  const d = ev.data;
  const next: TurnTrace = { ...t, steps: [...t.steps] };
  if (next.firstEventMs === undefined && ev.type !== "session") next.firstEventMs = now - t.startedAt;
  switch (ev.type) {
    case "status":
      next.steps.push({ label: String(d.label), kind: "status", ts: now });
      break;
    case "tool": {
      const phase = String(d.phase);
      next.steps.push({
        label: `${String(d.name)} · ${phase}`,
        kind: "tool",
        ok: phase === "complete" ? true : phase === "error" ? false : undefined,
        ts: now,
        detail: phase === "start" ? JSON.stringify(d.args ?? {}) : JSON.stringify(d.result ?? d.error ?? {}),
      });
      break;
    }
    case "guardrail":
      next.steps.push({
        label: `guardrail · ${String(d.check)} ${d.ok ? "passed" : "failed"} (${String(d.score)})`,
        kind: "guardrail",
        ok: Boolean(d.ok),
        ts: now,
        detail: String(d.reason ?? ""),
      });
      break;
    case "error":
      next.steps.push({ label: String(d.message), kind: "error", ok: false, ts: now });
      break;
    case "trace":
      next.trace = d;
      break;
    case "done":
      next.e2eMs = now - t.startedAt;
      next.done = {
        escalated: Boolean(d.escalated),
        degraded: Boolean(d.degraded),
        reason: (d.reason as string | null) ?? null,
        steps: Number(d.steps ?? 0),
      };
      break;
  }
  return next;
}
