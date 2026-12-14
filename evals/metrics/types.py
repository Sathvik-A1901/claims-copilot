"""Metric result type, shared by the registry and the metric modules."""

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
