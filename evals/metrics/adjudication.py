"""Week 4 metrics: rules-engine amount accuracy and adjudication agreement.

Ground truth is the claim's real outcome. Amounts are compared with the net payment
fields (building + contents; ICC is excluded because its paid amount is the engine's
own input). Agreement is PAY vs PAID and DENY vs CLOSED_WITHOUT_PAYMENT; REFER is
reported separately and counts as disagreement, because a claim a person must look at
did not get decided.

Ceiling: from structured fields alone, unpaid claims whose damage still exceeds the
deductible look like paid ones (their reason is in the adjuster's narrative), so
agreement without narratives cannot pass about 80% on golden v2. The detail reports it.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from functools import cache
from pathlib import Path

import pyarrow as pa

from agents.adjudication import AdjudicationAgent
from corpus.editions import Edition, build_editions
from evals.metrics.types import MetricResult
from rules.engine import ClaimInput, settle
from rules.veto import Decision

BASELINES = Path(__file__).parents[1] / "baselines.json"
MAX_DROP = 0.02


@cache
def _editions() -> tuple[Edition, ...]:
    return tuple(build_editions())


def _net(row: dict[str, object]) -> float:
    total = 0.0
    for k in ("netBuildingPaymentAmount", "netContentsPaymentAmount"):
        v = row.get(k)
        total += float(v) if isinstance(v, int | float | Decimal) else 0.0
    return total


def rules_engine_amount_within_10pct(golden: pa.Table) -> MetricResult:
    name = "rules_engine_amount_within_10pct"
    rows = [r for r in golden.to_pylist() if r.get("outcome") == "PAID" and _net(r) > 0]
    if not rows:
        return MetricResult(
            name, "not_live", threshold="report", detail={"reason": "no paid claims"}
        )
    within = exact = 0
    for r in rows:
        got, truth = settle(ClaimInput.from_row(r)).property_total, _net(r)
        within += abs(got - truth) <= 0.10 * truth
        exact += abs(got - truth) <= 1.0
    return MetricResult(
        name,
        "report",
        within / len(rows),
        "report",
        {"paid_claims": len(rows), "within_10pct": within, "within_1_dollar": exact},
    )


def golden_key(rows: list[dict[str, object]]) -> str:
    """Identifies a golden set by its claim ids, so a baseline only gates the set it
    was measured on."""
    ids = "\n".join(sorted(str(r["id"]) for r in rows))
    return hashlib.sha256(ids.encode()).hexdigest()[:16]


def _baseline(name: str, rows: list[dict[str, object]]) -> float | None:
    if not BASELINES.exists():
        return None
    entry = json.loads(BASELINES.read_text()).get(name) or {}
    if entry.get("golden_key") != golden_key(rows):
        return None
    return float(entry["value"])


def adjudication_agreement(golden: pa.Table) -> MetricResult:
    name = "adjudication_agreement"
    rows = golden.to_pylist()
    if not rows:
        return MetricResult(name, "not_live", threshold="no drop > 2pt", detail={"reason": "empty"})
    agent = AdjudicationAgent(list(_editions()))
    agree = refer = vetoed = ceiling = 0
    confusion: dict[str, int] = {}
    for r in rows:
        paid = r.get("outcome") == "PAID"
        c = ClaimInput.from_row(r)
        a = agent.run(str(r["id"]), c)
        d = a.ruling.decision
        agree += (d is Decision.PAY) == paid and d is not Decision.REFER
        refer += d is Decision.REFER
        vetoed += a.ruling.vetoed
        ceiling += paid or not settle(c).pays
        key = f"{'PAID' if paid else 'CLOSED'}->{d.value}"
        confusion[key] = confusion.get(key, 0) + 1
    value = agree / len(rows)
    base = _baseline(name, rows)
    detail: dict[str, object] = {
        "claims": len(rows),
        "refer_rate": refer / len(rows),
        "vetoed": vetoed,
        "confusion": confusion,
        "ceiling_without_narratives": ceiling / len(rows),
        "baseline": base,
    }
    if base is None:
        return MetricResult(name, "report", value, "no drop > 2pt vs baseline", detail)
    return MetricResult(
        name,
        "pass" if value >= base - MAX_DROP else "fail",
        value,
        f">= {base - MAX_DROP:.4f}",
        detail,
    )
