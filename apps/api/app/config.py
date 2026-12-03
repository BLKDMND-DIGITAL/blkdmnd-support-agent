"""Runtime settings. Values come from environment variables only (see .env.example)."""
import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    gemini_api_key: str | None = None
    gemini_chat_model: str = "gemini-3.6-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    gemini_live_model: str = "gemini-2.5-flash-native-audio-preview-12-2025"
    database_url: str | None = None
    vector_backend: str = "memory"
    session_backend: str = "memory"   # memory | postgres
    similarity_threshold: float = 0.55
    # Keyless hashing embedder has a different score scale; tuned on tests/test_rag.py fixtures.
    mock_similarity_threshold: float = 0.10
    allowed_origins: str = "http://localhost:3000"
    rate_limit_per_min: int = 20
    llm_timeout_s: float = 20.0
    tool_failure_rate: float = 0.0
    tool_latency_ms: int = 0          # simulated tool latency for demos (0 in tests)
    token_delay_ms: int = 0           # pacing of streamed words in mock mode
    demo_faults: bool = True          # allow X-Demo-Fault header (fake data only)
    voice_realtime: bool = True       # pace stub TTS in real time (False in tests)
    voice_max_sessions_per_ip: int = 2
    voice_max_session_s: int = 600
    max_agent_steps: int = 6
    turn_timeout_s: float = 60.0      # hard cap on one agent turn (chat or voice)
    trust_proxy: bool = False         # use X-Forwarded-For (set true behind Render/Vercel proxies)

    @property
    def mock_mode(self) -> bool:
        return not self.gemini_api_key



_PG_CONNECT_TIMEOUT_DEFAULT = 20
_PG_CONNECT_TIMEOUT_MIN = 1
_PG_CONNECT_TIMEOUT_MAX = 120


def pg_connect_timeout_s(raw: str | None = None) -> int:
    """Parse PG_CONNECT_TIMEOUT_S as a positive int (1-120, default 20).

    Raises ValueError on a blank or invalid value. The error names only this
    setting; it never includes a DSN or other secrets.
    """
    if raw is None:
        raw = os.environ.get("PG_CONNECT_TIMEOUT_S", str(_PG_CONNECT_TIMEOUT_DEFAULT))
    text = (raw or "").strip()
    try:
        n = int(text)
    except ValueError:
        # from None so a mistaken DSN in the env var cannot appear in the traceback cause.
        raise ValueError("PG_CONNECT_TIMEOUT_S must be an integer between 1 and 120") from None
    if n < _PG_CONNECT_TIMEOUT_MIN or n > _PG_CONNECT_TIMEOUT_MAX:
        raise ValueError("PG_CONNECT_TIMEOUT_S must be an integer between 1 and 120")
    return n


@lru_cache
def get_settings() -> Settings:
    return Settings()
