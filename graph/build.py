"""The claim graph: extract -> check -> adjudicate -> gate -> (review) -> finalize.

  extract     read the three claim PDFs (text, OCR fallback), per-field confidence
  check       cross-document consistency; builds engine facts from the documents
  adjudicate  rules engine settles, the agent proposes, the engine can veto
  gate        straight through, or pause for a person, and say why
  review      interrupt(): the claim waits, checkpointed in Postgres, until a reviewer
              answers; a reviewer's choice that differs from the system's is written
              to evals as an override
  finalize    record the decision in the ledger under an idempotency key

State is checkpointed after every node under thread_id = "claim-<id>", so a claim paused
for review survives a restart and resumes where it stopped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import Checkpointer, interrupt

from agents.adjudication import AdjudicationAgent
from agents.extraction import extract
from agents.red_flags import Kind, red_flags, states_a_reason
from corpus.editions import Edition
from graph.ledger import Entry, Ledger, MemoryLedger, idempotency_key
from graph.overrides import OverrideSink
from graph.state import AdjudicationState, ClaimState, DocResult, ReviewState
from ingest.derive import PolicyForm
from llm.client import ChatClient
from rules.engine import ClaimInput
from rules.limits import building_max, contents_max

DOC_TYPES = ("declarations", "adjuster_report", "proof_of_loss")
MIN_CONFIDENCE = 0.8  # label 0.95, prose 0.85, missing 0 (agents/extraction.py)
# Raised from $100k on 2026-12-18: the narrative red flags catch every large claim that
# needed a person on golden v2, so below $200k the limit only paused correct payments.
AUTO_PAY_LIMIT = 200_000.0
CLAIM_TOLERANCE = 1.10  # proof of loss may claim up to 10% over the adjusted damage


@dataclass
class Deps:
    editions: list[Edition]
    llm: ChatClient | None = None
    ledger: Ledger = field(default_factory=MemoryLedger)
    overrides: OverrideSink | None = None
    auto_pay_limit: float = AUTO_PAY_LIMIT
    min_confidence: float = MIN_CONFIDENCE


def thread_config(claim_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": f"claim-{claim_id}"}}


def _plain(v: Any) -> Any:
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Enum):
        return v.value
    return v


def extract_node(state: ClaimState) -> dict[str, Any]:
    docs: dict[str, DocResult] = {}
    for doc_type in DOC_TYPES:
        path = state["documents"].get(doc_type)
        if path is None:
            docs[doc_type] = DocResult(
                fields={}, min_confidence=0.0, injection_suspected=False, used_ocr=False,
                notes="", errors=["document missing"],
            )  # fmt: skip
            continue
        ex = extract(doc_type, Path(path))
        ok = ex.model() is not None
        docs[doc_type] = DocResult(
            fields={k: _plain(v) for k, v in ex.fields.items()},
            min_confidence=ex.min_confidence,
            injection_suspected=ex.injection_suspected,
            used_ocr=ex.used_ocr,
            notes=ex.notes,
            errors=[] if ok else ex.errors[:1] or ["required field missing"],
        )
    return {"docs": docs}


def check_node(state: ClaimState) -> dict[str, Any]:
    d = {k: v["fields"] for k, v in state["docs"].items()}
    dec, adj, pol = d["declarations"], d["adjuster_report"], d["proof_of_loss"]
    flags: list[str] = [f"{k}: {v['errors'][0]}" for k, v in state["docs"].items() if v["errors"]]
    policies = {x.get("policy_number") for x in (dec, adj, pol)} - {None}
    if len(policies) > 1:
        flags.append("policy number differs across documents")
    if (
        adj.get("claim_number")
        and pol.get("claim_number")
        and adj["claim_number"] != pol["claim_number"]
    ):
        flags.append("claim number differs between adjuster report and proof of loss")
    if (
        adj.get("date_of_loss")
        and pol.get("date_of_loss")
        and adj["date_of_loss"] != pol["date_of_loss"]
    ):
        flags.append("date of loss differs between adjuster report and proof of loss")
    dol = adj.get("date_of_loss")
    start, end = dec.get("policy_start"), dec.get("policy_end")
    if dol and start and end and not start <= dol <= end:
        flags.append("date of loss outside the policy period")
    for side in ("building", "contents"):
        claimed, adjusted = pol.get(f"{side}_claimed") or 0, adj.get(f"{side}_damage") or 0
        if claimed > adjusted * CLAIM_TOLERANCE and claimed - adjusted > 500:
            flags.append(f"{side} claimed exceeds adjusted damage by more than 10%")
    facts: dict[str, Any] = {}
    if dec.get("policy_form") and dol:
        facts = {
            "form": dec["policy_form"],
            "date_of_loss": dol,
            "building_damage": float(adj.get("building_damage") or 0),
            "contents_damage": float(adj.get("contents_damage") or 0),
            "building_coverage": float(dec.get("building_coverage") or 0),
            "contents_coverage": float(dec.get("contents_coverage") or 0),
            "building_deductible": dec.get("building_deductible"),
            "contents_deductible": dec.get("contents_deductible"),
            "insured_name": dec.get("insured_name") or "",
        }
    else:
        flags.append("cannot settle: policy form or date of loss missing")
    return {"flags": flags, "facts": facts}


def claim_input(facts: dict[str, Any]) -> ClaimInput:
    return ClaimInput(
        form=PolicyForm(facts["form"]),
        date_of_loss=date.fromisoformat(facts["date_of_loss"]),
        building_damage=facts["building_damage"],
        contents_damage=facts["contents_damage"],
        building_coverage=facts["building_coverage"],
        contents_coverage=facts["contents_coverage"],
        building_deductible=facts["building_deductible"],
        contents_deductible=facts["contents_deductible"],
    )


def narrative_reasons(state: ClaimState) -> list[str]:
    """Review reasons from the adjuster's notes (agents/red_flags.py).

    - The system would pay, but the notes name a reason the policy may not.
    - The notes say the cause, scope or coverage is unresolved, whatever the decision:
      an open question should not close automatically in either direction.
    - The system would deny on a $0 estimate and the notes give no reason: a claim
      someone reported needs a stated cause before it is closed with nothing paid.
    """
    a = state["adjudication"]
    flags = red_flags(state["docs"]["adjuster_report"]["notes"])
    why: list[str] = []
    against = [f for f in flags if f.kind is not Kind.UNCERTAIN]
    if a["decision"] == "PAY" and against:
        why.append("adjuster notes contradict the payment: " + "; ".join(map(str, against)))
    unresolved = [f for f in flags if f.kind is Kind.UNCERTAIN]
    if unresolved:
        why.append("adjuster notes leave the claim unresolved: " + "; ".join(map(str, unresolved)))
    facts = state.get("facts") or {}
    estimate = float(facts.get("building_damage", 0)) + float(facts.get("contents_damage", 0))
    if a["decision"] == "DENY" and facts and estimate == 0 and not states_a_reason(flags):
        why.append("denial on a $0 estimate with no reason in the adjuster notes")
    return why


def make_graph(deps: Deps, checkpointer: Checkpointer = None) -> Any:
    agent = AdjudicationAgent(deps.editions, deps.llm)

    def adjudicate_node(state: ClaimState) -> dict[str, Any]:
        facts = state["facts"]
        if not facts:
            return {
                "adjudication": AdjudicationState(
                    proposed="REFER",
                    decision="REFER",
                    amount=0.0,
                    vetoed=False,
                    reasons=["documents incomplete"],
                    citations=[],
                    rationale="",
                    engine_total=0.0,
                    engine_limits=0.0,
                )  # fmt: skip
            }
        c = claim_input(facts)
        notes = state["docs"]["adjuster_report"]["notes"]
        a = agent.run(state["claim_id"], c, notes, names=[facts["insured_name"]])
        limits = min(c.building_coverage, building_max(c.form)) + min(
            c.contents_coverage, contents_max(c.form)
        )
        return {
            "adjudication": AdjudicationState(
                proposed=a.proposed.value,
                decision=a.ruling.decision.value,
                amount=a.ruling.amount,
                vetoed=a.ruling.vetoed,
                reasons=list(a.ruling.reasons) + a.settlement.review_reasons,
                citations=a.citations,
                rationale=a.rationale,
                engine_total=a.settlement.total,
                engine_limits=limits,
            )
        }

    def gate_node(state: ClaimState) -> dict[str, Any]:
        a, why = state["adjudication"], list(state.get("flags", []))
        if any(d["injection_suspected"] for d in state["docs"].values()):
            why.append("possible prompt injection in a document")
        low = [k for k, d in state["docs"].items() if d["min_confidence"] < deps.min_confidence]
        if low:
            why.append(f"low extraction confidence: {', '.join(low)}")
        if a["decision"] == "REFER":
            why.append("adjudication referred: " + "; ".join(a["reasons"] or ["no reason given"]))
        elif a["vetoed"]:
            why.append("engine vetoed the agent's proposal")
        if a["decision"] == "PAY" and a["amount"] > deps.auto_pay_limit:
            why.append(f"payment above the ${deps.auto_pay_limit:,.0f} auto-pay limit")
        why += narrative_reasons(state)
        return {"review_reasons": why}

    def route(state: ClaimState) -> str:
        return "review" if state["review_reasons"] else "finalize"

    def review_node(state: ClaimState) -> dict[str, Any]:
        a = state["adjudication"]
        answer = interrupt(
            {
                "claim_id": state["claim_id"],
                "reasons": state["review_reasons"],
                "system_decision": a["decision"],
                "system_amount": a["amount"],
                "engine_total": a["engine_total"],
                "citations": a["citations"],
                "rationale": a["rationale"],
            }
        )
        decision = str(answer.get("decision", "")).upper()
        if decision not in ("PAY", "DENY"):
            raise ValueError("reviewer decision must be PAY or DENY")
        amount = float(answer.get("amount", a["engine_total"] if decision == "PAY" else 0.0))
        amount = 0.0 if decision == "DENY" else min(max(amount, 0.0), a["engine_limits"])
        overrode = decision != a["decision"] or abs(amount - a["amount"]) > 1.0
        review = ReviewState(
            reviewer=str(answer.get("reviewer", "unknown")),
            decision=decision,
            amount=round(amount, 2),
            note=str(answer.get("note", "")),
            overrode=overrode,
        )
        if deps.overrides is not None:
            deps.overrides.write(
                {
                    "claim_id": state["claim_id"],
                    "reasons": state["review_reasons"],
                    "system": {k: a[k] for k in ("proposed", "decision", "amount")},
                    "review": dict(review),
                }
            )
        return {"review": review}

    def finalize_node(state: ClaimState) -> dict[str, Any]:
        r = state.get("review")
        decision = r["decision"] if r else state["adjudication"]["decision"]
        amount = r["amount"] if r else state["adjudication"]["amount"]
        key = idempotency_key(state["claim_id"], decision, amount)
        new = deps.ledger.record(Entry(key, state["claim_id"], decision, amount))
        return {
            "final": {
                "decision": decision,
                "amount": amount,
                "by": r["reviewer"] if r else "auto",
                "idempotency_key": key,
                "recorded": new,
            }
        }

    g = StateGraph(ClaimState)
    g.add_node("extract", extract_node)
    g.add_node("check", check_node)
    g.add_node("adjudicate", adjudicate_node)
    g.add_node("gate", gate_node)
    g.add_node("review", review_node)
    g.add_node("finalize", finalize_node)
    g.add_edge(START, "extract")
    g.add_edge("extract", "check")
    g.add_edge("check", "adjudicate")
    g.add_edge("adjudicate", "gate")
    g.add_conditional_edges("gate", route, ["review", "finalize"])
    g.add_edge("review", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)
