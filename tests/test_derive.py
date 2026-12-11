from pathlib import Path

import duckdb
import pytest

from ingest.derive import Outcome, PolicyForm, outcome, policy_form, policy_form_sql

SQL = (Path(__file__).parents[1] / "ingest" / "sql" / "010_core_claims.sql").read_text()

D, GP, R = PolicyForm.DWELLING, PolicyForm.GENERAL_PROPERTY, PolicyForm.RCBAP

CASES = [
    # (occupancyType, condominiumCoverageTypeCode, expected)
    (1, "N", D),
    (2, None, D),
    (11, "N", D),
    (12, "N", D),
    (14, "N", D),
    (16, "U", D),
    (3, "N", GP),  # 5+ units, not a condo
    (13, "N", GP),
    (3, "U", D),  # condo unit in a large building: unit-owner policy
    (3, "L", R),
    (1, "a", R),
    (2, "H", R),
    (15, "A", R),
    (15, None, R),  # residential condo association by occupancy alone
    (4, "N", GP),
    (6, "A", GP),  # non-residential condo association: RCBAP is residential only
    (18, "A", GP),
    (4, "H", GP),
    (19, "U", GP),  # non-residential unit
    (17, "N", GP),
    (None, "A", None),
    (None, None, None),
]


@pytest.mark.parametrize(("occ", "condo", "expected"), CASES)
def test_policy_form_rules(occ: int | None, condo: str | None, expected: PolicyForm | None) -> None:
    assert policy_form(occ, condo) is expected


def test_sql_matches_python() -> None:
    con = duckdb.connect()
    con.execute('CREATE TABLE t ("occupancyType" INTEGER, "condominiumCoverageTypeCode" VARCHAR)')
    con.executemany("INSERT INTO t VALUES (?, ?)", [(o, c) for o, c, _ in CASES])
    rows = con.execute(f"SELECT {policy_form_sql()} FROM t").fetchall()
    got = [r[0] for r in rows]
    assert got == [None if e is None else e.value for _, _, e in CASES]


def test_view_sql_uses_generated_case() -> None:
    assert policy_form_sql() in SQL


def test_outcome() -> None:
    assert outcome(0, 0, 0) is Outcome.CLOSED_WITHOUT_PAYMENT
    assert outcome(None, None, None) is Outcome.CLOSED_WITHOUT_PAYMENT
    assert outcome(0, 12.5, None) is Outcome.PAID
