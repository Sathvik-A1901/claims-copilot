"""Clause labels for the golden set: which clause topic governs each issue a claim raises.

    python -m evals.clause_labels            # pre-fill evals/golden/clause_labels.csv

Pre-filled rows have source=prefill and verified=0. A person checks them and sets
verified=1 (and fixes topic where needed). The recall gate only counts verified rows
once there are at least MIN_VERIFIED of them; before that the metric is report-only.
Topics, not paths, are stored because a clause's path differs across editions.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq

from agents.coverage import ClaimFacts, decision_code, issues
from corpus.topics import Topic
from evals.paths import current_golden

GOLDEN = Path(__file__).parent / "golden"
LABELS = GOLDEN / "clause_labels.csv"
REASONS = GOLDEN / "non_payment_reasons.csv"
MIN_VERIFIED = 50

ISSUE_TOPICS: dict[str, tuple[Topic, ...]] = {
    "building": (Topic.COVERAGE_A,),
    "contents": (Topic.COVERAGE_B,),
    "deductible": (Topic.DEDUCTIBLES,),
    "settlement": (Topic.LOSS_SETTLEMENT,),
    "condo": (Topic.COINSURANCE,),
    "icc": (Topic.COVERAGE_D,),
    "no_payment": (Topic.EXCLUSIONS, Topic.PROPERTY_NOT_INSURED),
}


@dataclass(frozen=True)
class Label:
    claim_id: str
    issue: str
    topics: tuple[Topic, ...]
    source: str
    verified: bool


def load_reasons(path: Path = REASONS) -> dict[str, tuple[str, tuple[Topic, ...]]]:
    """code -> (retrieval query, governing topics). Meanings are verbatim from the
    NfipClaims v3 data dictionary; topics and queries are our mapping."""
    if not path.exists():
        return {}
    out = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            topics = tuple(Topic(t) for t in r["topics"].split("|") if t)
            out[r["code"].strip()] = (r["query"].strip(), topics)
    return out


def golden_facts(golden: Path | None = None) -> list[ClaimFacts]:
    golden = golden or current_golden()
    reasons = {k: v[0] for k, v in load_reasons().items()}
    return [ClaimFacts.from_golden_row(r, reasons) for r in pq.read_table(golden).to_pylist()]


def prefill(golden: Path | None = None) -> list[Label]:
    golden = golden or current_golden()
    reasons = load_reasons()
    rows = {str(r["id"]): r for r in pq.read_table(golden).to_pylist()}
    labels = []
    for f in golden_facts(golden):
        for issue, _ in issues(f):
            topics = ISSUE_TOPICS[issue]
            if issue == "no_payment":
                r = rows[f.claim_id]
                code = decision_code(r)
                if code and code in reasons and reasons[code][1]:
                    topics = reasons[code][1]
            labels.append(Label(f.claim_id, issue, topics, "prefill", False))
    return labels


def write(labels: list[Label], path: Path = LABELS) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "issue", "topics", "source", "verified"])
        for lb in labels:
            w.writerow([lb.claim_id, lb.issue, "|".join(lb.topics), lb.source, int(lb.verified)])


def read(path: Path = LABELS) -> list[Label]:
    if not path.exists():
        return []
    with path.open() as f:
        return [
            Label(
                r["claim_id"],
                r["issue"],
                tuple(Topic(t) for t in r["topics"].split("|")),
                r["source"],
                r["verified"].strip() == "1",
            )
            for r in csv.DictReader(f)
        ]


def main() -> None:
    labels = prefill()
    write(labels)
    print(f"wrote {len(labels)} labels for {len({lb.claim_id for lb in labels})} claims")


if __name__ == "__main__":
    main()
