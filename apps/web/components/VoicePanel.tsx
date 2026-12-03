"use client";
import { useEffect, useRef, useState } from "react";
import { WS_URL } from "@/lib/api";
import { BargeIn, downsampleToPcm16, pcm16ToFloat32, rms } from "@/lib/audio";
import { applyEvent, type TurnTrace } from "@/lib/state";
import { useAgent } from "./AgentProvider";
import StatusTimeline from "./StatusTimeline";
import Waveform from "./Waveform";

type Line = { role: "user" | "assistant"; text: string; final: boolean };
const PHRASES = [
  "C-1001 pin 4321, what does my plan include?",
  "Refund $20 for my last charge",
  "My sync is stuck, what should I do?",
  "Who won the game last night?",
];

export default function VoicePanel() {
  const { sessionId, setMessages, setTurns, turns } = useAgent();
  const [on, setOn] = useState(false);
  const [mode, setMode] = useState<string>("");
  const [note, setNote] = useState<string>("");
  const [lines, setLines] = useState<Line[]>([]);
  const [speaking, setSpeaking] = useState(false);
  const [userTalking, setUserTalking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [micAn, setMicAn] = useState<AnalyserNode | null>(null);
  const [outAn, setOutAn] = useState<AnalyserNode | null>(null);
  const ws = useRef<WebSocket | null>(null);
  const micCtx = useRef<AudioContext | null>(null);
  const outCtx = useRef<AudioContext | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const sources = useRef<AudioBufferSourceNode[]>([]);
  const nextT = useRef(0);
  const speakingRef = useRef(false);
  const barge = useRef(new BargeIn());
  const turnRef = useRef<TurnTrace | null>(null);
  const voiceTurns = turns.filter((t) => t.channel === "voice");
  const current = voiceTurns[voiceTurns.length - 1];

  const stopPlayback = () => {
    for (const s of sources.current) { try { s.stop(); } catch { /* already stopped */ } }
    sources.current = [];
    nextT.current = 0;
    speakingRef.current = false;
    setSpeaking(false);
  };

  const play = (buf: ArrayBuffer) => {
    const ctx = outCtx.current;
    if (!ctx) return;
    const f = pcm16ToFloat32(buf);
    const ab = ctx.createBuffer(1, f.length, 24000);
    ab.copyToChannel(f as Float32Array<ArrayBuffer>, 0);
    const src = ctx.createBufferSource();
    src.buffer = ab;
    src.connect(outAnRef.current ?? ctx.destination);
    const t = Math.max(ctx.currentTime + 0.02, nextT.current);
    src.start(t);
    nextT.current = t + ab.duration;
    sources.current.push(src);
    src.onended = () => { sources.current = sources.current.filter((s) => s !== src); };
    speakingRef.current = true;
    setSpeaking(true);
  };
  const outAnRef = useRef<AnalyserNode | null>(null);

  const startTurn = (question: string) => {
    const t: TurnTrace = { id: crypto.randomUUID(), channel: "voice", question, startedAt: performance.now(), steps: [] };
    turnRef.current = t;
    setTurns((all) => [...all, t]);
    setMessages((m) => [...m, { id: `${t.id}-u`, role: "user", text: question, channel: "voice" }]);
  };

  const onJson = (m: Record<string, unknown>) => {
    switch (m.type) {
      case "ready": setMode(String(m.mode)); setNote(String(m.note ?? "")); break;
      case "transcript": {
        const line: Line = { role: m.role as Line["role"], text: String(m.text), final: Boolean(m.final) };
        setLines((ls) => {
          const last = ls[ls.length - 1];
          if (last && !last.final && last.role === line.role) return [...ls.slice(0, -1), line];
          return [...ls.slice(-30), line];
        });
        if (line.final && line.role === "user" && !line.text.startsWith("[mock STT")) startTurn(line.text);
        if (line.final && line.role === "assistant" && line.text)
          setMessages((ms) => [...ms, { id: crypto.randomUUID(), role: "assistant", text: line.text, channel: "voice" }]);
        break;
      }
      case "agent_event": {
        const ev = m.event as { type: string; data: Record<string, unknown> };
        const t = turnRef.current;
        if (t) {
          const nt = applyEvent(t, ev, performance.now());
          turnRef.current = nt;
          setTurns((all) => all.map((x) => (x.id === nt.id ? nt : x)));
        }
        break;
      }
      case "speaking": if (m.state === "end") { speakingRef.current = false; setSpeaking(false); } break;
      case "interrupted": stopPlayback(); setLines((ls) => [...ls, { role: "assistant", text: "[interrupted]", final: true }]); break;
      case "vad": setUserTalking(m.state === "speech"); break;
      case "error": setError(String(m.message)); break;
    }
  };

  async function start() {
    setError(null);
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      stream.current = media;
      const mc = new AudioContext();
      micCtx.current = mc;
      await mc.audioWorklet.addModule("/mic-worklet.js");
      const srcNode = mc.createMediaStreamSource(media);
      const an = mc.createAnalyser(); an.fftSize = 1024;
      const node = new AudioWorkletNode(mc, "mic-processor");
      srcNode.connect(an); srcNode.connect(node);
      setMicAn(an);
      const oc = new AudioContext({ sampleRate: 24000 });
      outCtx.current = oc;
      const oan = oc.createAnalyser(); oan.fftSize = 1024; oan.connect(oc.destination);
      outAnRef.current = oan; setOutAn(oan);

      const sock = new WebSocket(`${WS_URL}/ws/voice?session_id=${sessionId}`);
      sock.binaryType = "arraybuffer";
      ws.current = sock;
      sock.onmessage = (e) => (typeof e.data === "string" ? onJson(JSON.parse(e.data)) : play(e.data as ArrayBuffer));
      sock.onclose = (e) => { if (e.code !== 1000) setError(e.code === 1013 ? "Too many voice sessions open." : "Voice connection closed. You can keep chatting by text."); stop(false); };
      sock.onerror = () => setError("Voice connection failed — the backend may be waking up. Retry in a minute.");
      node.port.onmessage = (e: MessageEvent<Float32Array>) => {
        const frame = e.data;
        if (barge.current.feed(rms(frame), speakingRef.current)) {
          stopPlayback(); // stop instantly on the client; the server is told too
          sock.readyState === WebSocket.OPEN && sock.send(JSON.stringify({ type: "interrupt" }));
        }
        if (sock.readyState === WebSocket.OPEN) sock.send(downsampleToPcm16(frame, mc.sampleRate).buffer);
      };
      setOn(true);
    } catch (err) {
      setError(err instanceof DOMException && err.name === "NotAllowedError" ? "Microphone permission denied." : "Could not start voice.");
      stop(false);
    }
  }

  function stop(sendStop = true) {
    if (sendStop && ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify({ type: "stop" }));
    ws.current?.close(1000);
    ws.current = null;
    stopPlayback();
    stream.current?.getTracks().forEach((t) => t.stop());
    void micCtx.current?.close(); void outCtx.current?.close();
    micCtx.current = outCtx.current = null;
    setMicAn(null); setOutAn(null); setOn(false); setUserTalking(false);
  }

  useEffect(() => () => stop(false), []); // eslint-disable-line react-hooks/exhaustive-deps

  const send = (type: "text" | "utterance", text: string) =>
    ws.current?.readyState === WebSocket.OPEN && ws.current.send(JSON.stringify({ type, text }));

  return (
    <section className="panel voice" aria-label="Voice">
      <div className="voice-head">
        <button type="button" onClick={() => (on ? stop() : void start())} disabled={!sessionId} aria-pressed={on}>
          {on ? "Stop voice" : "Start voice"}
        </button>
        <span className="small muted">{on ? `mode: ${mode}` : "Uses your microphone. Same session as chat."}</span>
        {speaking && <span className="pill up">agent speaking — talk to interrupt</span>}
        {userTalking && <span className="pill waking">you're talking</span>}
      </div>
      <div className="waves">
        <Waveform analyser={micAn} color="#c9a227" label="Your microphone level" />
        <Waveform analyser={outAn} color="#f2f2f2" label="Agent audio level" />
      </div>
      {mode === "mock" && (
        <div className="mock">
          <p className="small muted">{note}</p>
          <p className="small">Pick a phrase, then say anything: your audio ends the turn and the phrase stands in for speech-to-text. Or send it directly.</p>
          <div className="examples">
            {PHRASES.map((p) => (
              <span key={p} className="phrase">
                <button type="button" className="ghost" onClick={() => send("utterance", p)} title="Use as the transcript of your next spoken utterance">🎙 {p}</button>
                <button type="button" className="ghost" onClick={() => send("text", p)} title="Send now as a voice turn">send</button>
              </span>
            ))}
          </div>
        </div>
      )}
      <div className="transcript" aria-live="polite">
        {lines.map((l, i) => (
          <p key={i} className={`line ${l.role} ${l.final ? "" : "partial"}`}><b>{l.role === "user" ? "You" : "Agent"}:</b> {l.text}</p>
        ))}
      </div>
      {current && <StatusTimeline steps={current.steps} live={!current.done} />}
      {error && <p className="banner error" role="alert">{error}</p>}
    </section>
  );
}
