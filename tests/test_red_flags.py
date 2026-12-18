"""Narrative red flags. The phrasings here are deliberately NOT the synth templates
(synth/narratives.py): they are written the way a different adjuster might say the
same thing, so these tests check the detector generalises beyond the golden notes."""

import pytest

from agents.red_flags import Kind, red_flags, states_a_reason


@pytest.mark.parametrize(
    ("notes", "topic"),
    [
        ("Basement flooded when the city sewer surcharged during the storm.", "sewer"),
        ("Insured's sump pump failed and the basement took on water.", "sewer"),
        ("Groundwater seeped in along the slab joint for a week.", "seepage"),
        ("Hydrostatic uplift heaved the basement floor.", "seepage"),
        ("A water heater in the utility room ruptured overnight.", "not from a flood"),
        ("Rain leaked through the roof after shingles blew off.", "not from a flood"),
        ("Tree limbs and high wind tore the siding off.", "wind damage"),
        ("Neighbors reported no flooding; the street stayed clear.", "no general"),
        ("Coastal erosion has been eating the lot for years.", "erosion"),
        ("Water marks pre-existing damage from the 2008 storm.", "before the policy"),
        ("Claim is for the boat dock and the fence only.", "does not cover"),
        ("Insured failed to respond to three letters.", "proof of loss"),
        ("We were unable to determine where the water came from.", "unresolved"),
        ("The contractor's estimate is inconsistent with photos.", "unresolved"),
    ],
)
def test_paraphrased_reasons_are_flagged(notes: str, topic: str) -> None:
    assert any(topic in f.topic for f in red_flags(notes)), red_flags(notes)


@pytest.mark.parametrize(
    "notes",
    [
        "River overtopped its banks and flooded the whole block. Mud line at 30 inches.",
        "Storm surge pushed water into every home on the street; drywall cut at four feet.",
        "Floodwater stood in the living areas for two days. Damage consistent with flooding.",
        # carve-outs: the adjuster already left the excluded part out of the estimate
        "General flood confirmed. Wind damage to the porch roof is not included.",
        "Flood loss to the first floor. Earlier seepage stains were excluded from the estimate.",
        "Area flooding confirmed. The fence was removed from the estimate.",
    ],
)
def test_covered_flood_narratives_raise_nothing(notes: str) -> None:
    assert red_flags(notes) == []


def test_one_flag_per_topic_and_reason_kinds() -> None:
    flags = red_flags(
        "Sewage backed up through the floor drain. The sewer main was blocked. "
        "Insured disputes the adjuster's scope."
    )
    assert [f.topic for f in flags] == [
        "sewer or drain backup",
        "cause, scope or coverage unresolved",
    ]
    assert states_a_reason(flags)
    assert not states_a_reason([f for f in flags if f.kind is Kind.UNCERTAIN])
    assert red_flags("") == []
