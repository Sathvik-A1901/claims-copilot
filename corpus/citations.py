"""Citation check: a cited clause must exist in the policy form and edition that governed
the loss.

The parser indexes clauses down to lettered sections (e.g. VII.J). Models often cite a
numbered point inside one (VII.J.1) or a lettered point inside an unlettered article
(IV.A when the corpus holds IV as one clause). When that ancestor has no indexed
children, the citation is resolved to it and counted as valid, but reported separately as a
sub-point so the metric still shows how precise the model was. A citation with no
existing ancestor is hallucinated.

Models also sometimes return a candidate's display text ("Exclusions: A. We only
provide coverage…") instead of its path. When the citation contains the opening of
exactly one clause of the edition, it resolves to that clause and is reported as
quoted.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from corpus.editions import Edition, edition_on
from corpus.parse import Clause
from ingest.derive import PolicyForm


@dataclass(frozen=True)
class CitationCheck:
    path: str
    valid: bool
    reason: str
    resolved: str | None = None  # the clause the citation lands on, if valid

    @property
    def quoted(self) -> bool:
        return self.valid and self.reason.startswith("quoted")

    @property
    def subpoint(self) -> bool:
        return self.valid and self.resolved != self.path and not self.quoted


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


QUOTE_PREFIX = 60  # characters of clause text that must match


def _squash(text: str) -> str:
    return " ".join(text.lower().split())


def quoted_clause(citation: str, clauses: list[Clause]) -> str | None:
    """The path of the one clause whose opening text the citation contains, or None."""
    cite = _squash(citation)
    hits = {
        c.path
        for c in clauses
        if len(opening := _squash(c.text)[:QUOTE_PREFIX]) == QUOTE_PREFIX and opening in cite
    }
    return hits.pop() if len(hits) == 1 else None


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
        if hit is None and (q := quoted_clause(p, edition.for_form(form))):
            out.append(CitationCheck(p, True, f"quoted clause text of {q}", q))
        elif hit is None:
            out.append(CitationCheck(p, False, f"not in {form.value} edition {edition.edition_id}"))
        elif hit == p:
            out.append(CitationCheck(p, True, "ok", hit))
        else:
            out.append(CitationCheck(p, True, f"sub-point of {hit}", hit))
    return out


def hallucinated_rate(results: list[list[CitationCheck]]) -> float:
    flat = [c for r in results for c in r]
    return 0.0 if not flat else sum(not c.valid for c in flat) / len(flat)
