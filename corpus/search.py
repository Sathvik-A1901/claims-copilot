"""Edition-aware clause retrieval (BM25 over clause title + text).

Dense retrieval (pgvector) is added on top later; BM25 alone gives a deterministic
baseline for recall@5 with no model or database in the loop.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from corpus.editions import Edition, edition_on
from corpus.parse import Clause
from ingest.derive import PolicyForm

TOKEN = re.compile(r"[a-z0-9]+")
STOP = frozenset(
    [
        "the",
        "a",
        "an",
        "of",
        "to",
        "and",
        "or",
        "in",
        "on",
        "for",
        "by",
        "is",
        "are",
        "be",
        "this",
        "that",
        "with",
        "as",
        "at",
        "any",
        "we",
        "you",
    ]
)


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


@dataclass(frozen=True)
class Hit:
    clause: Clause
    score: float
    edition_id: str


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.docs, self.k1, self.b = docs, k1, b
        self.avgdl = sum(map(len, docs)) / max(len(docs), 1)
        df: Counter[str] = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in docs]

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for d, tf in zip(self.docs, self.tf, strict=True):
            s = 0.0
            for q in query:
                if q in tf:
                    f = tf[q]
                    s += (
                        self.idf[q]
                        * f
                        * (self.k1 + 1)
                        / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avgdl))
                    )
            out.append(s)
        return out


class ClauseSearch:
    def __init__(self, editions: list[Edition]) -> None:
        self.editions = editions
        self._index: dict[tuple[str, PolicyForm], tuple[list[Clause], BM25]] = {}

    def _bm25(self, edition: Edition, form: PolicyForm) -> tuple[list[Clause], BM25]:
        key = (edition.edition_id, form)
        if key not in self._index:
            cl = edition.for_form(form)
            self._index[key] = (cl, BM25([tokens(f"{c.title} {c.text}") for c in cl]))
        return self._index[key]

    def search(self, query: str, form: PolicyForm, loss_date: date, k: int = 5) -> list[Hit]:
        edition = edition_on(self.editions, loss_date)
        if edition is None:
            return []
        clauses, bm = self._bm25(edition, form)
        ranked = sorted(zip(clauses, bm.scores(tokens(query)), strict=True), key=lambda p: -p[1])
        return [Hit(c, s, edition.edition_id) for c, s in ranked[:k] if s > 0]
