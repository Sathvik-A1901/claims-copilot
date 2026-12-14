"""Citation check: a cited clause must exist in the policy form and edition that governed
the loss.

The parser indexes clauses down to lettered sections (e.g. VII.J). Models often cite a
numbered point inside one (VII.J.1) or a lettered point inside an unlettered article
(IV.A when the corpus holds IV as one clause). When that ancestor has no indexed
children, the citation is resolved to it and counted as valid, but reported separately as a
sub-point so the metric still shows how precise the model was. A citation with no
existing ancestor is hallucinated.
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
    resolved: str | None = None  # the clause the citation lands on, if valid

    @property
    def subpoint(self) -> bool:
        return self.valid and self.resolved != self.path


def normalise(path: str) -> str:
    return path.strip().strip(".").replace(" ", "")


def ancestor(path: str, known: set[str]) -> str | None:
    """The clause a dotted path lands on, or None.

    The path itself if known; otherwise its deepest known prefix, but only when that
    prefix is a leaf of the index. III.C is not resolved to III when III.A and III.B
    exist, since the corpus would have indexed III.C too: it is a missing section, not
    a point inside one.
    """
    parts = normalise(path).split(".")
    if ".".join(parts) in known:
        return ".".join(parts)
    for n in range(len(parts) - 1, 0, -1):
        cand = ".".join(parts[:n])
        if cand in known:
            leaf = not any(k.startswith(cand + ".") for k in known)
            return cand if leaf else None
    return None


def check(
    editions: list[Edition], form: PolicyForm, loss_date: date, paths: list[str]
) -> list[CitationCheck]:
    edition = edition_on(editions, loss_date)
    if edition is None:
        return [CitationCheck(p, False, "loss predates corpus") for p in paths]
    known = edition.paths(form)
    out = []
    for p in paths:
        hit = ancestor(p, known)
        if hit is None:
            out.append(CitationCheck(p, False, f"not in {form.value} edition {edition.edition_id}"))
        elif hit == p:
            out.append(CitationCheck(p, True, "ok", hit))
        else:
            out.append(CitationCheck(p, True, f"sub-point of {hit}", hit))
    return out


def hallucinated_rate(results: list[list[CitationCheck]]) -> float:
    flat = [c for r in results for c in r]
    return 0.0 if not flat else sum(not c.valid for c in flat) / len(flat)
