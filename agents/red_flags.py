"""Narrative red flags: things an adjuster's notes say that the numbers can't.

The rules engine settles from amounts, dates and the policy form. It cannot see that
the water came up through a floor drain, that the insured never returned a proof of
loss, or that the adjuster could not confirm the cause. Those claims look payable on
the numbers alone, so without the notes the graph paid them automatically.

This module reads the (sanitised) notes deterministically, without a model, and names
what it finds. The graph's gate uses the result to send a claim to a person; it never
changes a decision or an amount, so a false alarm costs a review, not a wrong payment.

The vocabulary follows the SFIP's own reasons for not paying (Article I "flood"
definition, Article IV property not insured, Article V exclusions, Article VII.J proof
of loss duties), written as an adjuster would describe them rather than as codes.

Three kinds of flag:
  exclusion    a cause or property the policy does not cover (sewer backup, seepage,
               wind, earth movement, a loss that began before the policy, ...)
  duties       the insured has not met a claim duty (no proof of loss, no response)
  uncertain    the adjuster says the cause, scope or coverage is unresolved

A mention the adjuster has already carved out ("old seepage staining ... excluded from
the estimate") is not a flag: the sentence says the excluded part is not being paid.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    EXCLUSION = "exclusion"
    DUTIES = "duties"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class RedFlag:
    kind: Kind
    topic: str
    phrase: str  # the text that matched, for the reviewer

    def __str__(self) -> str:
        return f"{self.topic} ({self.phrase!r})"


def _rx(*alternatives: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(alternatives) + r")", re.I)


# (kind, topic, pattern). Topics are what the reviewer sees.
_RULES: tuple[tuple[Kind, str, re.Pattern[str]], ...] = (
    (
        Kind.EXCLUSION,
        "sewer or drain backup",
        _rx(
            r"sewer\w*",
            r"sewage",
            r"backed up",
            r"back-?up",
            r"(?:floor|basement) drains?",
            r"came up through (?:the )?(?:toilets?|drains?)",
            r"sump pump",
        ),
    ),
    (
        Kind.EXCLUSION,
        "seepage or hydrostatic pressure",
        _rx(r"seep\w*", r"hydrostatic", r"saturated soil", r"through (?:the )?foundation"),
    ),
    (
        Kind.EXCLUSION,
        "water not from a flood",
        _rx(
            r"burst (?:pipe|supply|water)",
            r"supply line",
            r"plumbing (?:leak|failure)",
            r"water heater",
            r"roof leak",
            r"leak(?:ed|ing)? (?:through|from) the roof",
            r"through (?:the )?(?:damaged )?roof",
            r"wind-?driven rain",
            r"broken windows?",
        ),
    ),
    (Kind.EXCLUSION, "wind damage", _rx(r"high winds?", r"wind damage", r"damaged by wind")),
    (
        Kind.EXCLUSION,
        "no general condition of flooding",
        _rx(
            r"no (?:general )?(?:condition of )?flood(?:ing)?\b",
            r"no surface (?:water|flood\w*)",
            r"not (?:a )?flood as (?:the policy )?defin\w*",
            r"only (?:this|the insured'?s?) (?:property|home|building)",
            r"surrounding properties were dry",
            r"street did not flood",
            r"(?:did not|didn't) reach the (?:house|home|building)",
            r"no (?:flood|surface) water (?:entered|reached|involved)",
            r"no water entered",
            r"building was dry",
        ),
    ),
    (
        Kind.EXCLUSION,
        "earth movement or erosion",
        _rx(
            r"landslide",
            r"mud ?slide",
            r"slid onto",
            r"erosion",
            r"earth movement",
            r"sinkhole",
            r"undermined",
            r"shifted the foundation",
        ),
    ),  # fmt: skip
    (
        Kind.EXCLUSION,
        "fire, not flood",
        _rx(r"(?:a |by )?fire (?:that )?start\w*", r"caused by (?:a )?fire"),
    ),
    (
        Kind.EXCLUSION,
        "loss began before the policy",
        _rx(
            r"before the policy",
            r"prior to the policy",
            r"predates? the policy",
            r"pre-?existing (?:damage|condition)",
        ),
    ),
    (
        Kind.EXCLUSION,
        "property the policy does not cover",
        _rx(
            r"(?:landscaping|trees|shrubs|lawn)",
            r"seawall",
            r"bulkhead",
            r"(?:dock|boat pier|pier)\b",
            r"fence",
            r"debris from the yard",
            r"only (?:removal|debris)",
        ),
    ),
    (
        Kind.EXCLUSION,
        "no physical damage found",
        _rx(r"no (?:physical )?damage (?:to|was|could|found)", r"left no damage"),
    ),
    (
        Kind.DUTIES,
        "proof of loss or documentation missing",
        _rx(
            r"no (?:signed )?proof of loss",
            r"did not (?:return|submit|provide) (?:the )?(?:signed )?"
            r"(?:proof of loss|documentation)",
            r"(?:no|did not) (?:reply|respond|response)",
            r"failed to (?:respond|cooperate|provide)",
            r"file closed",
        ),
    ),
    (
        Kind.UNCERTAIN,
        "cause, scope or coverage unresolved",
        _rx(
            r"could not (?:confirm|verify|determine|establish)",
            r"unable to (?:confirm|verify|determine|establish)",
            r"(?:cause|origin) (?:is |was )?(?:unknown|unclear|undetermined)",
            r"disputes?",
            r"disputed",
            r"coverage (?:questions?|review|issues?|concerns?)",
            r"questions? remain",
            r"under investigation",
            r"(?:underwriting|coverage) review",
            r"inconsistent",
            r"suspicious",
        ),
    ),
)

# A sentence that says the flagged part is already left out of the payment.
_CARVED_OUT = _rx(
    r"excluded from (?:the )?(?:estimate|claim|payment|scope)",
    r"(?:was |were |is |are )?not included",
    r"not (?:part of|claimed|covered under) (?:this|the) (?:estimate|claim)",
    r"removed from (?:the )?estimate",
    r"handled under (?:a |the )?(?:separate|homeowners?|wind)",
)

_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n")


def red_flags(notes: str) -> list[RedFlag]:
    """Every red flag in the notes, at most one per topic, in rule order."""
    found: dict[str, RedFlag] = {}
    for sentence in _SENTENCES.split(notes or ""):
        if not sentence.strip() or _CARVED_OUT.search(sentence):
            continue
        for kind, topic, rx in _RULES:
            if topic in found:
                continue
            m = rx.search(sentence)
            if m:
                found[topic] = RedFlag(kind, topic, m.group(0))
    order = {t: i for i, (_, t, _) in enumerate(_RULES)}
    return sorted(found.values(), key=lambda f: order[f.topic])


def states_a_reason(flags: list[RedFlag]) -> bool:
    """True when the notes give a reason the policy would not pay."""
    return any(f.kind in (Kind.EXCLUSION, Kind.DUTIES) for f in flags)
