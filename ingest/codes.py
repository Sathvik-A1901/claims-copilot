"""Code tables from the NfipClaims v3 data dictionary (copied 2026-12-13).
Source: https://www.fema.gov/openfema-data-page/nfip-redacted-claims-v3
"""

from __future__ import annotations

# buildingDeductibleCode and contentsDeductibleCode share this table. H is used only in
# Group Flood Insurance Policies.
DEDUCTIBLE_DOLLARS: dict[str, int] = {
    "0": 500, "1": 1_000, "2": 2_000, "3": 3_000, "4": 4_000, "5": 5_000, "9": 750,
    "A": 10_000, "B": 15_000, "C": 20_000, "D": 25_000, "E": 50_000,
    "F": 1_250, "G": 1_500, "H": 200,
}  # fmt: skip

CAUSE_OF_DAMAGE: dict[str, str] = {
    "0": "Other causes",
    "1": "Tidal water overflow",
    "2": "Stream, river, or lake overflow",
    "3": "Alluvial fan overflow",
    "4": "Accumulation of rainfall or snowmelt",
    "7": "Erosion-demolition",
    "8": "Erosion-removal",
    "9": "Earth movement, landslide, land subsidence, sinkholes, etc.",
    "A": "Closed basin lake",
    # B, C and D describe claim handling, not the cause; the cause is unknown for them.
    "B": "Expedited claim handling process without site inspection",
    "C": "Expedited claim handling process follow-up site inspection",
    "D": "Expedited claim handling process by Adjusting Process Pilot Program",
}
HANDLING_ONLY_CAUSE_CODES = frozenset({"B", "C", "D"})
