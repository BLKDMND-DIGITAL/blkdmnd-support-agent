import { test } from "node:test";
import assert from "node:assert/strict";
import { BargeIn, downsampleToPcm16, pcm16ToFloat32, rms } from "./audio.ts";

test("48k -> 16k downsample keeps duration and amplitude", () => {
  const n = 4800;
  const x = new Float32Array(n).map((_, i) => 0.5 * Math.sin((2 * Math.PI * 440 * i) / 48000));
  const y = downsampleToPcm16(x, 48000, 16000);
  assert.equal(y.length, 1600);
  const back = pcm16ToFloat32(y.buffer as ArrayBuffer);
  assert.ok(Math.abs(rms(back) - rms(x)) < 0.02);
});

test("barge-in needs consecutive loud frames and only while agent speaks", () => {
  const b = new BargeIn(0.04, 3);
  assert.equal(b.feed(0.1, false), false);
  assert.equal(b.feed(0.1, true), false);
  assert.equal(b.feed(0.1, true), false);
  assert.equal(b.feed(0.1, true), true);
  assert.equal(b.feed(0.01, true), false);
});
