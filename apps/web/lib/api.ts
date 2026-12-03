export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const WS_URL = API_URL.replace(/^http/, "ws");

export type DemoFault = "" | "tool_failure" | "llm_timeout" | "llm_rate_limit";

export function getSessionId(): string {
  if (typeof window === "undefined") return "ssr";
  const key = "blkdmnd-support-session";
  let id = window.localStorage.getItem(key);
  if (!id) {
    id = crypto.randomUUID().replace(/-/g, "");
    window.localStorage.setItem(key, id);
  }
  return id;
}

export function resetSessionId(): string {
  window.localStorage.removeItem("blkdmnd-support-session");
  return getSessionId();
}
