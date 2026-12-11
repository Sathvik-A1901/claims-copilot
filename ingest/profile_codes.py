"""Print the distinct code values the derivations depend on, with counts.

python -m ingest.profile_codes
"""

from __future__ import annotations

import duckdb

from ingest.config import Settings

CODE_COLUMNS = [
    "occupancyType",
    "condominiumCoverageTypeCode",
    "buildingDeductibleCode",
    "contentsDeductibleCode",
    "nonPaymentReasonBuilding",
    "nonPaymentReasonContents",
    "causeOfDamage",
]


def main() -> None:
    path = str(Settings().claims_parquet)
    con = duckdb.connect()
    for col in CODE_COLUMNS:
        rows = con.execute(
            f'SELECT "{col}" AS v, count(*) AS n FROM read_parquet(?) GROUP BY 1 ORDER BY 2 DESC',
            [path],
        ).fetchall()
        print(f"\n== {col} ({len(rows)} values)")
        for v, n in rows[:40]:
            print(f"  {v!r:>12}  {n:>10,}")


if __name__ == "__main__":
    main()
