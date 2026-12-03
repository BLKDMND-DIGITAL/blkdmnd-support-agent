"""LLM abstraction plus resilience wrapper.

ResilientLLM: per-attempt timeout -> retries with exponential backoff + jitter (429/5xx/timeouts)
-> circuit breaker -> fallback model. Results from the fallback are flagged `degraded=True` so the
UI can show a "degraded mode" banner instead of failing silently.
"""
import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass
class LLMResult:
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    degraded: bool = False
    tool_calls: list[ToolCall] = field(default_factory=list)
    attempts: int = 1


class LLMError(Exception):
    """Base error for upstream LLM failures."""


class RateLimited(LLMError):
    pass


class LLMClient(Protocol):
    name: str

    async def generate(self, system: str, prompt: str,
                       tools: list[dict[str, Any]] | None = None) -> LLMResult: ...


class CircuitBreaker:
    """Opens after `threshold` consecutive failures; half-opens after `cooldown_s`."""

    def __init__(self, threshold: int = 3, cooldown_s: float = 30.0) -> None:
        self.threshold, self.cooldown_s = threshold, cooldown_s
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.cooldown_s:
            self.opened_at = None  # half-open: allow one trial call
            self.failures = self.threshold - 1
            return False
        return True

    def record(self, ok: bool) -> None:
        if ok:
            self.failures, self.opened_at = 0, None
        else:
            self.failures += 1
            if self.failures >= self.threshold:
                self.opened_at = time.monotonic()


class ResilientLLM:
    def __init__(self, primary: LLMClient, fallback: LLMClient | None = None,
                 timeout_s: float = 20.0, retries: int = 3, base_delay_s: float = 0.5,
                 breaker: CircuitBreaker | None = None) -> None:
        self.primary, self.fallback = primary, fallback
        self.timeout_s, self.retries, self.base_delay_s = timeout_s, retries, base_delay_s
        self.breaker = breaker or CircuitBreaker()

    async def _try(self, client: LLMClient, system: str, prompt: str,
                   tools: list[dict[str, Any]] | None) -> LLMResult:
        last: Exception | None = None
        for attempt in range(1, self.retries + 1):
            try:
                res = await asyncio.wait_for(client.generate(system, prompt, tools), self.timeout_s)
                res.attempts = attempt
                return res
            except (TimeoutError, LLMError) as e:
                last = e
                if attempt < self.retries:
                    delay = self.base_delay_s * (2 ** (attempt - 1))
                    await asyncio.sleep(delay + random.uniform(0, self.base_delay_s))
        kind = "timeout" if isinstance(last, TimeoutError) else type(last).__name__
        raise LLMError(f"{client.name} failed after {self.retries} attempts ({kind})")

    async def generate(self, system: str, prompt: str,
                       tools: list[dict[str, Any]] | None = None) -> LLMResult:
        if not self.breaker.open:
            try:
                res = await self._try(self.primary, system, prompt, tools)
                self.breaker.record(True)
                return res
            except LLMError:
                self.breaker.record(False)
                if self.fallback is None:
                    raise
        elif self.fallback is None:
            raise LLMError("circuit open and no fallback configured")
        assert self.fallback is not None
        res = await self._try(self.fallback, system, prompt, tools)
        res.degraded = True
        return res
