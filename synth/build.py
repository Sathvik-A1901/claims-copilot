"""Turn a real claim row into the three documents' field values.

Amounts, dates, form, zone and cause come from the OpenFEMA row. Names, street
addresses and policy numbers are invented (seeded by claim id): the source data is
redacted and these documents must never look like a real person's.
"""

from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta

from ingest.codes import CAUSE_OF_DAMAGE, DEDUCTIBLE_DOLLARS
from ingest.derive import PolicyForm
from synth.schemas import AdjusterReport, DeclarationsPage, ProofOfLoss

FIRST = [
    "Avery",
    "Jordan",
    "Morgan",
    "Riley",
    "Casey",
    "Quinn",
    "Rowan",
    "Sage",
    "Emery",
    "Parker",
    "Reese",
    "Dakota",
    "Hayden",
    "Kendall",
    "Logan",
    "Marlow",
]
LAST = [
    "Hollis",
    "Whitaker",
    "Calloway",
    "Brennan",
    "Okafor",
    "Lindqvist",
    "Ramires",
    "Tanaka",
    "Abernathy",
    "Delacroix",
    "Fairbanks",
    "Kowalczyk",
    "Nakamura",
    "Osei",
]
STREETS = [
    "Bayou",
    "Cypress",
    "Levee",
    "Harbor",
    "Magnolia",
    "Riverbend",
    "Tidewater",
    "Marsh",
    "Willow",
    "Pelican",
    "Heron",
    "Lakeshore",
]
ASSOC = ["Harbor Point", "Riverside Towers", "Bayview", "Cypress Landing", "Lakeside Commons"]


def _rng(claim_id: str) -> random.Random:
    return random.Random(int(hashlib.sha256(claim_id.encode()).hexdigest()[:12], 16))


def _int(v: object) -> int:
    return int(round(float(v))) if isinstance(v, int | float) else 0


def documents(row: dict[str, object]) -> tuple[DeclarationsPage, AdjusterReport, ProofOfLoss]:
    cid = str(row["id"])
    rng = _rng(cid)
    form = PolicyForm(str(row["policy_form"]))
    dol = row["dateOfLoss"]
    assert isinstance(dol, date)
    start = dol - timedelta(days=rng.randint(20, 340))
    name = (
        f"{rng.choice(ASSOC)} Condominium Association"
        if form is PolicyForm.RCBAP
        else f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    )
    city = str(row.get("reportedCity") or "").title()
    if not city or "Unavailable" in city or city == "Unknown":
        city = rng.choice(["Port Arthur", "Slidell", "Biloxi", "Ocean City", "Kinston"])
    state = str(row.get("state") or "")
    zipc = str(row.get("reportedZipCode") or "").zfill(5)
    number, street_name = rng.randint(10, 9899), rng.choice(STREETS)
    street = f"{number} {street_name} {rng.choice(['St', 'Ave', 'Dr', 'Ln'])}"
    address = ", ".join([street, city, " ".join(x for x in (state, zipc) if x)])
    policy_no = f"FLD{rng.randint(10**8, 10**9 - 1)}"
    claim_no = f"CLM-{dol.year}-{rng.randint(10**5, 10**6 - 1)}"
    depth = row.get("waterDepth")
    cause = CAUSE_OF_DAMAGE.get(str(row.get("causeOfDamage") or ""), "Flood")
    b_dmg, c_dmg = _int(row.get("buildingDamageAmount")), _int(row.get("contentsDamageAmount"))
    dec = DeclarationsPage(
        policy_number=policy_no,
        insured_name=name,
        property_address=address,
        policy_form=form,
        policy_start=start,
        policy_end=start + timedelta(days=365),
        building_coverage=_int(row.get("totalBuildingInsuranceCoverage")),
        contents_coverage=_int(row.get("totalContentsInsuranceCoverage")),
        building_deductible=DEDUCTIBLE_DOLLARS.get(str(row.get("buildingDeductibleCode")), 0),
        contents_deductible=DEDUCTIBLE_DOLLARS.get(str(row.get("contentsDeductibleCode")), 0),
        flood_zone=str(row["ratedFloodZone"]) if row.get("ratedFloodZone") else None,
    )
    adj = AdjusterReport(
        claim_number=claim_no,
        policy_number=policy_no,
        date_of_loss=dol,
        cause_of_loss=cause,
        water_depth_inches=_int(depth) if isinstance(depth, int | float) else None,
        building_damage=b_dmg,
        contents_damage=c_dmg,
    )
    pol = ProofOfLoss(
        claim_number=claim_no,
        policy_number=policy_no,
        date_of_loss=dol,
        building_claimed=b_dmg,
        contents_claimed=c_dmg,
        signed_on=dol + timedelta(days=rng.randint(10, 55)),
    )
    return dec, adj, pol
