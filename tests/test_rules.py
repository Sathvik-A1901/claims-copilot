from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from corpus.topics import Topic
from ingest.codes import DEDUCTIBLE_DOLLARS
from ingest.derive import PolicyForm
from rules.engine import ClaimInput, rcbap_proration, settle
from rules.limits import building_max, contents_max, icc_max
from rules.veto import Decision, review

D, GP, R = PolicyForm.DWELLING, PolicyForm.GENERAL_PROPERTY, PolicyForm.RCBAP
DOL = date(2012, 6, 1)
money = st.floats(min_value=0, max_value=3_000_000, allow_nan=False)
codes = st.sampled_from(sorted(DEDUCTIBLE_DOLLARS))
forms = st.sampled_from(list(PolicyForm))


@st.composite
def claims(draw: st.DrawFn) -> ClaimInput:
    return ClaimInput(
        form=draw(forms),
        date_of_loss=draw(st.dates(date(2001, 1, 1), date(2024, 12, 31))),
        building_damage=draw(money),
        contents_damage=draw(money),
        building_coverage=draw(money),
        contents_coverage=draw(money),
        building_deductible_code=draw(codes),
        contents_deductible_code=draw(codes),
        building_replacement_cost=draw(st.none() | money),
        units=draw(st.integers(1, 200)),
        icc_claimed=draw(st.floats(0, 100_000, allow_nan=False)),
    )


@given(claims())
def test_payment_never_exceeds_limits_or_damage(c: ClaimInput) -> None:
    s = settle(c)
    assert 0 <= s.building <= min(c.building_coverage, building_max(c.form, c.units)) + 0.01
    assert 0 <= s.contents <= min(c.contents_coverage, contents_max(c.form)) + 0.01
    assert s.building <= c.building_damage + 0.01 and s.contents <= c.contents_damage + 0.01
    assert 0 <= s.icc <= icc_max(c.date_of_loss)


@given(claims(), st.floats(0, 500_000, allow_nan=False))
def test_more_damage_never_pays_less(c: ClaimInput, extra: float) -> None:
    from dataclasses import replace

    more = replace(c, building_damage=c.building_damage + extra)
    assert settle(more).building >= settle(c).building - 0.01


@given(claims(), codes, codes)
def test_higher_deductible_never_pays_more(c: ClaimInput, a: str, b: str) -> None:
    from dataclasses import replace

    lo, hi = sorted((a, b), key=DEDUCTIBLE_DOLLARS.__getitem__)
    assert settle(replace(c, building_deductible_code=hi)).building <= (
        settle(replace(c, building_deductible_code=lo)).building + 0.01
    )


@given(claims())
def test_proration_is_a_share(c: ClaimInput) -> None:
    p = rcbap_proration(c)
    assert 0 <= p <= 1 and (c.form is R or p == 1)


def test_worked_examples() -> None:
    s = settle(ClaimInput(D, DOL, 30_000, 5_000, 250_000, 100_000, "1", "1"))
    assert (s.building, s.contents) == (29_000, 4_000)
    assert [x.topic for x in s.steps][:3] == [Topic.COVERAGE_A, Topic.DEDUCTIBLES, Topic.COVERAGE_B]
    capped = settle(ClaimInput(D, DOL, 400_000, 0, 300_000, 0, "0", None))
    assert capped.building == 250_000  # statutory max beats coverage purchased
    assert settle(ClaimInput(GP, DOL, 400_000, 0, 450_000, 0, "0", None)).building == 399_500
    below = settle(ClaimInput(D, DOL, 900, 0, 100_000, 0, "1", None))
    assert not below.pays


def test_rcbap_coinsurance() -> None:
    # 10 units, RCV $2M: required = min(0.8 x 2M, 2.5M) = 1.6M; insured 800k -> half paid
    c = ClaimInput(R, DOL, 100_000, 0, 800_000, 0, "1", None, 2_000_000, 10)
    assert rcbap_proration(c) == 0.5
    assert settle(c).building == 49_000
    insured = ClaimInput(R, DOL, 100_000, 0, 1_600_000, 0, "1", None, 2_000_000, 10)
    assert settle(insured).building == 99_000


def test_icc_limit_by_date() -> None:
    assert icc_max(date(2003, 4, 30)) == 20_000 and icc_max(date(2003, 5, 1)) == 30_000
    s = settle(ClaimInput(D, DOL, icc_claimed=45_000))
    assert s.icc == 30_000 and s.pays


def test_unknown_deductible_goes_to_review() -> None:
    s = settle(ClaimInput(D, DOL, 10_000, 0, 100_000, 0, None, None))
    assert s.review_reasons and s.building == 10_000
    assert review(Decision.PAY, 10_000, s).decision is Decision.REFER


@pytest.mark.parametrize(
    ("proposed", "amount", "damage", "want", "vetoed"),
    [
        (Decision.PAY, 29_000, 30_000, Decision.PAY, False),
        (Decision.PAY, 99_999, 30_000, Decision.PAY, True),  # amount overridden
        (Decision.PAY, 500, 900, Decision.DENY, True),  # nothing payable
        (Decision.DENY, 0, 30_000, Decision.REFER, True),  # payable loss: a person decides
        (Decision.DENY, 0, 900, Decision.DENY, False),
        (Decision.REFER, 0, 30_000, Decision.REFER, False),
    ],
)
def test_veto(
    proposed: Decision, amount: float, damage: float, want: Decision, vetoed: bool
) -> None:
    s = settle(ClaimInput(D, DOL, damage, 0, 250_000, 0, "1", None))
    r = review(proposed, amount, s)
    assert (r.decision, r.vetoed) == (want, vetoed)
    assert r.amount == (s.total if want is Decision.PAY else 0)


def test_from_row_handles_decimals_and_blanks() -> None:
    from decimal import Decimal

    row = {
        "policy_form": "RCBAP",
        "dateOfLoss": DOL,
        "buildingDamageAmount": 5000,
        "totalBuildingInsuranceCoverage": Decimal("250000.00"),
        "buildingDeductibleCode": " ",
        "numberOfUnits": None,
    }
    c = ClaimInput.from_row(row)
    assert c.building_coverage == 250_000 and c.building_deductible_code is None and c.units == 1
