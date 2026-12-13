"""Policy & coverage agent: find the clauses that govern a claim, as of its date of loss.

Two stages:
  1. Retrieval (deterministic): one query per issue the claim raises, written in claim
     language, each searched in the governing form and edition only.
  2. Selection (LLM, optional): the model picks the governing clauses from the
     retrieved candidates and writes a cited rationale. Every citation is checked
     against the corpus; citations that do not exist are dropped and counted.

Claim facts are structured fields, never free text from documents, so nothing here
gives document-sourced text any authority over tools.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date

from corpus.citations import check
from corpus.editions import Edition
from corpus.search import ClauseSearch, Hit
from ingest.derive import PolicyForm
from llm.client import ChatClient

CLERICAL_CODES = frozenset({"98", "99"})  # error-delete claim, erroneous assignment


def decision_code(row: dict[str, object]) -> str | None:
    """The first non-payment reason that records a decision (building, then contents)."""
    for k in ("nonPaymentReasonBuilding", "nonPaymentReasonContents"):
        v = row.get(k)
        if v is not None and str(v).strip() and str(v).strip() not in CLERICAL_CODES:
            return str(v).strip()
    return None


@dataclass(frozen=True)
class ClaimFacts:
    claim_id: str
    form: PolicyForm
    date_of_loss: date
    building_damage: float = 0.0
    contents_damage: float = 0.0
    icc_paid: float = 0.0
    closed_without_payment: bool = False
    non_payment_issue: str | None = None  # plain-language reason, from the code table

    @classmethod
    def from_golden_row(
        cls, row: dict[str, object], reasons: dict[str, str] | None = None
    ) -> ClaimFacts:
        def num(k: str) -> float:
            v = row.get(k)
            return float(v) if isinstance(v, int | float) else 0.0

        reason_code = decision_code(row)
        reason = (reasons or {}).get(reason_code) if reason_code else None
        dol = row["dateOfLoss"]
        assert isinstance(dol, date)
        return cls(
            claim_id=str(row["id"]),
            form=PolicyForm(str(row["policy_form"])),
            date_of_loss=dol,
            building_damage=num("buildingDamageAmount"),
            contents_damage=num("contentsDamageAmount"),
            icc_paid=num("amountPaidOnIncreasedCostOfComplianceClaim"),
            closed_without_payment=row.get("outcome") == "CLOSED_WITHOUT_PAYMENT",
            non_payment_issue=reason,
        )


ISSUE_QUERIES = {
    "building": "flood water damaged the insured building structure walls floors foundation",
    "contents": "flood damaged personal property contents furniture belongings inside",
    "deductible": "deductible amount subtracted from the loss before payment",
    "settlement": "how the loss is valued replacement cost actual cash value settlement",
    "icc": "increased cost of compliance to elevate or floodproof after substantial damage",
    "condo": "condominium association building insured to value coinsurance penalty",
    "no_payment": "loss not paid because property not insured or excluded from coverage",
}


def issues(f: ClaimFacts) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if f.building_damage > 0:
        out += [
            ("building", ISSUE_QUERIES["building"]),
            ("deductible", ISSUE_QUERIES["deductible"]),
            ("settlement", ISSUE_QUERIES["settlement"]),
        ]
        if f.form is PolicyForm.RCBAP:
            out.append(("condo", ISSUE_QUERIES["condo"]))
    if f.contents_damage > 0:
        out.append(("contents", ISSUE_QUERIES["contents"]))
    if f.icc_paid > 0:
        out.append(("icc", ISSUE_QUERIES["icc"]))
    if f.closed_without_payment:
        out.append(("no_payment", f.non_payment_issue or ISSUE_QUERIES["no_payment"]))
    return out


@dataclass
class CoverageResult:
    claim_id: str
    edition_id: str | None
    retrieved: dict[str, list[Hit]]
    selected: list[str] = field(default_factory=list)
    rationale: str = ""
    invalid_citations: list[str] = field(default_factory=list)
    model: str | None = None

    def candidate_paths(self) -> list[str]:
        seen: list[str] = []
        for hits in self.retrieved.values():
            for h in hits:
                if h.clause.path not in seen:
                    seen.append(h.clause.path)
        return seen


SYSTEM = (
    "You are a flood insurance coverage analyst. You are given facts about a claim and "
    "candidate clauses from the Standard Flood Insurance Policy that was in force on the "
    "date of loss. Choose the clauses that govern this claim. Cite only clause paths from "
    "the candidate list. Do not compute amounts. Reply with JSON: "
    '{"clauses": ["III.A", ...], "rationale": "one short paragraph citing paths"}'
)


class CoverageAgent:
    def __init__(self, editions: list[Edition], llm: ChatClient | None = None, k: int = 5):
        self.editions = editions
        self.search = ClauseSearch(editions)
        self.llm = llm
        self.k = k

    def retrieve(self, f: ClaimFacts) -> CoverageResult:
        retrieved: dict[str, list[Hit]] = {}
        edition_id = None
        for issue, query in issues(f):
            hits = self.search.search(query, f.form, f.date_of_loss, k=self.k)
            retrieved[issue] = hits
            edition_id = edition_id or (hits[0].edition_id if hits else None)
        return CoverageResult(f.claim_id, edition_id, retrieved)

    def run(self, f: ClaimFacts) -> CoverageResult:
        result = self.retrieve(f)
        if self.llm is None or not result.retrieved:
            result.selected = result.candidate_paths()
            return result
        candidates = {
            h.clause.path: f"{h.clause.title}: {h.clause.text[:600]}"
            for hits in result.retrieved.values()
            for h in hits
        }
        user = json.dumps(
            {
                "claim": {
                    "policy_form": f.form.value,
                    "date_of_loss": f.date_of_loss.isoformat(),
                    "building_damage": f.building_damage,
                    "contents_damage": f.contents_damage,
                    "closed_without_payment": f.closed_without_payment,
                    "non_payment_reason": f.non_payment_issue,
                },
                "candidate_clauses": candidates,
            }
        )
        resp = self.llm.chat(SYSTEM, user, json_mode=True)
        result.model = resp.model
        try:
            data = json.loads(resp.text)
            cited = [str(p) for p in data.get("clauses", [])]
            result.rationale = str(data.get("rationale", ""))
        except (json.JSONDecodeError, AttributeError):
            cited = []
        checks = check(self.editions, f.form, f.date_of_loss, cited)
        result.selected = [c.path for c in checks if c.valid]
        result.invalid_citations = [c.path for c in checks if not c.valid]
        return result
