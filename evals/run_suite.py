"""Run the eval suite and write a scorecard.

    python -m evals.run_suite [--golden PATH]  (default: newest evals/golden/golden_vN.parquet)

Exit code 1 if any live metric fails. If the golden set has not been built yet, every
metric is reported as not_live and the run passes (week 1: "CI runs an empty suite green").
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from evals.metrics.registry import METRICS, MetricResult
from evals.paths import current_golden

DEFAULT_GOLDEN = current_golden()


def run(golden_path: Path) -> list[MetricResult]:
    if not golden_path.exists():
        return [
            MetricResult(
                getattr(m, "__name__", "metric"),
                "not_live",
                detail={"reason": f"golden set not built: {golden_path}"},
            )
            for m in METRICS[:1]
        ] + [m(pa.table({})) for m in METRICS[1:]]
    golden = pq.read_table(golden_path)
    return [m(golden) for m in METRICS]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    ap.add_argument("--out", type=Path, default=Path("scorecard.json"))
    args = ap.parse_args(argv)

    results = run(args.golden)
    card = {
        "measured_at": datetime.now(UTC).isoformat(),
        "golden": str(args.golden),
        "results": [asdict(r) for r in results],
    }
    args.out.write_text(json.dumps(card, indent=2))
    for r in results:
        val = "" if r.value is None else f" {r.value:g}"
        print(f"{r.status:>9}  {r.name}{val}")
    return 1 if any(r.status == "fail" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
