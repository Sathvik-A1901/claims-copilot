"""Program limits and deductible codes. Every number here has a source.

Statutory maximums (42 U.S.C. 4013(b), unchanged across the corpus, 2001 on):
  Dwelling form: building $250,000, contents $100,000.
  General Property form: building $500,000, contents $500,000.
  RCBAP: building $250,000 times the number of units; association contents $100,000.
ICC (SFIP Coverage D): $20,000 for losses before 2003-05-01, $30,000 from then on
  (FEMA bulletin W-03010). ICC carries no deductible.
RCBAP coinsurance (SFIP App. A(3), Coinsurance): the building must be insured to the
  lesser of 80% of replacement cost or the maximum available, or the loss is prorated.
"""

from __future__ import annotations

from datetime import date

from ingest.codes import DEDUCTIBLE_DOLLARS
from ingest.derive import PolicyForm

BUILDING_MAX = {
    PolicyForm.DWELLING: 250_000,
    PolicyForm.GENERAL_PROPERTY: 500_000,
    PolicyForm.RCBAP: 250_000,  # per unit
}
CONTENTS_MAX = {
    PolicyForm.DWELLING: 100_000,
    PolicyForm.GENERAL_PROPERTY: 500_000,
    PolicyForm.RCBAP: 100_000,
}
ICC_RAISED_ON = date(2003, 5, 1)
COINSURANCE_SHARE = 0.80


def building_max(form: PolicyForm, units: int = 1) -> int:
    return BUILDING_MAX[form] * (max(units, 1) if form is PolicyForm.RCBAP else 1)


def contents_max(form: PolicyForm) -> int:
    return CONTENTS_MAX[form]


def icc_max(loss: date) -> int:
    return 30_000 if loss >= ICC_RAISED_ON else 20_000


def deductible(code: str | None) -> int | None:
    """Dollar deductible for a deductible code, or None if the code is blank or unknown."""
    return DEDUCTIBLE_DOLLARS.get(str(code).strip()) if code is not None else None
