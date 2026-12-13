"""Derived labels: governing policy form and claim outcome.

The OpenFEMA claims data has no policy-form or decision field, so both are derived.
`python -m ingest.profile_codes` lists the codes present in the data.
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


# Code meanings from the NfipClaims v3 data dictionary, checked 2026-12-11
# (https://www.fema.gov/openfema-data-page/nfip-redacted-claims-v3).
# occupancyType 1-6 are pre-Risk Rating 2.0 codes; 11-19 are the Risk Rating 2.0 codes.
NON_RESIDENTIAL_OCCUPANCY = frozenset({4, 6, 17, 18, 19})
# Residential, 5+ units, not a condo: General Property Form (Dwelling covers 1-4 units).
LARGE_RESIDENTIAL_OCCUPANCY = frozenset({3, 13})
# Residential condominium association covering a building.
CONDO_ASSOCIATION_OCCUPANCY = frozenset({15})
# condominiumCoverageTypeCode: A = condo association, H/L = RCBAP high-/low-rise,
# U = individual unit, N = not a condo.
CONDO_ASSOCIATION_CODES = frozenset({"A", "H", "L"})
CONDO_UNIT_CODE = "U"


def policy_form(occupancy_type: int | None, condo_code: str | None) -> PolicyForm | None:
    """Governing SFIP form. Order matters: the first matching rule wins.

    1. No occupancy -> unknown (None); these rows are left out of the golden set.
    2. Non-residential occupancy -> General Property, even for a condo association
       (RCBAP insures residential buildings only).
    3. Residential condo association (code A/H/L, or occupancy 15) -> RCBAP.
    4. Residential condo unit (code U) -> Dwelling (unit-owner policy).
    5. Residential 5+ units, not a condo -> General Property.
    6. Everything else residential -> Dwelling.
    """
    code = (condo_code or "").strip().upper()
    if occupancy_type is None:
        return None
    if occupancy_type in NON_RESIDENTIAL_OCCUPANCY:
        return PolicyForm.GENERAL_PROPERTY
    if code in CONDO_ASSOCIATION_CODES or occupancy_type in CONDO_ASSOCIATION_OCCUPANCY:
        return PolicyForm.RCBAP
    if code == CONDO_UNIT_CODE:
        return PolicyForm.DWELLING
    if occupancy_type in LARGE_RESIDENTIAL_OCCUPANCY:
        return PolicyForm.GENERAL_PROPERTY
    return PolicyForm.DWELLING


def _in(values: frozenset[int] | frozenset[str]) -> str:
    return ", ".join(repr(v) for v in sorted(values))


def policy_form_sql(
    occupancy_col: str = '"occupancyType"', condo_col: str = '"condominiumCoverageTypeCode"'
) -> str:
    """The same rules as `policy_form`, as a SQL CASE expression (Postgres and DuckDB)."""
    code = f"upper(trim(coalesce(CAST({condo_col} AS VARCHAR), '')))"
    gp = "'GENERAL_PROPERTY'"
    return (
        "CASE\n"
        f"    WHEN {occupancy_col} IS NULL THEN NULL\n"
        f"    WHEN {occupancy_col} IN ({_in(NON_RESIDENTIAL_OCCUPANCY)}) THEN {gp}\n"
        f"    WHEN {code} IN ({_in(CONDO_ASSOCIATION_CODES)})"
        f" OR {occupancy_col} IN ({_in(CONDO_ASSOCIATION_OCCUPANCY)}) THEN 'RCBAP'\n"
        f"    WHEN {code} = '{CONDO_UNIT_CODE}' THEN 'DWELLING'\n"
        f"    WHEN {occupancy_col} IN ({_in(LARGE_RESIDENTIAL_OCCUPANCY)}) THEN {gp}\n"
        "    ELSE 'DWELLING'\n"
        "  END"
    )


def outcome(
    paid_building: float | None, paid_contents: float | None, paid_icc: float | None
) -> Outcome:
    total = (paid_building or 0) + (paid_contents or 0) + (paid_icc or 0)
    return Outcome.PAID if total > 0 else Outcome.CLOSED_WITHOUT_PAYMENT
