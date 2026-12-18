"""What the review UI tells an adjuster about a paused claim.

The gate (graph/build.py) hands the reviewer a list of reasons as sentences. This module
turns them into something to act on: what kind of reason it is and how serious, what
the notes said that set it off, and what to check before deciding. It also rebuilds the
engine's arithmetic and pulls the policy text the decision rests on, so the claim page
can show evidence and policy side by side.

Nothing here changes a decision: it only reads the claim's state.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from markupsafe import Markup, escape

from agents.red_flags import red_flags
from corpus.editions import Edition, edition_on
from corpus.topics import Topic, resolve
from ingest.derive import PolicyForm
from rules.engine import settle


@dataclass(frozen=True)
class Kind:
    key: str
    label: str  # short tag shown in the queue
    blurb: str  # one line under the tile
    severity: str  # high | medium | low | info
    rank: int  # lower is more serious; the queue sorts on it


KINDS: tuple[Kind, ...] = (
    Kind(
        "injection",
        "Possible prompt injection",
        "A document may try to steer the model",
        "high",
        0,
    ),
    Kind(
        "contradicts",
        "Notes contradict payment",
        "System pays, notes name a reason not to",
        "high",
        1,
    ),
    Kind(
        "zero_deny",
        "Denial with no reason",
        "$0 estimate, notes give no cause",
        "medium",
        2,
    ),
    Kind(
        "unresolved",
        "Notes leave it unresolved",
        "Cause, scope or coverage still open",
        "medium",
        3,
    ),
    Kind(
        "documents",
        "Documents disagree",
        "Claimed vs adjusted, dates or claim numbers",
        "medium",
        4,
    ),
    Kind("referred", "Adjudication referred", "The system could not decide", "medium", 5),
    Kind("vetoed", "Engine vetoed the model", "Model and rules disagreed", "medium", 6),
    Kind("low_confidence", "Low extraction confidence", "A document read poorly", "low", 7),
    Kind("over_limit", "Over auto-pay limit", "Payable, needs a sign-off", "info", 8),
    Kind("other", "Other", "Any other reason", "info", 9),
)
BY_KEY = {k.key: k for k in KINDS}

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("injection", re.compile(r"prompt injection", re.I)),
    ("contradicts", re.compile(r"^adjuster notes contradict the payment:\s*", re.I)),
    ("unresolved", re.compile(r"^adjuster notes leave the claim unresolved:\s*", re.I)),
    ("zero_deny", re.compile(r"^denial on a \$0 estimate", re.I)),
    ("referred", re.compile(r"^adjudication referred:\s*", re.I)),
    (
        "documents",
        re.compile(r"claimed exceeds adjusted|differs between|outside the policy period", re.I),
    ),
    ("vetoed", re.compile(r"engine vetoed", re.I)),
    ("low_confidence", re.compile(r"^low extraction confidence:\s*", re.I)),
    ("over_limit", re.compile(r"auto-pay limit", re.I)),
)

# "topic ('phrase')" as agents/red_flags.RedFlag.__str__ writes it.
_FLAG = re.compile(r"(?P<topic>[^;(]+?) \((?P<q>['\"])(?P<phrase>.*?)(?P=q)\)")


@dataclass(frozen=True)
class Guide:
    meaning: str  # why the policy cares
    check: str  # what the reviewer should confirm
    topic: Topic | None  # where in the policy to look


# Keyed by the red-flag topics in agents/red_flags.py.
FLAG_GUIDES: dict[str, Guide] = {
    "sewer or drain backup": Guide(
        "Backup from a sewer or drain is excluded unless a flood caused it.",
        "Was there a general flood in the area, or only water from the drains?",
        Topic.EXCLUSIONS,
    ),
    "seepage or hydrostatic pressure": Guide(
        "Seepage and hydrostatic pressure are excluded unless a flood caused them.",
        "Did flood water stand against the building, or did water seep in on its own?",
        Topic.EXCLUSIONS,
    ),
    "water not from a flood": Guide(
        "Rain, plumbing and roof leaks are not a flood under the policy definition.",
        "Did surface water enter the building, or only water from above or inside?",
        Topic.DEFINITIONS,
    ),
    "wind damage": Guide(
        "Wind damage belongs to a wind or homeowners policy, not flood.",
        "Separate the flood damage from the wind damage in the estimate.",
        Topic.EXCLUSIONS,
    ),
    "no general condition of flooding": Guide(
        "A flood needs two or more acres, or two or more properties, inundated.",
        "Is there a record of surrounding inundation on the date of loss?",
        Topic.DEFINITIONS,
    ),
    "earth movement or erosion": Guide(
        "Earth movement is excluded, except some flood-caused collapse or mudflow.",
        "Was the movement caused by flood water, or by soil on its own?",
        Topic.EXCLUSIONS,
    ),
    "fire, not flood": Guide(
        "Fire is not a flood peril.",
        "Was any of the damage from flood water?",
        Topic.EXCLUSIONS,
    ),
    "loss began before the policy": Guide(
        "A flood already under way when the policy started is excluded.",
        "Compare the policy's effective date with when the flooding began.",
        Topic.EXCLUSIONS,
    ),
    "property the policy does not cover": Guide(
        "Landscaping, docks, seawalls, fences and similar items are not insured.",
        "Remove the property the policy does not cover from the amount.",
        Topic.PROPERTY_NOT_INSURED,
    ),
    "no physical damage found": Guide(
        "The policy pays for direct physical loss by flood.",
        "Is there documented physical damage behind the amount?",
        None,
    ),
    "proof of loss or documentation missing": Guide(
        "The insured must send a signed proof of loss within the deadline.",
        "Is a signed proof of loss in the file? If not, the claim cannot be paid as is.",
        Topic.REQUIREMENTS_IN_CASE_OF_LOSS,
    ),
    "cause, scope or coverage unresolved": Guide(
        "The adjuster has an open question the system cannot settle.",
        "Read the notes and decide whether the open question changes the amount.",
        None,
    ),
}

KIND_CHECKS: dict[str, str] = {
    "injection": "Open the documents and look for text addressed to an AI or asking "
    "for a decision. Decide from the figures and notes, not from that text.",
    "zero_deny": "Find a stated cause before closing with nothing paid.",
    "documents": "Compare the proof of loss with the adjuster report. The engine pays "
    "adjusted damage, not the amount claimed.",
    "referred": "The system gave no decision. Decide from the evidence below.",
    "vetoed": "The model proposed one thing and the rules another. The rules' "
    "decision is shown; check the notes for what the model saw.",
    "low_confidence": "Compare the extracted figures with the documents before relying on them.",
    "over_limit": "Routine sign-off: confirm the engine's arithmetic and the damage figures.",
}


@dataclass
class Reason:
    kind: Kind
    text: str  # the gate's sentence, as written
    flags: list[dict[str, Any]] = field(default_factory=list)  # topic, phrase, guide
    check: str = ""

    @property
    def phrases(self) -> list[str]:
        return [f["phrase"] for f in self.flags]


def classify(reason: str) -> Reason:
    for key, rx in _PATTERNS:
        m = rx.search(reason)
        if not m:
            continue
        kind = BY_KEY[key]
        flags = []
        if key in ("contradicts", "unresolved"):
            for f in _FLAG.finditer(reason[m.end() :]):
                topic = f["topic"].strip()
                flags.append(
                    {"topic": topic, "phrase": f["phrase"], "guide": FLAG_GUIDES.get(topic)}
                )
        return Reason(kind, reason, flags, KIND_CHECKS.get(key, ""))
    return Reason(BY_KEY["other"], reason)


def triage(reasons: list[str]) -> list[Reason]:
    """Reasons, most serious first."""
    return sorted((classify(r) for r in reasons), key=lambda r: r.kind.rank)


def risk(reasons: list[str]) -> int:
    return min((classify(r).kind.rank for r in reasons), default=len(KINDS))


def highlight(notes: str) -> Markup:
    """The notes, escaped, with each red-flag phrase wrapped in <mark>."""
    phrases = sorted({f.phrase for f in red_flags(notes)}, key=len, reverse=True)
    if not phrases:
        return escape(notes)
    rx = re.compile("|".join(re.escape(p) for p in phrases))
    out, last = [], 0
    for m in rx.finditer(notes):
        out.append(escape(notes[last : m.start()]))
        out.append(Markup("<mark>{}</mark>").format(m.group(0)))
        last = m.end()
    out.append(escape(notes[last:]))
    return Markup("").join(out)


def _claim_input(facts: dict[str, Any]) -> Any:
    from graph.build import claim_input  # graph.build imports a lot; keep it lazy

    return claim_input(facts)


def engine_steps(facts: dict[str, Any], editions: list[Edition]) -> list[dict[str, Any]]:
    """The engine's arithmetic for this claim, step by step, with the clause each step
    rests on. Recomputed from the stored facts: the engine is deterministic."""
    try:
        c = _claim_input(facts)
    except (KeyError, ValueError, TypeError):
        return []
    s = settle(c)
    ed = edition_on(editions, c.date_of_loss)
    out = []
    for st in s.steps:
        out.append(
            {
                "coverage": st.coverage,
                "rule": st.rule,
                "note": st.note,
                "after": st.after,
                "delta": st.after - st.before if st.before else None,
                "clause": resolve(ed, c.form, st.topic) if ed else None,
            }
        )
    return out


def _excerpt(text: str, topic: Topic | None, limit: int = 420) -> str:
    start = 0
    if topic is Topic.DEFINITIONS:
        m = re.search(r"[“\"]?Flood[”\"]?,? (?:means|as used)", text)
        if m:
            start = m.start()
    snippet = text[start : start + limit]
    return snippet + ("…" if start + limit < len(text) else "")


def policy_clauses(
    facts: dict[str, Any], citations: list[str], reasons: list[Reason], editions: list[Edition]
) -> tuple[str | None, list[dict[str, Any]]]:
    """The edition in force on the date of loss, and the clauses to read: the ones a red
    flag points at first, then the ones the engine cited."""
    try:
        form = PolicyForm(facts["form"])
        loss = date.fromisoformat(str(facts["date_of_loss"]))
    except (KeyError, ValueError):
        return None, []
    ed = edition_on(editions, loss)
    if ed is None:
        return None, []
    by_path = {c.path: c for c in ed.for_form(form)}
    wanted: dict[str, dict[str, Any]] = {}
    for r in reasons:
        for f in r.flags:
            g = f["guide"]
            path = resolve(ed, form, g.topic) if g and g.topic else None
            if path and path in by_path:
                entry = wanted.setdefault(path, {"why": "flag", "topic": g.topic, "flags": []})
                entry["flags"].append(f["topic"])
    for p in citations:
        if p in by_path:
            wanted.setdefault(p, {"why": "cited", "topic": None, "flags": []})
    out = []
    for path, w in wanted.items():
        c = by_path[path]
        out.append(
            {
                "path": path,
                "title": c.title,
                "citation": c.citation,
                "excerpt": _excerpt(c.text, w["topic"]),
                "full": c.text,
                "why": w["why"],
                "flags": w["flags"],
            }
        )
    return ed.edition_id, out
