"use client";
import type { Step } from "@/lib/state";

export default function StatusTimeline({ steps, live }: { steps: Step[]; live: boolean }) {
  if (!steps.length) return null;
  return (
    <ol className="timeline" aria-live="polite" aria-label="Agent steps">
      {steps.map((s, i) => {
        const last = i === steps.length - 1;
        const cls = s.ok === true ? "ok" : s.ok === false ? "bad" : live && last ? "run" : "";
        return (
          <li key={i} className={`step ${s.kind} ${cls}`} title={s.detail}>
            <span className="dot" aria-hidden />
            {s.label}
          </li>
        );
      })}
    </ol>
  );
}
