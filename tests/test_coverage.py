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
    assert r.selected_by_issue["building"] == ["III.A", "VI"]  # flat reply: first issue
    assert r.selected[:2] == ["III.A", "VI"]
    assert r.invalid_citations == ["XII.Z"]
    assert r.edition_id == "2011-10-01"


@real
def test_agent_survives_non_json_reply() -> None:
    f = ClaimFacts("c", D, date(2012, 6, 1), building_damage=10_000)
    r = CoverageAgent(build_editions(), FakeLLM("not json")).run(f)
    assert r.selected == [] and r.invalid_citations == []


@real
def test_agent_takes_choices_per_issue_and_falls_back_to_top_hit() -> None:
    f = ClaimFacts("c", D, date(2012, 6, 1), building_damage=10_000)
    agent = CoverageAgent(build_editions())
    top = {i: hits[0].clause.path for i, hits in agent.retrieve(f).retrieved.items()}
    reply = '{"issues": {"building": ["III.A.1"], "deductible": ["XII.Z"]}, "rationale": "x"}'
    r = CoverageAgent(build_editions(), FakeLLM(reply)).run(f)
    assert r.selected_by_issue["building"] == ["III.A.1"]
    assert r.invalid_citations == ["XII.Z"]
    assert r.selected_by_issue["deductible"] == [top["deductible"]]
    assert r.selected_by_issue["settlement"] == [top["settlement"]]
    assert r.fallback_issues == ["deductible", "settlement"]


def test_prompt_states_outcome() -> None:
    from agents.coverage import SYSTEM, _outcome

    assert "never call a paid claim denied" in SYSTEM
    paid = ClaimFacts("c", D, date(2012, 6, 1), building_damage=1)
    assert _outcome(paid) == "PAID"
    assert _outcome(ClaimFacts("c", D, date(2012, 6, 1), closed_without_payment=True)) == (
        "CLOSED WITHOUT PAYMENT"
    )


@real
def test_citation_metric_rescores_recording(tmp_path: Path) -> None:
    import json

    import pyarrow as pa

    from evals.clause_labels import golden_facts
    from evals.metrics.coverage import hallucinated_citation_rate

    f = golden_facts()[0]
    rec = tmp_path / "coverage_fake_20260101.jsonl"
    row = {"claim_id": f.claim_id, "selected": [], "invalid_citations": ["III.A.1", "ZZ.Q"]}
    rec.write_text(json.dumps(row) + "\n")
    m = hallucinated_citation_rate(pa.table({}), tmp_path)
    assert m.status == "fail" and m.value == 0.5
    assert m.detail["subpoint_citations"] == 1


def test_recorder_resumes_and_retries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from evals import record_coverage as rc

    out = tmp_path / "r.jsonl"
    out.write_text('{"claim_id": "a"}\n{"claim_id": "b"}\n')
    assert rc.done_ids(out) == {"a", "b"}
    calls = []

    class Flaky:
        def run(self, fact: ClaimFacts) -> str:
            calls.append(fact)
            if len(calls) < 3:
                raise httpx.ReadTimeout("slow")
            return "ok"

    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    fact = ClaimFacts("c", D, date(2012, 6, 1))
    assert rc.run_with_retry(Flaky(), fact) == "ok"  # type: ignore[arg-type]
    assert len(calls) == 3
