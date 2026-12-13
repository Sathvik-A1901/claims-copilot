"""Citation check: a cited clause must exist in the policy form and edition that governed
the loss. Any citation that fails is counted by the hallucinated-citation metric.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from corpus.editions import Edition, edition_on
from ingest.derive import PolicyForm


@dataclass(frozen=True)
class CitationCheck:
    path: str
    valid: bool
    reason: str


def check(
    editions: list[Edition], form: PolicyForm, loss_date: date, paths: list[str]
) -> list[CitationCheck]:
    edition = edition_on(editions, loss_date)
    if edition is None:
        return [CitationCheck(p, False, "loss predates corpus") for p in paths]
    known = edition.paths(form)
    return [
        CitationCheck(
            p,
            p in known,
            "ok" if p in known else f"not in {form.value} edition {edition.edition_id}",
        )
        for p in paths
    ]


def hallucinated_rate(results: list[list[CitationCheck]]) -> float:
    flat = [c for r in results for c in r]
    return 0.0 if not flat else sum(not c.valid for c in flat) / len(flat)
