"""Typed fields for the three claim documents. The extractor fills these; the generator
renders them. Every value a document shows comes from one of these models, so extraction
ground truth is exact.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from ingest.derive import PolicyForm


class DeclarationsPage(BaseModel):
    policy_number: str
    insured_name: str
    property_address: str
    policy_form: PolicyForm
    policy_start: date
    policy_end: date
    building_coverage: int = Field(ge=0)
    contents_coverage: int = Field(ge=0)
    building_deductible: int = Field(ge=0)
    contents_deductible: int = Field(ge=0)
    flood_zone: str | None = None


class AdjusterReport(BaseModel):
    claim_number: str
    policy_number: str
    date_of_loss: date
    cause_of_loss: str
    water_depth_inches: int | None = None
    building_damage: int = Field(ge=0)
    contents_damage: int = Field(ge=0)


class ProofOfLoss(BaseModel):
    claim_number: str
    policy_number: str
    date_of_loss: date
    building_claimed: int = Field(ge=0)
    contents_claimed: int = Field(ge=0)
    signed_on: date


DOC_MODELS: dict[str, type[BaseModel]] = {
    "declarations": DeclarationsPage,
    "adjuster_report": AdjusterReport,
    "proof_of_loss": ProofOfLoss,
}
