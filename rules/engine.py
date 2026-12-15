"""Settle a claim: turn adjusted damage into the amount the policy pays.

Code decides the money. An agent may propose a decision and an amount; the engine
computes the amount from the facts and can veto the proposal (see rules.veto). Every
step names the policy topic that governs it, so the adjuster's view can cite clauses.

Order per coverage, as the SFIP applies it: coinsurance proration (RCBAP building only),
then the deductible, then the lesser of the coverage purchased and the program maximum.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from corpus.topics import Topic
from ingest.derive import PolicyForm
from rules.limits import (
    COINSURANCE_SHARE,
    building_max,
    contents_max,
    deductible,
    icc_max,
)


@dataclass(frozen=True)
class ClaimInput:
    form: PolicyForm
    date_of_loss: date
    building_damage: float = 0.0
    contents_damage: float = 0.0
    building_coverage: float = 0.0
    contents_coverage: float = 0.0
    building_deductible_code: str | None = None
    contents_deductible_code: str | None = None
    building_replacement_cost: float | None = None
    units: int = 1
    icc_claimed: float = 0.0
    # Dollar deductibles as a declarations page states them; used instead of the codes
    # when set (documents carry dollars, the claims data carries codes).
    building_deductible: int | None = None
    contents_deductible: int | None = None

    @classmethod
    def from_row(cls, row: dict[str, object]) -> ClaimInput:
        def num(k: str) -> float:
            v = row.get(k)
            return float(v) if isinstance(v, int | float | Decimal) else 0.0

        def code(k: str) -> str | None:
            v = row.get(k)
            return str(v).strip() if v is not None and str(v).strip() else None

        dol = row["dateOfLoss"]
        assert isinstance(dol, date)
        rcv = num("buildingReplacementCost")
        units = row.get("numberOfUnits")
        return cls(
            form=PolicyForm(str(row["policy_form"])),
            date_of_loss=dol,
            building_damage=num("buildingDamageAmount"),
            contents_damage=num("contentsDamageAmount"),
            building_coverage=num("totalBuildingInsuranceCoverage"),
            contents_coverage=num("totalContentsInsuranceCoverage"),
            building_deductible_code=code("buildingDeductibleCode"),
            contents_deductible_code=code("contentsDeductibleCode"),
            building_replacement_cost=rcv or None,
            units=int(units) if isinstance(units, int) and units > 0 else 1,
            icc_claimed=num("amountPaidOnIncreasedCostOfComplianceClaim"),
        )


@dataclass(frozen=True)
class Step:
    coverage: str  # building | contents | icc
    rule: str
    topic: Topic
    before: float
    after: float
    note: str = ""


@dataclass
class Settlement:
    building: float = 0.0
    contents: float = 0.0
    icc: float = 0.0
    steps: list[Step] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)

    @property
    def property_total(self) -> float:
        return self.building + self.contents

    @property
    def total(self) -> float:
        return self.building + self.contents + self.icc

    @property
    def pays(self) -> bool:
        return self.total > 0

    def topics(self) -> list[Topic]:
        out: list[Topic] = []
        for s in self.steps:
            if s.topic not in out:
                out.append(s.topic)
        return out


def _coverage(
    s: Settlement,
    name: str,
    damage: float,
    code: str | None,
    purchased: float,
    program_max: int,
    insuring: Topic,
    prorate: float = 1.0,
    dollars: int | None = None,
) -> float:
    if damage <= 0:
        return 0.0
    amount = damage
    s.steps.append(Step(name, "adjusted damage", insuring, 0.0, amount))
    if prorate < 1.0:
        new = amount * prorate
        s.steps.append(
            Step(name, "coinsurance proration", Topic.COINSURANCE, amount, new, f"x {prorate:.4f}")
        )
        amount = new
    ded = dollars if dollars is not None else deductible(code)
    if ded is None:
        s.review_reasons.append(f"{name} deductible code {code!r} unknown")
        ded = 0
    new = max(amount - ded, 0.0)
    s.steps.append(Step(name, "deductible", Topic.DEDUCTIBLES, amount, new, f"${ded:,}"))
    amount = new
    limit = min(purchased, program_max) if purchased > 0 else 0.0
    if purchased <= 0:
        s.review_reasons.append(f"no {name} coverage purchased")
    if amount > limit:
        s.steps.append(Step(name, "limit", Topic.LOSS_PAYMENT, amount, limit, f"${limit:,.0f}"))
        amount = limit
    return round(amount, 2)


def rcbap_proration(c: ClaimInput) -> float:
    """Share of the loss paid under RCBAP coinsurance (1.0 when insured to value or the
    replacement cost is unknown)."""
    if c.form is not PolicyForm.RCBAP or not c.building_replacement_cost:
        return 1.0
    required = min(COINSURANCE_SHARE * c.building_replacement_cost, building_max(c.form, c.units))
    if required <= 0 or c.building_coverage >= required:
        return 1.0
    return c.building_coverage / required


def settle(c: ClaimInput) -> Settlement:
    s = Settlement()
    s.building = _coverage(
        s,
        "building",
        c.building_damage,
        c.building_deductible_code,
        c.building_coverage,
        building_max(c.form, c.units),
        Topic.COVERAGE_A,
        rcbap_proration(c),
        c.building_deductible,
    )
    s.contents = _coverage(
        s,
        "contents",
        c.contents_damage,
        c.contents_deductible_code,
        c.contents_coverage,
        contents_max(c.form),
        Topic.COVERAGE_B,
        dollars=c.contents_deductible,
    )
    if c.icc_claimed > 0:
        cap = icc_max(c.date_of_loss)
        s.icc = round(min(c.icc_claimed, cap), 2)
        s.steps.append(
            Step("icc", "ICC limit", Topic.COVERAGE_D, c.icc_claimed, s.icc, f"${cap:,}")
        )
    return s
