"use client";
import { useEffect, useState } from "react";
import { API_URL } from "@/lib/api";
import { spansOf, totals } from "@/lib/metrics";
import { useAgent } from "./AgentProvider";

export default function ObservabilityDrawer() {
  const { turns, sessionId } = useAgent();
  const [open, setOpen] = useState(true);
  const [graph, setGraph] = useState<string>("");
  const [sel, setSel] = useState<string | null>(null);
  const t = totals(turns);
  const turn = turns.find((x) => x.id === sel) ?? turns[turns.length - 1];

  useEffect(() => {
    if (!open || graph) return;
    fetch(`${API_URL}/api/graph`).then((r) => r.json()).then((b: { mermaid: string }) => setGraph(b.mermaid)).catch(() => {});
  }, [open, graph]);

  return (
    <aside className={`drawer ${open ? "open" : ""}`} aria-label="Observability">
      <button type="button" className="drawer-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Hide" : "Show"} observability
      </button>
      {open && (
        <div className="drawer-body">
          <div className="kpis">
            <div><b>{t.turns}</b><span>turns</span></div>
            <div><b>{t.avgE2eMs ?? "–"}{t.avgE2eMs !== null && " ms"}</b><span>avg end-to-end</span></div>
            <div><b>{t.inputTokens} / {t.outputTokens}</b><span>tokens in / out</span></div>
            <div><b>${t.estCostUsd.toFixed(6)}</b><span>est. cost*</span></div>
          </div>
          <p className="muted small">*Estimated at Gemini paid-tier list prices; the demo runs on the free tier. In mock mode tokens are approximated (~4 chars/token). Session {sessionId.slice(0, 8)}…</p>

          <h3>Turns</h3>
          <ul className="turns">
            {turns.slice().reverse().map((x) => (
              <li key={x.id}>
                <button type="button" className={`ghost ${turn?.id === x.id ? "sel" : ""}`} onClick={() => setSel(x.id)}>
                  [{x.channel}] {x.question.slice(0, 48)}{x.question.length > 48 ? "…" : ""}
                  {x.e2eMs !== undefined && ` · ${Math.round(x.e2eMs)} ms`}
                  {x.done?.escalated && " · escalated"}{x.done?.degraded && " · degraded"}
                </button>
              </li>
            ))}
          </ul>

          {turn && (
            <>
              <h3>Trace</h3>
              <p className="small muted">
                First event after {turn.firstEventMs !== undefined ? Math.round(turn.firstEventMs) : "–"} ms (browser) ·
                server time {String((turn.trace as Record<string, unknown> | undefined)?.e2e_ms ?? "–")} ms ·
                agent steps {turn.done?.steps ?? "–"}
              </p>
              <table className="spans">
                <thead><tr><th>span</th><th>kind</th><th>ms</th><th>details</th></tr></thead>
                <tbody>
                  {spansOf(turn).map((s, i) => {
                    const { name, kind, ms, prompt, ...rest } = s;
                    return (
                      <tr key={i} className={rest.error ? "bad" : ""}>
                        <td>{name}</td><td>{kind}</td><td>{ms}</td>
                        <td>
                          <code>{JSON.stringify(rest).slice(0, 160)}</code>
                          {typeof prompt === "string" && (
                            <details><summary>prompt</summary><pre>{prompt}</pre></details>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <h3>Guardrails</h3>
              <ul className="small">
                {turn.steps.filter((s) => s.kind === "guardrail").map((s, i) => (
                  <li key={i} className={s.ok ? "okc" : "badc"}>{s.label} — {s.detail}</li>
                ))}
              </ul>
            </>
          )}
          <details>
            <summary>Agent graph (LangGraph)</summary>
            <pre>{graph || "loading…"}</pre>
          </details>
        </div>
      )}
    </aside>
  );
}
