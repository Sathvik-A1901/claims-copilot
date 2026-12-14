"""Build the frozen golden set from the claims Parquet file.

    python -m evals.golden_build --size 280 --seed 20261210

Stratified by derived policy form x severity band x outcome, losses from 2001-01-01 on
(the 2000 SFIP rewrite took effect 2000-12-31). Rare strata are taken whole and the
remainder is spread over the larger ones, so RCBAP and General Property are oversampled
relative to their share of the data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import duckdb

from ingest.config import Settings
from ingest.derive import policy_form_sql

GOLDEN_DIR = Path(__file__).parent / "golden"
MIN_LOSS_DATE = "2001-01-01"

STRATA_SQL = """
WITH base AS (
  SELECT *,
    {policy_form_case} AS policy_form,
    CASE WHEN coalesce("amountPaidOnBuildingClaim",0) + coalesce("amountPaidOnContentsClaim",0)
              + coalesce("amountPaidOnIncreasedCostOfComplianceClaim",0) > 0
         THEN 'PAID' ELSE 'CLOSED_WITHOUT_PAYMENT' END AS outcome,
    coalesce("buildingDamageAmount",0) + coalesce("contentsDamageAmount",0) AS total_damage
  FROM read_parquet($path)
  WHERE "dateOfLoss" >= DATE '{min_date}'
)
SELECT *,
  CASE WHEN total_damage < 10000 THEN 'LOW'
       WHEN total_damage < 75000 THEN 'MEDIUM'
       ELSE 'HIGH' END AS severity
FROM base
WHERE policy_form IS NOT NULL
  -- An unpaid claim must carry a real non-payment decision. Codes 98 (error, delete
  -- claim) and 99 (erroneous assignment) are clerical, not decisions, and unpaid claims
  -- with no reason code at all have no decision to score against. (Golden v2.)
  AND NOT (outcome = 'CLOSED_WITHOUT_PAYMENT' AND (
        coalesce(CAST("nonPaymentReasonBuilding" AS VARCHAR), '') IN ('', '98', '99')
    AND coalesce(CAST("nonPaymentReasonContents" AS VARCHAR), '') IN ('', '98', '99')))
"""


def allocate(sizes: dict[str, int], total: int) -> dict[str, int]:
    """Equal share per stratum, capped by availability; leftovers go to strata with room."""
    alloc = {k: 0 for k in sizes}
    remaining = total
    open_strata = {k for k, n in sizes.items() if n > 0}
    while remaining > 0 and open_strata:
        share = max(1, remaining // len(open_strata))
        for k in sorted(open_strata):
            take = min(share, sizes[k] - alloc[k], remaining)
            alloc[k] += take
            remaining -= take
            if alloc[k] >= sizes[k]:
                open_strata.discard(k)
            if remaining == 0:
                break
    return alloc


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _count(con: duckdb.DuckDBPyConnection, path: Path) -> int:
    row = con.execute(f"SELECT count(*) FROM read_parquet('{path}')").fetchone()
    return int(row[0]) if row else 0


def build(parquet: Path, size: int, seed: int, out: Path) -> dict[str, object]:
    con = duckdb.connect()
    strata_sql = STRATA_SQL.format(min_date=MIN_LOSS_DATE, policy_form_case=policy_form_sql())
    con.execute(
        f"CREATE TEMP TABLE s AS {strata_sql}",
        {"path": str(parquet)},
    )
    rows = con.execute(
        "SELECT policy_form || '|' || severity || '|' || outcome AS k, count(*) FROM s GROUP BY 1"
    ).fetchall()
    sizes = {k: int(n) for k, n in rows}
    alloc = allocate(sizes, size)
    parts = []
    for k, n in sorted(alloc.items()):
        if n == 0:
            continue
        form, sev, outc = k.split("|")
        parts.append(
            f"(SELECT * FROM s WHERE policy_form='{form}' AND severity='{sev}' "
            f"AND outcome='{outc}' ORDER BY hash(id, {seed}) LIMIT {n})"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({' UNION ALL '.join(parts)}) TO '{out}' (FORMAT parquet)")
    summary = {
        "size": _count(con, out),
        "seed": seed,
        "min_loss_date": MIN_LOSS_DATE,
        "strata": {k: v for k, v in sorted(alloc.items()) if v},
        "source": parquet.name,
        "source_sha256": _sha256(parquet),
    }
    out.with_suffix(".json").write_text(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=280)
    ap.add_argument("--seed", type=int, default=20261210)
    ap.add_argument("--out", type=Path, default=GOLDEN_DIR / "golden_v2.parquet")
    args = ap.parse_args()
    print(json.dumps(build(Settings().claims_parquet, args.size, args.seed, args.out), indent=2))


if __name__ == "__main__":
    main()
