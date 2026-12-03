"use client";
import { useRef, useState } from "react";
import { API_URL } from "@/lib/api";
import { parseSSE } from "@/lib/sse";
import { applyEvent, type TurnTrace } from "@/lib/state";
import { useAgent } from "./AgentProvider";
import StatusTimeline from "./StatusTimeline";

const EXAMPLES = [
  "I'm C-1001, pin 4321. Please refund $25 for my last charge.",
  "What does the Pro tier include?",
  "C-1002 pin 1111 refund $40 please",
  "Who won the football game last night?",
  "I want to talk to a real person",
];

export default function Chat() {
  const { sessionId, messages, setMessages, turns, setTurns, fault, backend } = useAgent();
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<{ kind: "error" | "warn"; text: string } | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const textTurns = turns.filter((t) => t.channel === "text");
  const current = textTurns[textTurns.length - 1];

  async function send(text: string) {
    if (!text.trim() || busy || !sessionId) return;
    setBusy(true);
    setBanner(null);
    const turnId = crypto.randomUUID();
    const asstId = `${turnId}-a`;
    setMessages((m) => [...m, { id: `${turnId}-u`, role: "user", text, channel: "text" },
      { id: asstId, role: "assistant", text: "", channel: "text", pending: true }]);
    let turn: TurnTrace = { id: turnId, channel: "text", question: text, startedAt: performance.now(), steps: [] };
    setTurns((t) => [...t, turn]);
    const update = (t: TurnTrace) => setTurns((all) => all.map((x) => (x.id === turnId ? t : x)));

    const ctrl = new AbortController();
    abortRef.current = ctrl;
    const timer = setTimeout(() => ctrl.abort(), 45_000);
    try {
      const headers: Record<string, string> = { "content-type": "application/json" };
      if (fault) headers["X-Demo-Fault"] = fault;
      const res = await fetch(`${API_URL}/api/chat`, {
        method: "POST", headers, signal: ctrl.signal,
        body: JSON.stringify({ message: text, session_id: sessionId }),
      });
      if (res.status === 429) {
        const retry = res.headers.get("Retry-After") ?? "a few";
        setBanner({ kind: "warn", text: `You're sending messages quickly. Please wait ${retry}s and try again.` });
        setMessages((m) => m.filter((x) => x.id !== asstId));
        return;
      }
      if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const parsed = parseSSE(buf + dec.decode(value, { stream: true }));
        buf = parsed.rest;
        for (const ev of parsed.events) {
          turn = applyEvent(turn, ev, performance.now());
          if (ev.type === "token") {
            const delta = String(ev.data.delta ?? "");
            setMessages((m) => m.map((x) => (x.id === asstId ? { ...x, text: x.text + delta } : x)));
          }
          if (ev.type === "error") setBanner({ kind: "warn", text: String(ev.data.message) });
          if (ev.type === "done" && ev.data.degraded)
            setBanner({ kind: "warn", text: "Primary AI model unavailable: answered by the backup model (degraded mode)." });
        }
        update(turn);
      }
    } catch {
      setBanner({
        kind: "error",
        text: ctrl.signal.aborted
          ? "The agent took too long to respond. Your message is safe; please retry."
          : backend !== "up"
            ? "The backend is waking up (free tier). Give it about a minute, then retry."
            : "Connection problem. Please retry.",
      });
    } finally {
      clearTimeout(timer);
      setMessages((m) => m.map((x) => (x.id === asstId ? { ...x, pending: false } : x)).filter((x) => !(x.id === asstId && !x.text)));
      setBusy(false);
    }
  }

  return (
    <section className="panel chat" aria-label="Chat">
      <div className="messages">
        {messages.length === 0 && <p className="muted">Ask about refunds, plans, sync issues or account changes. Demo customers: C-1001 / 4321 (Pro), C-1002 / 1111 (Basic), C-1003 / 2468 (Enterprise, past due).</p>}
        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.role} ${m.pending ? "pending" : ""}`}>
            <span className="who">{m.role === "user" ? "You" : "Agent"}{m.channel === "voice" ? " · voice" : ""}</span>
            {m.text || (m.pending ? "…" : "")}
          </div>
        ))}
      </div>
      {current && <StatusTimeline steps={current.steps} live={busy} />}
      {current?.done?.escalated && <p className="escalated">Escalated to a human: {current.done.reason}</p>}
      {banner && <p className={`banner ${banner.kind}`} role="alert">{banner.text}</p>}
      <form onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; const i = f.elements.namedItem("q") as HTMLInputElement; void send(i.value); i.value = ""; }}>
        <input name="q" aria-label="Message" placeholder="Type a message…" disabled={busy} autoComplete="off" />
        {busy ? <button type="button" onClick={() => abortRef.current?.abort()}>Stop</button> : <button disabled={!sessionId}>Send</button>}
      </form>
      <div className="examples">
        {EXAMPLES.map((e) => <button key={e} type="button" className="ghost" disabled={busy} onClick={() => void send(e)}>{e}</button>)}
      </div>
    </section>
  );
}
