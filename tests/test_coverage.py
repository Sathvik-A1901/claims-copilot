from datetime import date
from pathlib import Path

import pytest

from agents.coverage import ClaimFacts, CoverageAgent, decision_code, issues
from corpus.editions import RAW, build_editions
from corpus.topics import Topic, resolve
from evals.clause_labels import load_reasons
from evals.paths import current_golden
from ingest.derive import PolicyForm
from llm.client import ChatResponse

D = PolicyForm.DWELLING
real = pytest.mark.skipif(not (RAW / "ecfr").exists(), reason="corpus not fetched")


def test_decision_code_skips_clerical_codes() -> None:
    assert (
        decision_code({"nonPaymentReasonBuilding": "98", "nonPaymentReasonContents": "06"}) == "06"
    )
    assert decision_code({"nonPaymentReasonBuilding": "99"}) is None
    assert decision_code({"nonPaymentReasonBuilding": " 01 "}) == "01"


def test_issues_follow_claim_facts() -> None:
    f = ClaimFacts(
        "c",
        PolicyForm.RCBAP,
        date(2015, 1, 1),
        building_damage=1,
        icc_paid=5,
        closed_without_payment=True,
        non_payment_issue="seepage",
    )
    got = dict(issues(f))
    assert set(got) == {"building", "deductible", "settlement", "condo", "icc", "no_payment"}
    assert got["no_payment"] == "seepage"


def test_reason_table_covers_all_decision_codes() -> None:
    reasons = load_reasons()
    expected = {f"{i:02d}" for i in range(1, 21)} | {"97"}
    assert set(reasons) == expected
    assert all(topics for _, topics in reasons.values())


def test_current_golden_picks_highest_version(tmp_path: Path) -> None:
    for v in (1, 2, 10):
        (tmp_path / f"golden_v{v}.parquet").touch()
    assert current_golden(tmp_path).name == "golden_v10.parquet"


@real
def test_topics_resolve_in_every_edition_and_form() -> None:
    must = [
        Topic.COVERAGE_A,
        Topic.COVERAGE_B,
        Topic.DEDUCTIBLES,
        Topic.EXCLUSIONS,
        Topic.LOSS_SETTLEMENT,
        Topic.REQUIREMENTS_IN_CASE_OF_LOSS,
        Topic.DEFINITIONS,
        Topic.PROPERTY_NOT_INSURED,
    ]
    for e in build_editions():
        for form in PolicyForm:
            for t in must:
                assert resolve(e, form, t), (e.edition_id, form, t)
            assert bool(resolve(e, form, Topic.COINSURANCE)) == (form is PolicyForm.RCBAP)


class FakeLLM:
    def __init__(self, text: str) -> None:
        self.text = text

    def chat(self, system: str, user: str, *, json_mode: bool = False) -> ChatResponse:
        return ChatResponse(self.text, "fake", 1, 1)


@real
def test_agent_drops_citations_not_in_the_edition() -> None:
    f = ClaimFacts("c", D, date(2012, 6, 1), building_damage=10_000)
    llm = FakeLLM('{"clauses": ["III.A", "VI", "XII.Z"], "rationale": "III.A and VI apply"}')
    r = CoverageAgent(build_editions(), llm).run(f)
    assert r.selected == ["III.A", "VI"]
    assert r.invalid_citations == ["XII.Z"]
    assert r.edition_id == "2011-10-01"


@real
def test_agent_survives_non_json_reply() -> None:
    f = ClaimFacts("c", D, date(2012, 6, 1), building_damage=10_000)
    r = CoverageAgent(build_editions(), FakeLLM("not json")).run(f)
    assert r.selected == [] and r.invalid_citations == []
