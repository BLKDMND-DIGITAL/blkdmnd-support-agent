import asyncio
from typing import Any

import pytest

from app.config import Settings
from app.llm.base import CircuitBreaker, LLMError, LLMResult, ResilientLLM
from app.llm.factory import make_llm
from app.llm.mock import MockLLM


class Flaky:
    name = "flaky"

    def __init__(self, fail_times: int) -> None:
        self.calls, self.fail_times = 0, fail_times

    async def generate(self, system: str, prompt: str,
                       tools: list[dict[str, Any]] | None = None) -> LLMResult:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise LLMError("429")
        return LLMResult("ok", 1, 1, self.name)


def test_retry_then_success_reports_attempts() -> None:
    llm = ResilientLLM(Flaky(2), retries=3, base_delay_s=0.001)
    res = asyncio.run(llm.generate("s", "p"))
    assert res.text == "ok" and res.attempts == 3


def test_timeout_falls_back_and_marks_degraded() -> None:
    llm = ResilientLLM(MockLLM(fail_mode="timeout"), fallback=MockLLM(), timeout_s=0.01,
                       retries=1, base_delay_s=0.001)
    assert asyncio.run(llm.generate("s", "p")).degraded is True


def test_rate_limit_falls_back() -> None:
    llm = make_llm(Settings(), fault="rate_limit")
    llm.base_delay_s = 0.001
    assert asyncio.run(llm.generate("s", "p")).degraded is True


def test_no_fallback_raises() -> None:
    llm = ResilientLLM(Flaky(5), retries=2, base_delay_s=0.001)
    with pytest.raises(LLMError):
        asyncio.run(llm.generate("s", "p"))


def test_circuit_breaker_opens_and_skips_primary() -> None:
    primary = Flaky(100)
    llm = ResilientLLM(primary, fallback=MockLLM(), retries=1, base_delay_s=0.001,
                       breaker=CircuitBreaker(threshold=2, cooldown_s=60))
    for _ in range(2):
        asyncio.run(llm.generate("s", "p"))
    calls_before = primary.calls
    assert llm.breaker.open
    assert asyncio.run(llm.generate("s", "p")).degraded is True
    assert primary.calls == calls_before  # primary not called while open


def test_factory_is_mock_without_key() -> None:
    assert make_llm(Settings(gemini_api_key=None)).primary.name == "mock-primary"
