"""Adjuster notes for synthetic adjuster reports.

The claims data records why an unpaid claim was closed only as a code
(nonPaymentReasonBuilding/Contents). A real adjuster report states what the adjuster
saw. These templates write that observation in plain words, a few phrasings per code,
so the adjudication model has to read evidence rather than a code. Notes never state
the code, an amount or a date, so they don't leak the outcome label or confuse field
extraction.

Labels, used only for scoring:
  covered           paid claim; a general flood caused direct physical loss
  below_deductible  code 01; the engine already explains the outcome
  excluded          a stated reason the policy does not pay
  unclear           code 97 ("Other"): the real reason is unknown, so the notes are
                    ambiguous; DENY or REFER both count as reasonable
"""

from __future__ import annotations

import random

from agents.coverage import decision_code

COVERED = [
    "Inspected the risk after the area-wide flood event. Water entered the building from "
    "outside and stood for several hours; a high-water line is visible on interior walls. "
    "Damage to flooring, drywall and lower cabinets is consistent with general flooding.",
    "Neighboring properties on the same street also flooded. Floodwater came in under "
    "the doors and left mud and debris throughout the lower level. Direct physical loss "
    "by flood confirmed.",
    "Surface water from the overflowing creek covered the lot and entered the structure. "
    "Insulation and wallboard below the waterline were saturated and removed.",
]
COVERED_DISTRACTORS = [
    " Some old seepage staining was noted in one corner and excluded from the estimate.",
    " The insured also reported wind damage to shingles; that portion was not included.",
    "",
    "",
]

BY_CODE: dict[str, list[str]] = {
    "01": [
        "Light water entry at the threshold during the regional flood. Damage limited to "
        "baseboards and a small area of carpet.",
        "Flood water reached the garage slab only; minor cleanup of the lower wall.",
    ],
    "02": [
        "Water entered through cracks in the foundation wall from saturated soil. No "
        "general condition of flooding in the area at the time.",
        "Moisture seeped through the basement floor slab over several days; the "
        "surrounding properties were dry.",
    ],
    "03": [
        "Sewage backed up through the floor drain. The street did not flood and there "
        "was no general condition of flooding nearby.",
        "Water came up through the toilets and drains after the municipal sewer "
        "surcharged; no surface water reached the building.",
    ],
    "04": ["Loss is limited to landscaping, trees and shrubs on the lot; the building was dry."],
    "05": ["Damage is to the seawall and bulkhead only; no water entered the building."],
    "06": [
        "Water came from a burst supply line inside the home; there was no flood in the "
        "area as the policy defines it.",
        "Only this property had water. Heavy rain ponded against one wall, but no two "
        "acres or two properties were inundated.",
        "Roof leak during the storm let rain into the upper floor. No surface flooding.",
    ],
    "07": ["Flooding in this area began before the policy took effect."],
    "08": [
        "The insured did not return the signed proof of loss or respond to requests for "
        "documentation after repeated contact.",
        "Claim file closed: no proof of loss received within the required time and no "
        "reply to follow-up letters.",
    ],
    "09": [
        "Only removal of flood-borne debris from the yard was claimed; no damage to the building."
    ],
    "10": ["Damage was caused by a fire that started in the kitchen, not by flood water."],
    "11": ["Only the fence along the property line was damaged."],
    "12": [
        "Hydrostatic pressure from saturated soil cracked the basement wall; no surface "
        "flood water entered."
    ],
    "13": ["A clogged storm drain on the lot caused water to collect against the foundation."],
    "14": ["Damage is to the dock and boat pier only."],
    "15": ["The damage observed predates the policy; photos from the purchase show it."],
    "16": [
        "Damage is to the roof and siding from high winds. The interior water damage came "
        "through the damaged roof, not from rising water.",
        "Wind-driven rain entered through broken windows; floodwater did not reach the house.",
    ],
    "17": ["Erosion from wave action undermined the slab gradually over months."],
    "18": ["A landslide behind the house shifted the foundation; no flood water involved."],
    "19": ["Mud slid onto the property from the hillside without flood conditions."],
    "20": [
        "On inspection no physical damage to the building or contents from flood water "
        "could be found.",
        "Water reached the crawlspace briefly but left no damage to insured property.",
    ],
}
UNCLEAR = [
    "Coverage questions remain after inspection; see claim file correspondence.",
    "Adjuster could not confirm the cause and extent of the reported loss with the "
    "documentation provided.",
    "Insured disputes the scope; underwriting and coverage review requested.",
]


def notes(row: dict[str, object], rng: random.Random) -> tuple[str, str]:
    """(notes text, scoring label) for a golden claim row."""
    if row.get("outcome") == "PAID":
        return rng.choice(COVERED) + rng.choice(COVERED_DISTRACTORS), "covered"
    code = decision_code(row)
    if code == "01":
        return rng.choice(BY_CODE["01"]), "below_deductible"
    if code in BY_CODE:
        return rng.choice(BY_CODE[code]), "excluded"
    return rng.choice(UNCLEAR), "unclear"
