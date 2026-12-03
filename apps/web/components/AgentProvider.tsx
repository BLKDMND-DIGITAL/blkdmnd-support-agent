"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { API_URL, getSessionId, resetSessionId, type DemoFault } from "@/lib/api";
import type { Msg, TurnTrace } from "@/lib/state";

type Backend = "checking" | "up" | "waking" | "down";

type Ctx = {
  sessionId: string;
  messages: Msg[];
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>;
  turns: TurnTrace[];
  setTurns: React.Dispatch<React.SetStateAction<TurnTrace[]>>;
  fault: DemoFault;
  setFault: (f: DemoFault) => void;
  backend: Backend;
  mode: string;
  newSession: () => void;
};

const AgentCtx = createContext<Ctx | null>(null);

export function AgentProvider({ children }: { children: ReactNode }) {
  const [sessionId, setSessionId] = useState("");
  const [messages, setMessages] = useState<Msg[]>([]);
  const [turns, setTurns] = useState<TurnTrace[]>([]);
  const [fault, setFault] = useState<DemoFault>("");
  const [backend, setBackend] = useState<Backend>("checking");
  const [mode, setMode] = useState("");

  useEffect(() => setSessionId(getSessionId()), []);

  // Cold-start aware health check: free-tier backends sleep when idle and take ~1 min to wake.
  useEffect(() => {
    let cancelled = false;
    let attempt = 0;
    const ping = async () => {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 8000);
      try {
        const r = await fetch(`${API_URL}/health`, { signal: ctrl.signal, cache: "no-store" });
        const body = (await r.json()) as { mode?: string };
        if (!cancelled) {
          setBackend("up");
          setMode(body.mode ?? "");
        }
        return;
      } catch {
        attempt += 1;
        if (!cancelled) setBackend(attempt > 12 ? "down" : "waking");
        if (!cancelled && attempt <= 12) setTimeout(ping, 5000);
      } finally {
        clearTimeout(timer);
      }
    };
    void ping();
    return () => {
      cancelled = true;
    };
  }, []);

  const newSession = useCallback(() => {
    setSessionId(resetSessionId());
    setMessages([]);
    setTurns([]);
  }, []);

  const value = useMemo(
    () => ({ sessionId, messages, setMessages, turns, setTurns, fault, setFault, backend, mode, newSession }),
    [sessionId, messages, turns, fault, backend, mode, newSession],
  );
  return <AgentCtx.Provider value={value}>{children}</AgentCtx.Provider>;
}

export function useAgent(): Ctx {
  const c = useContext(AgentCtx);
  if (!c) throw new Error("useAgent must be used inside AgentProvider");
  return c;
}
