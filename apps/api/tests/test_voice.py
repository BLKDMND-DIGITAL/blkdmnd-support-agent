from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import main
from app.voice.audio import IN_RATE, EnergyVAD, float_to_pcm16, stub_tts


@pytest.fixture(autouse=True)
def fast_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main.settings, "voice_realtime", False)


def _tone(seconds: float, amp: float) -> bytes:
    t = np.arange(int(IN_RATE * seconds)) / IN_RATE
    return float_to_pcm16(amp * np.sin(2 * np.pi * 220 * t))


def test_vad_detects_speech_start_and_end() -> None:
    vad = EnergyVAD()
    evs = vad.feed(_tone(0.2, 0.0) + _tone(0.8, 0.3) + _tone(0.8, 0.0))
    assert [e.kind for e in evs] == ["speech_start", "speech_end"]
    assert 0.6 < evs[1].duration_s < 1.0


def test_stub_tts_streams_chunks() -> None:
    chunks = list(stub_tts("hello there, this is a test"))
    assert len(chunks) > 1 and all(len(c) % 2 == 0 for c in chunks)


def _collect(ws: Any, until: str) -> tuple[list[dict[str, Any]], int]:
    msgs, audio = [], 0
    while True:
        m = ws.receive()
        if m.get("bytes") is not None:
            audio += len(m["bytes"])
            continue
        import json

        d = json.loads(m["text"])
        msgs.append(d)
        if d["type"] == until:
            return msgs, audio


def test_voice_turn_runs_shared_agent_and_streams_audio() -> None:
    c = TestClient(main.app)
    with c.websocket_connect("/ws/voice?session_id=v-1") as ws:
        _collect(ws, "ready")
        ws.send_json({"type": "text", "text": "C-1001 pin 4321 refund $15 for my last charge"})
        msgs, audio = _collect(ws, "turn_complete")
    tools = [m["event"]["data"]["name"] for m in msgs if m["type"] == "agent_event"
             and m["event"]["type"] == "tool" and m["event"]["data"]["phase"] == "complete"]
    assert tools[:3] == ["verify_identity", "get_policy_by_tier", "issue_refund"]
    assert any(m["type"] == "transcript" and m["role"] == "assistant" and "Refund" in m["text"] for m in msgs)
    assert audio > 0


def test_text_then_voice_share_memory() -> None:
    c = TestClient(main.app)
    r = c.post("/api/chat", json={"message": "C-1001 pin 4321 what does pro include", "session_id": "x-mem"})
    assert r.status_code == 200
    with c.websocket_connect("/ws/voice?session_id=x-mem") as ws:
        _collect(ws, "ready")
        ws.send_json({"type": "text", "text": "refund $10 for my last charge"})
        msgs, _ = _collect(ws, "turn_complete")
    assert any(m["type"] == "agent_event" and m["event"]["type"] == "tool"
               and m["event"]["data"]["name"] == "issue_refund" for m in msgs)
    channels = [t["channel"] for t in c.get("/api/session/x-mem").json()["turns"]]
    assert "text" in channels and "voice" in channels


def test_barge_in_with_mic_audio_interrupts_playback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main.settings, "voice_realtime", True)  # keep it speaking long enough
    c = TestClient(main.app)
    with c.websocket_connect("/ws/voice?session_id=v-barge") as ws:
        _collect(ws, "ready")
        ws.send_json({"type": "text", "text": "what does the enterprise tier include"})
        _collect(ws, "speaking")
        ws.send_bytes(_tone(0.3, 0.3))  # customer starts talking over the agent
        msgs, _ = _collect(ws, "interrupted")
    assert msgs[-1]["source"] == "server_vad"


def test_scripted_utterance_is_used_when_vad_ends() -> None:
    c = TestClient(main.app)
    with c.websocket_connect("/ws/voice?session_id=v-utt") as ws:
        _collect(ws, "ready")
        ws.send_json({"type": "utterance", "text": "my sync is stuck"})
        ws.send_bytes(_tone(0.6, 0.3) + _tone(0.8, 0.0))
        msgs, _ = _collect(ws, "turn_complete")
    assert any(m["type"] == "transcript" and m["role"] == "user" and m["text"] == "my sync is stuck" for m in msgs)


def test_rejects_foreign_origin() -> None:
    c = TestClient(main.app)
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as e, \
            c.websocket_connect("/ws/voice", headers={"origin": "https://evil.example"}) as ws:
        ws.receive_json()
    assert e.value.code == 1008


def test_gemini_live_config_builds_offline() -> None:
    """No network: only checks that the Live config is valid for the installed google-genai SDK."""
    from app.config import Settings
    from app.voice.session import GeminiLiveSession, make_voice_session

    async def noop(*_: Any) -> None: ...

    s = Settings(gemini_api_key="placeholder-not-a-real-key")
    vs = make_voice_session(s, "g-1", llm=main.llm, store=main.vector_store, memory=main.memory,
                            send_json=noop, send_bytes=noop)
    assert isinstance(vs, GeminiLiveSession)
    cfg = vs._config()
    assert cfg.tools and cfg.tools[0].function_declarations[0].name == "ask_support_agent"  # type: ignore[index]
    assert cfg.input_audio_transcription is not None and cfg.session_resumption is not None
