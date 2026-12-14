"""Metric registry. Each metric goes live in the week its component lands.

A metric returns a MetricResult. `status="not_live"` means the component it measures
does not exist yet; the suite reports it but does not gate on it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import pyarrow as pa

Status = Literal["pass", "fail", "not_live", "report"]


@dataclass(frozen=True)
class MetricResult:
    name: str
    status: Status
    value: float | None = None
    threshold: str | None = None
    detail: dict[str, object] = field(default_factory=dict)


MetricFn = Callable[[pa.Table], MetricResult]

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
    _stub("extraction_field_f1", ">= 0.90", 3),
    _stub("adjudication_agreement", "no drop > 2pt vs main", 4),
    _stub("rules_engine_amount_within_10pct", "report", 4),
    _stub("escalation_precision_recall", "report", 5),
    _stub("straight_through_rate", "report", 5),
    _stub("p95_latency_s", "report", 6),
    _stub("cost_per_claim_usd", "no rise > 20% vs main", 6),
]


def _coverage_metrics() -> list[MetricFn]:
    from evals.metrics.coverage import clause_recall_at_5, hallucinated_citation_rate

    return [clause_recall_at_5, hallucinated_citation_rate]


METRICS[1:1] = _coverage_metrics()
