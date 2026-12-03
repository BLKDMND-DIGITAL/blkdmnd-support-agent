"""Voice sessions behind one interface, driven by the /ws/voice WebSocket.

Design: voice and chat share ONE brain. Every spoken customer turn is answered by the same
LangGraph agent (tools, RAG, guardrails, escalation) and written to the same session memory, so a
customer can start in text and continue by voice. Agent events (status/tool/guardrail/trace) are
forwarded to the UI over the socket exactly as in chat.

- MockVoiceSession (no key): real mic streaming + server VAD + barge-in + streamed audio out, with
  STUBBED speech recognition (scripted/typed utterances, clearly labelled) and a stub tone TTS.
- GeminiLiveSession (GEMINI_API_KEY set): Gemini Live native-audio model does speech in/out, live
  transcripts and server-side interruption; it is given ONE tool, `ask_support_agent`, which runs
  our agent so answers stay grounded and policy-checked.
"""
import asyncio
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from ..agent.orchestrator import run_agent
from ..config import Settings
from ..events import AgentEvent
from ..llm.base import ResilientLLM
from ..memory import SessionStore, Turn
from ..rag.store import VectorStore
from .audio import EnergyVAD, stub_tts

log = logging.getLogger(__name__)
SendJSON = Callable[[dict[str, Any]], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]


class VoiceBase:
    def __init__(self, session_id: str, settings: Settings, llm: ResilientLLM, store: VectorStore,
                 memory: SessionStore, send_json: SendJSON, send_bytes: SendBytes) -> None:
        self.sid, self.settings, self.llm, self.store, self.memory = (
            session_id, settings, llm, store, memory)
        self.send_json, self.send_bytes = send_json, send_bytes

    async def ask_agent(self, text: str) -> str:
        """Run the shared agent for a voice turn; forward its events; return the final text."""
        final = ""
        async for ev in run_agent(text, self.sid, settings=self.settings, llm=self.llm,
                                  store=self.store, memory=self.memory, channel="voice"):
            if ev.type == "token":
                continue  # voice gets the full answer as an assistant transcript instead
            await self.send_json({"type": "agent_event", "event": json.loads(ev.model_dump_json())})
            if ev.type == "done":
                final = str(ev.data.get("text", ""))
        return final

    async def start(self) -> None: ...
    async def audio_in(self, pcm: bytes) -> None: ...
    async def text_in(self, text: str) -> None: ...
    async def interrupt(self, source: str) -> None: ...
    async def close(self) -> None: ...


class MockVoiceSession(VoiceBase):
    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.vad = EnergyVAD()
        self.speaking_task: asyncio.Task[None] | None = None
        self.turn_task: asyncio.Task[None] | None = None
        self.next_utterance: str | None = None
        self.realtime = self.settings.voice_realtime

    @property
    def assistant_speaking(self) -> bool:
        return self.speaking_task is not None and not self.speaking_task.done()

    async def start(self) -> None:
        await self.send_json({"type": "ready", "mode": "mock",
                              "note": "Mock voice: real audio streaming, VAD and barge-in; speech "
                                      "recognition is stubbed and TTS is a tone. Set GEMINI_API_KEY "
                                      "for Gemini Live."})

    async def audio_in(self, pcm: bytes) -> None:
        for ev in self.vad.feed(pcm):
            if ev.kind == "speech_start":
                await self.send_json({"type": "vad", "state": "speech"})
                if self.assistant_speaking:
                    await self.interrupt("server_vad")
            elif ev.kind == "speech_end":
                await self.send_json({"type": "vad", "state": "silence", "duration_s": round(ev.duration_s, 2)})
                text = self.next_utterance
                self.next_utterance = None
                if text:
                    await self.text_in(text)
                else:
                    await self.send_json({"type": "transcript", "role": "user", "final": True,
                                          "text": f"[mock STT: heard {ev.duration_s:.1f}s of audio; "
                                                  "pick a demo phrase or type it]"})

    def queue_utterance(self, text: str) -> None:
        self.next_utterance = text

    async def text_in(self, text: str) -> None:
        if self.assistant_speaking:
            await self.interrupt("new_utterance")
        await self.send_json({"type": "transcript", "role": "user", "text": text, "final": True})
        self.turn_task = asyncio.create_task(self._turn(text))

    async def _turn(self, text: str) -> None:
        try:
            answer = await self.ask_agent(text)
            await self.send_json({"type": "transcript", "role": "assistant", "text": answer,
                                  "final": True})
            self.speaking_task = asyncio.create_task(self._speak(answer))
            await self.speaking_task
        except asyncio.CancelledError:
            pass

    async def _speak(self, text: str) -> None:
        await self.send_json({"type": "speaking", "state": "start"})
        for chunk in stub_tts(text):
            await self.send_bytes(chunk)
            await asyncio.sleep(0.1 if self.realtime else 0)
        await self.send_json({"type": "speaking", "state": "end"})
        await self.send_json({"type": "turn_complete"})

    async def interrupt(self, source: str) -> None:
        if self.speaking_task and not self.speaking_task.done():
            self.speaking_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.speaking_task
            self.memory.append(self.sid, Turn("assistant", "[interrupted by customer]", "voice"))
            await self.send_json({"type": "interrupted", "source": source})

    async def close(self) -> None:
        for t in (self.speaking_task, self.turn_task):
            if t and not t.done():
                t.cancel()


LIVE_SYSTEM = (
    "You are the voice of the Halo Storage support agent (a fictional demo company). For ANY "
    "customer request, call the ask_support_agent tool with the customer's words (keep IDs and "
    "PINs exactly as spoken) and then speak its answer naturally and briefly. Never answer "
    "support questions from your own knowledge. If interrupted, stop and listen.")

ASK_DECL = {
    "name": "ask_support_agent",
    "description": "Answer a customer support request using the grounded support agent (identity "
                   "checks, policy retrieval, refunds, escalation).",
    "parameters": {"type": "object", "properties": {"request": {"type": "string"}},
                   "required": ["request"]},
}


class GeminiLiveSession(VoiceBase):
    """Bridges browser audio <-> Gemini Live. Only used when GEMINI_API_KEY is set (untested
    without a key in this repo's CI; see README)."""

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self._cm: Any = None
        self.session: Any = None
        self.recv_task: asyncio.Task[None] | None = None
        self.resume_handle: str | None = None

    def _config(self) -> Any:
        from google.genai import types

        return types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=LIVE_SYSTEM,
            tools=[types.Tool(function_declarations=[ASK_DECL])],  # type: ignore[list-item]
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            session_resumption=types.SessionResumptionConfig(handle=self.resume_handle),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()),
        )

    async def start(self) -> None:
        from google import genai
        from google.genai import types

        # Live websockets are served on v1alpha/v1beta only; a default v1 client 404s.
        client = genai.Client(
            api_key=self.settings.gemini_api_key,
            http_options=types.HttpOptions(api_version="v1alpha"),
        )
        self._cm = client.aio.live.connect(model=self.settings.gemini_live_model, config=self._config())
        self.session = await self._cm.__aenter__()
        self.recv_task = asyncio.create_task(self._receive())
        await self.send_json({"type": "ready", "mode": "gemini-live",
                              "model": self.settings.gemini_live_model})

    async def audio_in(self, pcm: bytes) -> None:
        from google.genai import types

        await self.session.send_realtime_input(
            audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))

    async def text_in(self, text: str) -> None:
        await self.send_json({"type": "transcript", "role": "user", "text": text, "final": True})
        await self.session.send_realtime_input(text=text)

    async def interrupt(self, source: str) -> None:
        # Gemini Live detects barge-in server-side from the audio stream; the client also stops
        # playback immediately. Nothing to cancel here beyond notifying the UI.
        await self.send_json({"type": "interrupted", "source": source})

    async def _receive(self) -> None:
        from google.genai import types

        user_buf, bot_buf = "", ""
        try:
            async for msg in self.session.receive():
                if msg.session_resumption_update and msg.session_resumption_update.new_handle:
                    self.resume_handle = msg.session_resumption_update.new_handle
                if msg.go_away:
                    await self.send_json({"type": "status", "label": "Voice session renewing..."})
                sc = msg.server_content
                if sc:
                    if sc.interrupted:
                        await self.send_json({"type": "interrupted", "source": "gemini"})
                        self.memory.append(self.sid, Turn("assistant", "[interrupted by customer]", "voice"))
                    if sc.input_transcription and sc.input_transcription.text:
                        user_buf += sc.input_transcription.text
                        await self.send_json({"type": "transcript", "role": "user", "text": user_buf, "final": False})
                    if sc.output_transcription and sc.output_transcription.text:
                        bot_buf += sc.output_transcription.text
                        await self.send_json({"type": "transcript", "role": "assistant", "text": bot_buf, "final": False})
                    for part in (sc.model_turn.parts if sc.model_turn and sc.model_turn.parts else []):
                        if part.inline_data and part.inline_data.data:
                            await self.send_bytes(part.inline_data.data)
                    if sc.turn_complete:
                        await self.send_json({"type": "turn_complete"})
                        user_buf = bot_buf = ""
                if msg.tool_call:
                    responses = []
                    for fc in msg.tool_call.function_calls or []:
                        req = str((fc.args or {}).get("request", ""))
                        await self.send_json({"type": "transcript", "role": "user", "text": req, "final": True})
                        answer = await self.ask_agent(req) if fc.name == "ask_support_agent" else "Unknown tool."
                        responses.append(types.FunctionResponse(id=fc.id, name=fc.name,
                                                                response={"answer": answer}))
                    await self.session.send_tool_response(function_responses=responses)
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("gemini live receive loop failed")
            await self.send_json({"type": "error", "kind": "voice_upstream",
                                  "message": "Voice connection dropped. You can keep chatting by text."})

    async def close(self) -> None:
        if self.recv_task:
            self.recv_task.cancel()
        if self._cm:
            with contextlib.suppress(Exception):
                await self._cm.__aexit__(None, None, None)


def make_voice_session(settings: Settings, *a: Any, **kw: Any) -> VoiceBase:
    cls = MockVoiceSession if settings.mock_mode else GeminiLiveSession
    return cls(*a, settings=settings, **kw)


def ev_json(ev: AgentEvent) -> dict[str, Any]:
    return json.loads(ev.model_dump_json())  # type: ignore[no-any-return]
