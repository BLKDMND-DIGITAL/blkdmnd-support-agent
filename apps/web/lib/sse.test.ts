import { test } from "node:test";
import assert from "node:assert/strict";
import { parseSSE } from "./sse.ts";

test("parses complete events and keeps the partial remainder", () => {
  const buf = 'event: status\ndata: {"data":{"label":"Searching..."}}\n\nevent: tok';
  const { events, rest } = parseSSE(buf);
  assert.equal(events.length, 1);
  assert.equal(events[0].type, "status");
  assert.equal(events[0].data.label, "Searching...");
  assert.equal(rest, "event: tok");
});
