"""Coverage metrics: clause recall@5 (retrieval) and hallucinated-citation rate (LLM)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import pyarrow as pa

from agents.coverage import CoverageAgent
from corpus.citations import check
from corpus.editions import Edition, build_editions, edition_on
from corpus.topics import resolve
from evals.clause_labels import MIN_VERIFIED, golden_facts, read
from evals.metrics.types import MetricResult

RECORDINGS = Path(__file__).parents[1] / "recordings"


@cache
def _editions() -> tuple[Edition, ...]:
    return tuple(build_editions())


def clause_recall_at_5(golden: pa.Table) -> MetricResult:
    labels = read()
    if not labels or golden.num_rows == 0:
        return MetricResult(
            "coverage_clause_recall_at_5",
            "not_live",
            threshold=">= 0.95",
            detail={"reason": "no clause labels"},
        )
    editions = list(_editions())
    agent = CoverageAgent(editions)
    facts = {f.claim_id: f for f in golden_facts()}
    results = {cid: agent.retrieve(f) for cid, f in facts.items()}
    hits = total = v_hits = v_total = 0
    misses: dict[str, int] = {}
    for lb in labels:
        f, res = facts.get(lb.claim_id), results.get(lb.claim_id)
        if f is None or res is None:
            continue
        ed = edition_on(editions, f.date_of_loss)
        if ed is None:
            continue
        want = {p for t in lb.topics if (p := resolve(ed, f.form, t))}
        got = {h.clause.path for h in res.retrieved.get(lb.issue, [])[:5]}
        ok = bool(want & got)
        total += 1
        hits += ok
        if lb.verified:
            v_total += 1
            v_hits += ok
        if not ok:
            misses[lb.issue] = misses.get(lb.issue, 0) + 1
    recall = hits / total if total else 0.0
    detail: dict[str, object] = {"labels": total, "verified": v_total, "misses_by_issue": misses}
    if v_total >= MIN_VERIFIED:
        v_recall = v_hits / v_total
        detail["recall_all_prefilled"] = recall
        return MetricResult(
            "coverage_clause_recall_at_5",
            "pass" if v_recall >= 0.95 else "fail",
            v_recall,
            ">= 0.95 (verified)",
            detail,
        )
    return MetricResult(
        "coverage_clause_recall_at_5",
        "report",
        recall,
        f">= 0.95 once {MIN_VERIFIED} labels verified",
        detail,
    )


def hallucinated_citation_rate(golden: pa.Table, recordings: Path | None = None) -> MetricResult:
    """Share of recorded citations with no matching clause in the governing edition.

    Citations are re-checked against the corpus here, not taken from the recording, so
    the score follows the current citation rule. Sub-point citations (VII.J.1) count as
    valid and are reported separately.
    """
    files = sorted((recordings or RECORDINGS).glob("coverage_*.jsonl"))
    if not files:
        return MetricResult(
            "hallucinated_citation_rate",
            "not_live",
            threshold="== 0",
            detail={"reason": "no recorded coverage runs"},
        )
    latest = files[-1]
    editions = list(_editions())
    facts = {f.claim_id: f for f in golden_facts()}
    cited = invalid = sub = quoted = skipped = 0
    for line in latest.read_text().splitlines():
        r = json.loads(line)
        f = facts.get(str(r["claim_id"]))
        if f is None:
            skipped += 1
            continue
        for c in check(editions, f.form, f.date_of_loss, r["selected"] + r["invalid_citations"]):
            cited += 1
            invalid += not c.valid
            sub += c.subpoint
            quoted += c.quoted
    rate = invalid / cited if cited else 0.0
    return MetricResult(
        "hallucinated_citation_rate",
        "pass" if rate == 0 else "fail",
        rate,
        "== 0",
        {
            "recording": latest.name,
            "citations": cited,
            "invalid": invalid,
            "subpoint_citations": sub,
            "subpoint_rate": round(sub / cited, 4) if cited else 0.0,
            "quoted_text_citations": quoted,
            "claims_not_in_golden": skipped,
        },
    )
