"""Keyword (BM25) search over the policy pages, one chunk per '##' section.

Small corpus (~25 sections), so BM25 is enough and keeps the agent free of a
vector-store dependency. Swap in a Bedrock Knowledge Base if the corpus grows.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

POLICY_DIR = Path(__file__).with_name("policies")
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "is", "are", "to", "of", "and", "or", "in", "on", "for", "my", "i", "can",
         "do", "does", "what", "how", "it", "be", "with", "if", "you", "your", "we", "me"}


def _tok(text: str) -> list[str]:
    return [t.rstrip("s") for t in _TOKEN.findall(text.lower()) if t not in _STOP]


@lru_cache(maxsize=1)
def _index():
    sections = []
    for path in sorted(POLICY_DIR.glob("*.md")):
        page = path.stem
        for block in re.split(r"\n(?=## )", path.read_text()):
            lines = block.strip().splitlines()
            if not lines or lines[0].startswith("# "):
                lines = lines[1:]
            if not lines:
                continue
            title = lines[0].lstrip("# ").strip()
            body = " ".join(l.strip() for l in lines[1:] if l.strip())
            sections.append({"id": f"{page}#{title.lower().replace(' ', '-')}", "title": title, "text": body})
    bm25 = BM25Okapi([_tok(s["title"] + " " + s["text"]) for s in sections])
    return sections, bm25


def search(query: str, k: int = 3) -> list[dict]:
    sections, bm25 = _index()
    scores = bm25.get_scores(_tok(query))
    ranked = sorted(range(len(sections)), key=lambda i: -scores[i])[:k]
    return [{**sections[i], "score": round(float(scores[i]), 3)} for i in ranked if scores[i] > 0]
