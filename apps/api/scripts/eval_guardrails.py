"""Sweep the retrieval threshold over the labeled eval set and print precision/recall.

Run in mock mode (hashing embedder) or, once GEMINI_API_KEY is set, with real Gemini embeddings
to pick SIMILARITY_THRESHOLD from data instead of guessing:
    python -m scripts.eval_guardrails
"""
import json
from pathlib import Path

from app.config import get_settings
from app.rag.factory import make_store

CASES = json.loads((Path(__file__).resolve().parent.parent / "tests" / "fixtures" /
                    "guardrail_eval.json").read_text())["cases"]


def sweep() -> list[dict[str, float]]:
    store, _ = make_store(get_settings())
    scored = [(store.search(c["q"], k=1)[0].score, c["in_scope"]) for c in CASES]
    rows = []
    for t in [x / 100 for x in range(5, 96, 1)]:
        tp = sum(s >= t and y for s, y in scored)
        fp = sum(s >= t and not y for s, y in scored)
        fn = sum(s < t and y for s, y in scored)
        tn = sum(s < t and not y for s, y in scored)
        rows.append({"threshold": t, "answered_in_scope": tp / max(1, tp + fn),
                     "escalated_out_of_scope": tn / max(1, tn + fp), "accuracy": (tp + tn) / len(scored)})
    return rows


if __name__ == "__main__":
    best = max(sweep(), key=lambda r: (r["accuracy"], r["escalated_out_of_scope"]))
    for r in sweep():
        if abs(r["threshold"] * 100 % 5) < 1e-6:
            print(f"t={r['threshold']:.2f}  in-scope answered={r['answered_in_scope']:.0%}  "
                  f"out-of-scope escalated={r['escalated_out_of_scope']:.0%}  acc={r['accuracy']:.0%}")
    print("best:", best)
