"""Clause topics: stable names for clauses whose path changes between editions.

"Requirements in Case of Loss" is VII.J before October 2021 and VII.G after, and
VIII.* in the RCBAP. Labels are written as topics and resolved to a path for the
edition and form that governed each loss.
"""

from __future__ import annotations

import re
from enum import StrEnum

from corpus.editions import Edition
from ingest.derive import PolicyForm


class Topic(StrEnum):
    COVERAGE_A = "COVERAGE_A"
    COVERAGE_B = "COVERAGE_B"
    COVERAGE_C = "COVERAGE_C"
    COVERAGE_D = "COVERAGE_D"
    PROPERTY_NOT_INSURED = "PROPERTY_NOT_INSURED"
    EXCLUSIONS = "EXCLUSIONS"
    DEDUCTIBLES = "DEDUCTIBLES"
    COINSURANCE = "COINSURANCE"
    REQUIREMENTS_IN_CASE_OF_LOSS = "REQUIREMENTS_IN_CASE_OF_LOSS"
    LOSS_PAYMENT = "LOSS_PAYMENT"
    LOSS_SETTLEMENT = "LOSS_SETTLEMENT"
    CONTINUOUS_LAKE_FLOODING = "CONTINUOUS_LAKE_FLOODING"
    CONDITIONS_SUSPENDING = "CONDITIONS_SUSPENDING"
    DEFINITIONS = "DEFINITIONS"


TITLE_PATTERNS: dict[Topic, re.Pattern[str]] = {
    Topic.COVERAGE_A: re.compile(r"^Coverage A\b", re.I),
    Topic.COVERAGE_B: re.compile(r"^Coverage B\b", re.I),
    Topic.COVERAGE_C: re.compile(r"^Coverage C\b", re.I),
    Topic.COVERAGE_D: re.compile(r"^Coverage D\b", re.I),
    Topic.PROPERTY_NOT_INSURED: re.compile(r"^Property Not (Insured|Covered)", re.I),
    Topic.EXCLUSIONS: re.compile(r"^Exclusions", re.I),
    Topic.DEDUCTIBLES: re.compile(r"^Deductibles", re.I),
    Topic.COINSURANCE: re.compile(r"^Coinsurance", re.I),
    Topic.REQUIREMENTS_IN_CASE_OF_LOSS: re.compile(r"^Requirements in Case of Loss", re.I),
    Topic.LOSS_PAYMENT: re.compile(r"^Loss Payment", re.I),
    Topic.LOSS_SETTLEMENT: re.compile(r"^Loss Settlement", re.I),
    Topic.CONTINUOUS_LAKE_FLOODING: re.compile(r"^Continuous Lake Flood", re.I),
    Topic.CONDITIONS_SUSPENDING: re.compile(r"^Conditions Suspending", re.I),
    Topic.DEFINITIONS: re.compile(r"^Definitions", re.I),
}


def resolve(edition: Edition, form: PolicyForm, topic: Topic) -> str | None:
    pat = TITLE_PATTERNS[topic]
    for c in edition.for_form(form):
        if pat.search(c.title):
            return c.path
    return None


def topic_of(title: str) -> Topic | None:
    for t, pat in TITLE_PATTERNS.items():
        if pat.search(title):
            return t
    return None
