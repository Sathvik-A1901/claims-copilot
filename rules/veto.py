"""The engine's veto over an agent's proposal.

An agent proposes PAY, DENY or REFER with an amount. The engine's settlement is
final on the money. It overrides an amount that differs, refuses PAY when the policy
pays nothing, and turns DENY into REFER when the policy would pay, since denying a
payable loss needs a reason the facts don't show (a person decides).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from rules.engine import Settlement


class Decision(StrEnum):
    PAY = "PAY"
    DENY = "DENY"
    REFER = "REFER"


AMOUNT_TOLERANCE = 1.0  # dollars


@dataclass(frozen=True)
class Ruling:
    decision: Decision
    amount: float
    vetoed: bool
    reasons: tuple[str, ...]


def review(proposed: Decision, proposed_amount: float, s: Settlement) -> Ruling:
    reasons: list[str] = []
    decision, vetoed = proposed, False
    if proposed is Decision.PAY and not s.pays:
        decision, vetoed = Decision.DENY, True
        reasons.append("engine computes $0 payable (below deductible or no covered loss)")
    elif proposed is Decision.DENY and s.pays:
        decision, vetoed = Decision.REFER, True
        reasons.append(f"engine computes ${s.total:,.2f} payable; denial needs human review")
    if s.review_reasons and decision is Decision.PAY:
        decision, vetoed = Decision.REFER, True
        reasons += s.review_reasons
    amount = s.total if decision is Decision.PAY else 0.0
    if decision is Decision.PAY and abs(proposed_amount - s.total) > AMOUNT_TOLERANCE:
        vetoed = True
        reasons.append(f"amount set to engine's ${s.total:,.2f} (proposed ${proposed_amount:,.2f})")
    return Ruling(decision, round(amount, 2), vetoed, tuple(reasons))
