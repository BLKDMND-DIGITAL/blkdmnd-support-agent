"""Policy-aware chunking: split Markdown by H2 sections, then window long sections with overlap.

Why: support policies are written as titled sections; keeping a section whole preserves the
rule + its conditions together, which matters for grounding refunds and tier limits.
"""
import re
from dataclasses import dataclass, field

TIERS = ("basic", "pro", "enterprise")


@dataclass
class Chunk:
    id: str
    doc: str
    section: str
    text: str
    tiers: list[str] = field(default_factory=list)


def _words(s: str) -> list[str]:
    return s.split()


def chunk_markdown(doc: str, md: str, max_words: int = 260, overlap: int = 40) -> list[Chunk]:
    title = ""
    sections: list[tuple[str, str]] = []
    current: str = "intro"
    buf: list[str] = []
    for line in md.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            if buf:
                sections.append((current, "\n".join(buf).strip()))
            current, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if buf:
        sections.append((current, "\n".join(buf).strip()))

    chunks: list[Chunk] = []
    for sec, body in sections:
        if not body:
            continue
        words = _words(body)
        step = max(1, max_words - overlap)
        for i, start in enumerate(range(0, max(1, len(words)), step)):
            piece = " ".join(words[start : start + max_words])
            text = f"{title} / {sec}: {piece}"
            lower = text.lower()
            tiers = [t for t in TIERS if re.search(rf"\b{t}\b", lower)] or list(TIERS)
            chunks.append(Chunk(id=f"{doc}#{sec.lower().replace(' ', '-')}-{i}", doc=doc,
                                section=sec, text=text, tiers=tiers))
            if start + max_words >= len(words):
                break
    return chunks
