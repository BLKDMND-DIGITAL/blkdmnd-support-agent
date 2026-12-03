"use client";
import type { DemoFault } from "@/lib/api";
import { useAgent } from "./AgentProvider";

const FAULTS: { v: DemoFault; label: string }[] = [
  { v: "", label: "No fault" },
  { v: "tool_failure", label: "Tool failure" },
  { v: "llm_timeout", label: "LLM timeout" },
  { v: "llm_rate_limit", label: "LLM rate limit (429)" },
];

export default function Header() {
  const { backend, mode, fault, setFault, newSession, sessionId } = useAgent();
  return (
    <header className="top">
      <div>
        <h1>BLKDMND Support Agent</h1>
        <p className="muted small">by Greg Dukes · fictional company “Halo Storage” · mock data only</p>
      </div>
      <div className="controls">
        <span className={`pill ${backend}`}>
          {backend === "up" ? `API up · ${mode}` : backend === "waking" ? "Waking backend… (free tier, ~1 min)" : backend === "down" ? "API unreachable" : "Checking API…"}
        </span>
        <label className="small">
          Simulate:{" "}
          <select value={fault} onChange={(e) => setFault(e.target.value as DemoFault)} aria-label="Simulate a failure">
            {FAULTS.map((f) => <option key={f.v} value={f.v}>{f.label}</option>)}
          </select>
        </label>
        <button type="button" className="ghost" onClick={newSession} title={`Session ${sessionId}`}>New session</button>
      </div>
    </header>
  );
}
