"""Lightweight tracing: spans with latency, tokens, and *estimated* cost."""
import time
from dataclasses import dataclass, field
from typing import Any

# Estimated USD per 1M tokens at Gemini paid-tier list price (gemini-3.6-flash text, from
# ai.google.dev/gemini-api/docs/pricing on 2026-11-27). The demo runs on the free tier, so this is
# an *estimate* of what the same traffic would cost on paid rates. Mock mode counts ~4 chars/token.
PRICE_PER_M = {"input": 0.75, "output": 3.75}


@dataclass
class Span:
    name: str
    kind: str
    start: float = field(default_factory=time.perf_counter)
    end: float | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    def finish(self, **attrs: Any) -> "Span":
        self.end = time.perf_counter()
        self.attrs.update(attrs)
        return self

    @property
    def ms(self) -> float:
        return round(((self.end or time.perf_counter()) - self.start) * 1000, 1)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "ms": self.ms, **self.attrs}


@dataclass
class Trace:
    spans: list[Span] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    t0: float = field(default_factory=time.perf_counter)

    def span(self, name: str, kind: str, **attrs: Any) -> Span:
        s = Span(name=name, kind=kind, attrs=dict(attrs))
        self.spans.append(s)
        return s

    def add_tokens(self, inp: int, out: int) -> None:
        self.input_tokens += inp
        self.output_tokens += out

    def summary(self) -> dict[str, Any]:
        cost = (self.input_tokens * PRICE_PER_M["input"] + self.output_tokens * PRICE_PER_M["output"]) / 1e6
        return {
            "e2e_ms": round((time.perf_counter() - self.t0) * 1000, 1),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "est_cost_usd": round(cost, 6),
            "cost_note": "estimate at paid-tier list price; demo runs on free tier",
            "spans": [s.to_dict() for s in self.spans],
        }
