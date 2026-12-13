from pathlib import Path

import pyarrow.parquet as pq

from evals.golden_build import allocate, build


def test_allocate_caps_small_strata() -> None:
    alloc = allocate({"a": 3, "b": 100, "c": 100}, 60)
    assert alloc["a"] == 3
    assert sum(alloc.values()) == 60


def test_build_is_deterministic_and_filters_dates(tiny_claims: Path, tmp_path: Path) -> None:
    out1, out2 = tmp_path / "g1.parquet", tmp_path / "g2.parquet"
    s1 = build(tiny_claims, 30, 7, out1)
    build(tiny_claims, 30, 7, out2)
    t1, t2 = pq.read_table(out1), pq.read_table(out2)
    assert s1["size"] == 30
    assert sorted(t1.column("id").to_pylist()) == sorted(t2.column("id").to_pylist())
    assert min(t1.column("dateOfLoss").to_pylist()).year >= 2001


def test_unpaid_claims_need_a_decision_code(tiny_claims: Path, tmp_path: Path) -> None:
    out = tmp_path / "g.parquet"
    build(tiny_claims, 60, 7, out)
    rows = pq.read_table(out).to_pylist()
    unpaid = [r for r in rows if r["outcome"] == "CLOSED_WITHOUT_PAYMENT"]
    assert unpaid and all(r["nonPaymentReasonBuilding"] == "06" for r in unpaid)
