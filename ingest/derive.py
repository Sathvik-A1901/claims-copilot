"""Derived labels: governing policy form and claim outcome.

The OpenFEMA claims data has no policy-form or decision field, so both are derived.
The occupancy and condo code sets below are a first pass and MUST be checked against the
NfipClaims v3 data dictionary (https://www.fema.gov/openfema-data-page/nfip-redacted-claims-v3)
before the golden set is frozen. `python -m ingest.profile_codes` lists the codes present.
"""

from __future__ import annotations

from enum import StrEnum


class PolicyForm(StrEnum):
    DWELLING = "DWELLING"
    GENERAL_PROPERTY = "GENERAL_PROPERTY"
    RCBAP = "RCBAP"


class Outcome(StrEnum):
    PAID = "PAID"
    CLOSED_WITHOUT_PAYMENT = "CLOSED_WITHOUT_PAYMENT"


# Condominium association policies (Residential Condominium Building Association Policy).
RCBAP_CONDO_CODES = frozenset({"A", "H", "L"})
# Non-residential occupancies -> General Property Form.
NON_RESIDENTIAL_OCCUPANCY = frozenset({4, 6, 17, 18, 19})
# Residential, 5+ units, not a condo association -> General Property Form.
LARGE_RESIDENTIAL_OCCUPANCY = frozenset({3, 13, 15})


def policy_form(occupancy_type: int | None, condo_code: str | None) -> PolicyForm | None:
    if condo_code and condo_code.strip().upper() in RCBAP_CONDO_CODES:
        return PolicyForm.RCBAP
    if occupancy_type is None:
        return None
    if occupancy_type in NON_RESIDENTIAL_OCCUPANCY | LARGE_RESIDENTIAL_OCCUPANCY:
        return PolicyForm.GENERAL_PROPERTY
    return PolicyForm.DWELLING


def outcome(
    paid_building: float | None, paid_contents: float | None, paid_icc: float | None
) -> Outcome:
    total = (paid_building or 0) + (paid_contents or 0) + (paid_icc or 0)
    return Outcome.PAID if total > 0 else Outcome.CLOSED_WITHOUT_PAYMENT
