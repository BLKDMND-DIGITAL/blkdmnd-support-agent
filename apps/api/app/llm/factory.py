"""Build the LLM stack from settings: Gemini when a key is present, otherwise the mock."""
from ..config import Settings
from .base import LLMClient, ResilientLLM
from .mock import MockLLM


def make_llm(s: Settings, fault: str | None = None) -> ResilientLLM:
    primary: LLMClient
    fallback: LLMClient
    if s.mock_mode:
        primary = MockLLM("mock-primary", fail_mode=fault)
        fallback = MockLLM("mock-fallback")
    else:
        from .gemini import GeminiLLM

        primary = GeminiLLM(s.gemini_api_key or "", s.gemini_chat_model)
        fallback = GeminiLLM(s.gemini_api_key or "", s.gemini_fallback_model)
        if fault:  # demo: simulate the primary failing so the real fallback model takes over
            primary = MockLLM(f"{s.gemini_chat_model} (simulated {fault})", fail_mode=fault)
    timeout = 1.0 if fault == "timeout" else s.llm_timeout_s  # keep demo faults snappy
    return ResilientLLM(primary, fallback, timeout_s=timeout, retries=2 if fault else 3,
                        base_delay_s=0.2 if fault else 0.5)
