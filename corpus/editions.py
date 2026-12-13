"""Group fetched policy texts into editions and answer "which text governed on date D?".

Each raw file is a snapshot: eCFR files are dated by their amendment date; govinfo annual
editions of Title 44 are revised as of 1 October each year. Consecutive snapshots whose
clauses are identical (after whitespace normalisation) collapse into one edition.

The 2000 SFIP rewrite took effect 2000-12-31, so the earliest edition starts there even
though its first snapshot is the 2001 annual edition.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from corpus.parse import Clause, parse
from ingest.derive import PolicyForm

RAW = Path(__file__).parent / "raw"
SFIP_2000_EFFECTIVE = date(2000, 12, 31)


@dataclass
class Edition:
    effective_from: date
    sources: list[str]
    clauses: list[Clause] = field(repr=False)
    fingerprint: str = ""

    @property
    def edition_id(self) -> str:
        return self.effective_from.isoformat()

    def for_form(self, form: PolicyForm) -> list[Clause]:
        return [c for c in self.clauses if c.form is form]

    def paths(self, form: PolicyForm) -> set[str]:
        return {c.path for c in self.for_form(form)}


def fingerprint(clauses: list[Clause]) -> str:
    h = hashlib.sha256()
    for c in sorted(clauses, key=lambda c: (c.appendix, c.path)):
        h.update(f"{c.appendix}|{c.path}|{c.text}\n".encode())
    return h.hexdigest()


def snapshots(raw: Path = RAW) -> list[tuple[date, str, list[Clause]]]:
    snaps: list[tuple[date, str, list[Clause]]] = []
    for f in sorted((raw / "govinfo").glob("*.xml")):
        snaps.append((date(int(f.stem), 10, 1), f"govinfo/{f.name}", parse(f.read_bytes())))
    for f in sorted((raw / "ecfr").glob("*.xml")):
        snaps.append((date.fromisoformat(f.stem), f"ecfr/{f.name}", parse(f.read_bytes())))
    return sorted((s for s in snaps if s[2]), key=lambda s: s[0])


def build_editions(raw: Path = RAW) -> list[Edition]:
    editions: list[Edition] = []
    for when, source, clauses in snapshots(raw):
        fp = fingerprint(clauses)
        if editions and editions[-1].fingerprint == fp:
            editions[-1].sources.append(source)
            continue
        start = when if editions else min(when, SFIP_2000_EFFECTIVE)
        editions.append(Edition(start, [source], clauses, fp))
    return editions


def edition_on(editions: list[Edition], loss_date: date) -> Edition | None:
    """The edition in force on loss_date, or None if the loss predates the corpus."""
    current = None
    for e in editions:
        if e.effective_from <= loss_date:
            current = e
    return current


def write_index(editions: list[Edition], out: Path) -> None:
    out.write_text(
        json.dumps(
            [
                {
                    "edition_id": e.edition_id,
                    "sources": e.sources,
                    "fingerprint": e.fingerprint,
                    "clauses": len(e.clauses),
                }
                for e in editions
            ],
            indent=2,
        )
    )
