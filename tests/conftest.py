from __future__ import annotations

import datetime as dt
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest


@pytest.fixture()
def tiny_claims(tmp_path: Path) -> Path:
    """A synthetic claims file with the v3 column names the pipeline reads."""
    n = 120
    occ = [1, 2, 4, 3, 1, 1] * (n // 6)
    condo = ["N", "N", "N", "N", "A", "U"] * (n // 6)
    table = pa.table(
        {
            "id": [f"c{i}" for i in range(n)],
            "dateOfLoss": [dt.date(1995 + i % 30, 1 + i % 12, 1) for i in range(n)],
            "occupancyType": occ,
            "condominiumCoverageTypeCode": condo,
            "amountPaidOnBuildingClaim": [0.0 if i % 4 == 0 else 1000.0 * i for i in range(n)],
            "amountPaidOnContentsClaim": [0.0] * n,
            "amountPaidOnIncreasedCostOfComplianceClaim": [0.0] * n,
            "buildingDamageAmount": [500.0 * (i % 7) ** 3 for i in range(n)],
            "contentsDamageAmount": [100.0 * i for i in range(n)],
            "netBuildingPaymentAmount": [900.0 * i for i in range(n)],
            # Unpaid rows (every 4th): alternate a real decision code with a clerical one.
            "nonPaymentReasonBuilding": [
                ("06" if i % 8 == 0 else "98") if i % 4 == 0 else None for i in range(n)
            ],
            "nonPaymentReasonContents": [None] * n,
        }
    )
    path = tmp_path / "claims.parquet"
    pq.write_table(table, path)
    return path
