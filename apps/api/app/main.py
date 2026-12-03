"""FastAPI entrypoint: health, KB inspector, agent graph, session transcript, chat (SSE), voice (WebSocket)."""
import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator

from fastapi import FastAPI, Header, Path, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .agent.orchestrator import run_agent
from .config import get_settings
from .events import AgentEvent
from .llm.factory import make_llm
from .memory import make_memory
from .rag.factory import make_store
from .ratelimit import RateLimiter, client_key
from .voice.session import MockVoiceSession, make_voice_session

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("api")
app = FastAPI(title="BLKDMND Support Agent API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.allowed_origins.split(",")],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
    expose_headers=["X-Session-Id", "Retry-After"],
)

vector_store, N_CHUNKS = make_store(settings)
memory = make_memory(settings.session_backend, settings.database_url)
llm = make_llm(settings)  # Gemini when GEMINI_API_KEY is set, otherwise keyless mock
FAULTS = {"tool_failure", "llm_timeout", "llm_rate_limit"}
limiter = RateLimiter(settings.rate_limit_per_min)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")


@app.get("/health")
def health(deep: bool = False) -> dict[str, object]:
    """Liveness. `?deep=1` also touches the vector store (keeps a free Supabase project active)."""
    if deep:
        try:
            vector_store.search("health check", 1, None)
        except Exception:
            log.exception("deep health check failed")
            return {"ok": False, "vector_store": "error"}
    return {
        "ok": True,
        "version": app.version,
        "mode": "mock" if settings.mock_mode else "gemini",
        "mock_mode": settings.mock_mode,
        "chunks": N_CHUNKS,
    }


@app.get("/api/kb")
def kb() -> dict[str, object]:
    """Knowledge-base inspector: every chunk with its section and tier tags (used in the demo)."""
    chunks = getattr(vector_store, "chunks", [])
    return {"backend": settings.vector_backend, "count": N_CHUNKS,
            "chunks": [{"id": c.id, "doc": c.doc, "section": c.section, "tiers": c.tiers,
                        "words": len(c.text.split())} for c in chunks]}


@app.get("/api/graph")
def graph() -> dict[str, str]:
    """Mermaid diagram of the LangGraph agent (rendered in the observability drawer / README)."""
    from .agent.graph import GRAPH

    return {"mermaid": GRAPH.get_graph().draw_mermaid()}


@app.get("/api/session/{session_id}")
def session(session_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")) -> dict[str, object]:
    """Redacted transcript for a session (text and voice turns interleaved)."""
    ctx = memory.context(session_id)
    return {"session_id": session_id, "verified_customer": ctx.get("customer_id"),
            "turns": [{"role": t.role, "channel": t.channel, "content": t.content, "ts": t.ts}
                      for t in memory.history(session_id)]}


@app.post("/api/chat", response_model=None)
async def chat(req: ChatRequest, request: Request,
               x_demo_fault: str | None = Header(default=None)) -> StreamingResponse | JSONResponse:
    key = client_key(request.client.host if request.client else None,
                     request.headers.get("x-forwarded-for"), settings.trust_proxy)
    ok, retry = limiter.allow(key)
    if not ok:
        return JSONResponse({"error": "rate_limited", "retry_after_s": retry}, status_code=429,
                            headers={"Retry-After": str(int(retry) + 1)})
    sid = req.session_id or uuid.uuid4().hex
    fault = x_demo_fault if settings.demo_faults and x_demo_fault in FAULTS else None
    turn_llm = make_llm(settings, fault=fault.removeprefix("llm_")) if fault and \
        fault.startswith("llm_") else llm

    async def stream() -> AsyncIterator[str]:
        yield AgentEvent(type="session", data={"session_id": sid}).sse()
        async for ev in run_agent(req.message, sid, settings=settings, llm=turn_llm,
                                  store=vector_store, memory=memory,
                                  tool_failure_rate=1.0 if fault == "tool_failure" else None):
            yield ev.sse()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                                      "X-Session-Id": sid})


voice_sessions: Counter[str] = Counter()


@app.websocket("/ws/voice")
async def voice(ws: WebSocket) -> None:
    """Bi-directional voice: binary PCM16 frames both ways + JSON control/transcript messages."""
    origin = ws.headers.get("origin")
    allowed = [o.strip() for o in settings.allowed_origins.split(",")]
    if origin and origin not in allowed:
        await ws.close(code=1008)
        return
    ip = client_key(ws.client.host if ws.client else None, ws.headers.get("x-forwarded-for"),
                    settings.trust_proxy)
    if voice_sessions[ip] >= settings.voice_max_sessions_per_ip:
        await ws.accept()
        await ws.send_json({"type": "error", "kind": "rate_limited",
                            "message": "Too many open voice sessions. Close one and retry."})
        await ws.close(code=1013)
        return
    sid = ws.query_params.get("session_id") or uuid.uuid4().hex
    if not sid.replace("-", "").replace("_", "").isalnum() or len(sid) > 64:
        await ws.close(code=1008)
        return
    await ws.accept()
    voice_sessions[ip] += 1
    lock = asyncio.Lock()

    async def send_json(m: dict[str, object]) -> None:
        async with lock:
            await ws.send_json(m)

    async def send_bytes(b: bytes) -> None:
        async with lock:
            await ws.send_bytes(b)

    vs = make_voice_session(settings, sid, llm=llm, store=vector_store, memory=memory,
                            send_json=send_json, send_bytes=send_bytes)
    started = time.monotonic()
    try:
        await send_json({"type": "session", "session_id": sid})
        await vs.start()
        while True:
            if time.monotonic() - started > settings.voice_max_session_s:
                await send_json({"type": "error", "kind": "session_limit",
                                 "message": "Voice session time limit reached. Reconnect to continue."})
                break
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                await vs.audio_in(msg["bytes"])
                continue
            data = json.loads(msg.get("text") or "{}")
            kind = data.get("type")
            if kind in ("text", "utterance"):
                ok, retry = limiter.allow(ip)
                if not ok:
                    await send_json({"type": "error", "kind": "rate_limited",
                                     "message": f"Slow down - try again in {retry:.0f}s."})
                    continue
                text = str(data.get("text", ""))[:2000]
                if kind == "utterance" and isinstance(vs, MockVoiceSession):
                    vs.queue_utterance(text)  # spoken next; used when STT is stubbed
                elif text:
                    await vs.text_in(text)
            elif kind == "interrupt":
                await vs.interrupt("client_vad")
            elif kind == "stop":
                break
    except WebSocketDisconnect:
        pass
    finally:
        await vs.close()
        voice_sessions[ip] -= 1
        with contextlib.suppress(Exception):
            await ws.close()
