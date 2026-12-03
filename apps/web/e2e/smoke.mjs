// End-to-end smoke test in headless Chrome against a locally running API (mock mode) + web app.
// Uses a generated WAV as a fake microphone: silence, then a tone burst (barge-in), then silence.
// Usage: API on :8000, web on :3000, then `node e2e/smoke.mjs` (CHROME=/path/to/chrome to override).
import { chromium } from "playwright-core";
import { mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const WEB = process.env.WEB_URL ?? "http://localhost:3000";
const wav = join(tmpdir(), "fake-mic.wav");
{
  const rate = 16000, secs = 12, n = rate * secs, data = Buffer.alloc(44 + n * 2);
  data.write("RIFF", 0); data.writeUInt32LE(36 + n * 2, 4); data.write("WAVEfmt ", 8);
  data.writeUInt32LE(16, 16); data.writeUInt16LE(1, 20); data.writeUInt16LE(1, 22);
  data.writeUInt32LE(rate, 24); data.writeUInt32LE(rate * 2, 28); data.writeUInt16LE(2, 32);
  data.writeUInt16LE(16, 34); data.write("data", 36); data.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    const loud = t > 3.5 && t < 4.7; // "customer talks over the agent" ~2.5s after the voice turn starts
    data.writeInt16LE(loud ? Math.round(9000 * Math.sin(2 * Math.PI * 220 * t)) : 0, 44 + i * 2);
  }
  writeFileSync(wav, data);
}

const browser = await chromium.launch({
  executablePath: process.env.CHROME ?? "/usr/bin/google-chrome",
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
         `--use-file-for-fake-audio-capture=${wav}`, "--autoplay-policy=no-user-gesture-required"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
// SHOTS_DIR=docs/img captures demo screenshots at key moments (used for the README / DEMO.md).
const SHOTS = process.env.SHOTS_DIR;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const shot = async (name) => { if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}.png`) }); };
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
const results = [];
const check = (name, ok, extra = "") => { results.push({ name, ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name} ${extra}`); };

await page.goto(WEB);
await page.getByText(/API up/).waitFor({ timeout: 20000 });
check("health pill shows API up", true);

// Chat: three-tool refund chain streams into the UI
await page.getByRole("button", { name: /C-1001, pin 4321\. Please refund \$25/ }).click();
await page.locator(".msg.assistant", { hasText: "Refund RF-" }).first().waitFor({ timeout: 20000 });
const steps = await page.locator(".chat .timeline .step").allTextContents();
check("chat refund answered with tool chain", ["verify_identity · complete", "get_policy_by_tier · complete", "issue_refund · complete"].every((s) => steps.some((x) => x.includes(s))), `(${steps.length} steps)`);
const drawerOk = await page.locator(".turns li", { hasText: " ms" }).first().waitFor({ timeout: 10000 }).then(() => true, () => false);
check("drawer shows a turn with latency", drawerOk && /\d+ ms/.test(await page.locator(".kpis").innerText()));
await shot("01-refund-chain-and-drawer");

// Out-of-scope -> escalation
await page.getByRole("button", { name: "Who won the football game last night?" }).click();
await page.locator(".escalated").waitFor({ timeout: 20000 });
check("out-of-scope question escalates", true);
await shot("02-out-of-scope-escalation");

// Simulated tool failure -> graceful banner
await page.getByLabel("Simulate a failure").selectOption("tool_failure");
await page.getByLabel("Message").fill("C-1001 pin 4321 refund $5");
await page.getByRole("button", { name: "Send" }).click();
await page.locator(".banner.warn", { hasText: "temporarily unavailable" }).waitFor({ timeout: 20000 });
check("tool failure shows graceful fallback", true);
await shot("03-tool-failure-banner");
await page.getByLabel("Simulate a failure").selectOption("");

// Voice: same session; mic streams; agent speaks; customer barge-in interrupts
await page.getByRole("button", { name: "Start voice" }).click();
await page.getByText("mode: mock").waitFor({ timeout: 10000 });
await page.locator(".phrase").filter({ hasText: "Refund $20" }).getByRole("button", { name: "send" }).click();
await page.locator(".line.assistant", { hasText: "Refund RF-" }).waitFor({ timeout: 20000 });
check("voice turn reuses chat identity (shared memory) and refunds", true);
const interrupted = await page.locator(".line.assistant", { hasText: "[interrupted]" }).first()
  .waitFor({ timeout: 15000 }).then(() => true, () => false);
check("customer barge-in interrupts agent audio", interrupted);
await page.locator(".line.assistant", { hasText: "[interrupted]" }).first().scrollIntoViewIfNeeded().catch(() => {});
await shot("04-voice-barge-in");
await page.getByRole("button", { name: "Stop voice" }).click();
check("no uncaught page errors", errors.length === 0, errors.join(" | "));

await page.screenshot({ path: process.env.SHOT ?? join(tmpdir(), "e2e.png"), fullPage: true });
await browser.close();
const failed = results.filter((r) => !r.ok).length;
console.log(`${results.length - failed}/${results.length} e2e checks passed`);
process.exit(failed ? 1 : 0);
