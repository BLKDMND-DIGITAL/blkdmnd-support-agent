"""Deterministic mock LLM so the whole stack runs locally with no API key.

`fail_mode` lets the demo simulate upstream problems: "timeout" hangs, "rate_limit" raises 429.
"""
import asyncio
from typing import Any

from .base import LLMResult, RateLimited


def approx_tokens(s: str) -> int:
    return max(1, len(s) // 4)


class MockLLM:
    def __init__(self, name: str = "mock-llm", fail_mode: str | None = None) -> None:
        self.name, self.fail_mode = name, fail_mode

    async def generate(self, system: str, prompt: str,
                       tools: list[dict[str, Any]] | None = None) -> LLMResult:
        if self.fail_mode == "timeout":
            await asyncio.sleep(3600)
        if self.fail_mode == "rate_limit":
            raise RateLimited("429 RESOURCE_EXHAUSTED (simulated)")
        if "GROUNDING_JUDGE" in system:
            return LLMResult("SUPPORTED", approx_tokens(system + prompt), 1, self.name)
        marker = "CONTEXT:\n"
        ctx = prompt.split(marker, 1)[1].strip() if marker in prompt else ""
        first = ctx.split("\n\n", 1)[0] if ctx else ""
        body = first.split(": ", 1)[1] if ": " in first else first
        text = f"Per our policy: {body[:400]}" if body else "I don't have enough information."
        return LLMResult(text, approx_tokens(system + prompt), approx_tokens(text), self.name)
