"""Confidence guardrails (two layers, both must pass or the case goes to a human):

1. Retrieval gate: top cosine similarity of the retrieved policy chunks must clear a threshold.
2. Grounding check on the drafted answer:
   a. lexical support: share of the answer's content words found in the retrieved chunks or tool outcomes
   b. LLM judge (real Gemini mode only): "is every claim supported by CONTEXT?" -> SUPPORTED/UNSUPPORTED
   In mock mode the judge is skipped and reported as such (no fake verdicts).

A combined `confidence` (retrieval score x support ratio, 0..1) is reported to the UI for transparency.
"""
import re
from dataclasses import dataclass

from .obs import Trace
from .rag.store import Hit

_W = re.compile(r"[a-z0-9]+")
JUDGE_SYSTEM = ("GROUNDING_JUDGE. You verify a support answer against CONTEXT. Reply with exactly "
                "one word: SUPPORTED if every factual claim in ANSWER is stated in CONTEXT or TOOL "
                "OUTCOMES, otherwise UNSUPPORTED.")


@dataclass
class Verdict:
    ok: bool
    score: float
    reason: str


def retrieval_gate(hits: list[Hit], threshold: float) -> Verdict:
    top = hits[0].score if hits else 0.0
    if top < threshold:
        return Verdict(False, round(top, 3), f"top similarity {top:.3f} below threshold {threshold}")
    return Verdict(True, round(top, 3), "retrieval confident")


def lexical_support(answer: str, hits: list[Hit], min_support: float = 0.6,
                    tool_outcomes: str = "") -> Verdict:
    ctx = set(_W.findall(" ".join(h.chunk.text for h in hits).lower()))
    if tool_outcomes.strip():
        ctx.update(_W.findall(tool_outcomes.lower()))
    words = [w for w in _W.findall(answer.lower()) if len(w) > 3]
    if not words:
        return Verdict(False, 0.0, "empty answer")
    support = sum(w in ctx for w in words) / len(words)
    ok = support >= min_support
    source = "policy text and tool outcomes" if tool_outcomes.strip() else "policy text"
    return Verdict(ok, round(support, 3),
                   f"answer supported by {source}" if ok else f"answer not supported by {source}")


async def grounding_check(answer: str, hits: list[Hit], llm: object | None = None,
                          trace: Trace | None = None, use_judge: bool = False,
                          min_support: float = 0.6, tool_outcomes: str = "") -> Verdict:
    lex = lexical_support(answer, hits, min_support, tool_outcomes=tool_outcomes)
    if not lex.ok or not use_judge or llm is None:
        suffix = "" if use_judge else " (LLM judge skipped in mock mode)"
        return Verdict(lex.ok, lex.score, lex.reason + (suffix if lex.ok else ""))
    from .llm.base import LLMError, LLMResult

    span = trace.span("grounding_judge", "llm") if trace else None
    context = "\n\n".join(h.chunk.text for h in hits)
    outcomes = tool_outcomes.strip() or "none"
    try:
        res: LLMResult = await llm.generate(  # type: ignore[attr-defined]
            JUDGE_SYSTEM,
            f"ANSWER:\n{answer}\n\nTOOL OUTCOMES:\n{outcomes}\n\nCONTEXT:\n{context}",
        )
    except LLMError:
        if span:
            span.finish(error="judge unavailable")
        return Verdict(False, lex.score, "grounding judge unavailable; escalating to be safe")
    if trace:
        trace.add_tokens(res.input_tokens, res.output_tokens)
    verdict = res.text.strip().upper().startswith("SUPPORTED")
    if span:
        span.finish(verdict=res.text.strip()[:20])
    return Verdict(verdict, lex.score,
                   "LLM judge: supported" if verdict else "LLM judge: answer not supported")


def confidence(retrieval: float, support: float) -> float:
    return round(max(0.0, min(1.0, retrieval)) * max(0.0, min(1.0, support)), 3)
