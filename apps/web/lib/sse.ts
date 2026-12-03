// Minimal SSE parser for fetch() streams (POST bodies aren't supported by EventSource).
export type AgentEvent = { type: string; data: Record<string, unknown>; seq?: number; ts?: number };

export function parseSSE(buffer: string): { events: AgentEvent[]; rest: string } {
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  const events: AgentEvent[] = [];
  for (const block of blocks) {
    let type = "message";
    let data = "";
    for (const line of block.split("\n")) {
      if (line.startsWith("event: ")) type = line.slice(7);
      else if (line.startsWith("id: ")) continue;
      else if (line.startsWith("data: ")) data += line.slice(6);
    }
    if (data) {
      const parsed = JSON.parse(data) as { data: Record<string, unknown>; seq?: number; ts?: number };
      events.push({ type, data: parsed.data, seq: parsed.seq, ts: parsed.ts });
    }
  }
  return { events, rest };
}
