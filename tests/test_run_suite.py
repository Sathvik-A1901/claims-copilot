from pathlib import Path

import pytest

import evals.metrics.coverage as coverage_metrics
from evals.golden_build import build
from evals.run_suite import main


@pytest.fixture(autouse=True)
def no_recordings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite must be green on a fresh checkout, whatever LLM runs are committed."""
    monkeypatch.setattr(coverage_metrics, "RECORDINGS", tmp_path / "recordings")


def test_suite_green_without_golden(tmp_path: Path) -> None:
    assert (
        main(["--golden", str(tmp_path / "missing.parquet"), "--out", str(tmp_path / "s.json")])
        == 0
    )


def test_suite_green_with_golden(tiny_claims: Path, tmp_path: Path) -> None:
    golden = tmp_path / "g.parquet"
    build(tiny_claims, 30, 7, golden)
    assert main(["--golden", str(golden), "--out", str(tmp_path / "s.json")]) == 0
