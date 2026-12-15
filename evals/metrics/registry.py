"""Metric registry. Each metric goes live in the week its component lands.

A metric returns a MetricResult. `status="not_live"` means the component it measures
does not exist yet; the suite reports it but does not gate on it.
"""

from __future__ import annotations

import pyarrow as pa

from evals.metrics.types import MetricFn, MetricResult, Status

__all__ = ["MetricFn", "MetricResult", "Status"]

REQUIRED_GOLDEN_COLUMNS = (
    "id",
    "dateOfLoss",
    "policy_form",
    "outcome",
    "severity",
    "amountPaidOnBuildingClaim",
    "netBuildingPaymentAmount",
)


def golden_integrity(golden: pa.Table) -> MetricResult:
    missing = [c for c in REQUIRED_GOLDEN_COLUMNS if c not in golden.column_names]
    ids = golden.column("id").to_pylist() if "id" in golden.column_names else []
    dupes = len(ids) - len(set(ids))
    ok = not missing and dupes == 0 and golden.num_rows > 0
    return MetricResult(
        "golden_integrity",
        "pass" if ok else "fail",
        float(golden.num_rows),
        detail={"missing_columns": missing, "duplicate_ids": dupes},
    )


def _stub(name: str, threshold: str, week: int) -> MetricFn:
    def fn(_: pa.Table) -> MetricResult:
        return MetricResult(name, "not_live", threshold=threshold, detail={"live_in_week": week})

    return fn


METRICS: list[MetricFn] = [
    golden_integrity,
    _stub("p95_latency_s", "report", 6),
    _stub("cost_per_claim_usd", "no rise > 20% vs main", 6),
]


def _coverage_metrics() -> list[MetricFn]:
    from evals.metrics.adjudication import (
        adjudication_agreement,
        adjudication_with_notes,
        rules_engine_amount_within_10pct,
    )
    from evals.metrics.coverage import clause_recall_at_5, hallucinated_citation_rate
    from evals.metrics.extraction import extraction_field_f1
    from evals.metrics.graph import escalation_precision_recall, straight_through_rate

    return [
        clause_recall_at_5,
        hallucinated_citation_rate,
        extraction_field_f1,
        adjudication_agreement,
        adjudication_with_notes,
        rules_engine_amount_within_10pct,
        escalation_precision_recall,
        straight_through_rate,
    ]


METRICS[1:1] = _coverage_metrics()
