"""Typed state carried through the claim graph. Everything is JSON-friendly so the
Postgres checkpointer can store it and a restarted process can resume from it."""

from __future__ import annotations

from typing import Any, TypedDict


class DocResult(TypedDict):
    fields: dict[str, Any]
    min_confidence: float
    injection_suspected: bool
    used_ocr: bool
    notes: str
    errors: list[str]


class AdjudicationState(TypedDict):
    proposed: str
    decision: str
    amount: float
    vetoed: bool
    reasons: list[str]
    citations: list[str]
    rationale: str
    engine_total: float
    engine_limits: float


class ReviewState(TypedDict):
    reviewer: str
    decision: str
    amount: float
    note: str
    overrode: bool


class ClaimState(TypedDict, total=False):
    claim_id: str
    documents: dict[str, str]  # doc_type -> PDF path
    docs: dict[str, DocResult]
    facts: dict[str, Any]
    flags: list[str]
    adjudication: AdjudicationState
    review_reasons: list[str]
    review: ReviewState
    final: dict[str, Any]
