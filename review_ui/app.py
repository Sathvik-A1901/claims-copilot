"""Adjuster review queue: claims the gate paused, with the reasons, the system's
decision, the engine's amount and the cited clauses. A reviewer pays or denies; the
answer resumes the claim's graph from its checkpoint.

    DATABASE_URL=... uvicorn review_ui.app:app --port 8000

Server-rendered HTML with HTMX for the decide form, so there is no frontend build.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from langgraph.types import Command

from corpus.editions import Edition
from graph.build import thread_config
from review_ui.explain import KINDS, engine_steps, highlight, policy_clauses, risk, triage

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
GraphFactory = Callable[[], AbstractContextManager[Any]]


def claims(graph: Any) -> list[dict[str, Any]]:
    """Every claim the graph has seen: waiting for review (with the interrupt payload)
    or decided (with the recorded decision).

    Thread ids are collected before any state is read: the Postgres saver shares one
    connection, so reading state while its list() cursor is open would deadlock.
    """
    tids = sorted(
        {
            cp.config["configurable"]["thread_id"]
            for cp in graph.checkpointer.list(None)
            if cp.config["configurable"]["thread_id"].startswith("claim-")
        }
    )
    out = []
    for tid in tids:
        snap = graph.get_state({"configurable": {"thread_id": tid}})
        pending = [i.value for t in snap.tasks for i in t.interrupts]
        v = snap.values
        out.append(
            {
                "claim_id": v.get("claim_id", tid.removeprefix("claim-")),
                "pending": pending[0] if pending else None,
                "final": v.get("final"),
                "form": v.get("facts", {}).get("form"),
                "date_of_loss": v.get("facts", {}).get("date_of_loss"),
            }
        )
    return out


def paused_claims(graph: Any) -> list[dict[str, Any]]:
    """Claims waiting on a reviewer."""
    return [c["pending"] for c in claims(graph) if c["pending"]]


def detail(graph: Any, claim_id: str) -> dict[str, Any]:
    snap = graph.get_state(thread_config(claim_id))
    if not snap.values:
        raise HTTPException(404, "unknown claim")
    v = snap.values
    pending = [i.value for t in snap.tasks for i in t.interrupts]
    return {
        "claim_id": claim_id,
        "pending": pending[0] if pending else None,
        "final": v.get("final"),
        "facts": v.get("facts", {}),
        "flags": v.get("flags", []),
        "adjudication": v.get("adjudication", {}),
        "notes": v.get("docs", {}).get("adjuster_report", {}).get("notes", ""),
        "review": v.get("review"),
    }


SORTS = {
    "risk": lambda c: (risk(c["reasons"]), -c["engine_total"]),
    "amount": lambda c: -c["engine_total"],
    "loss": lambda c: str(c.get("date_of_loss") or ""),
}


def waiting_claims(everything: list[dict[str, Any]], sort: str = "risk") -> list[dict[str, Any]]:
    """Claims waiting on a reviewer, with their form and loss date, in queue order."""
    out = [
        {**c["pending"], "form": c["form"], "date_of_loss": c["date_of_loss"]}
        for c in everything
        if c["pending"]
    ]
    return sorted(out, key=SORTS.get(sort, SORTS["risk"]))


def create_app(open_graph: GraphFactory, editions: list[Edition] | None = None) -> FastAPI:
    app = FastAPI(title="Claims Copilot review")
    cache: dict[str, list[Edition]] = {}

    def policy_editions() -> list[Edition]:
        if editions is not None:
            return editions
        if "e" not in cache:
            from corpus.editions import build_editions

            cache["e"] = build_editions()
        return cache["e"]

    @app.get("/", response_class=HTMLResponse)
    def queue(request: Request, kind: str = "", sort: str = "risk") -> HTMLResponse:
        with open_graph() as graph:
            everything = claims(graph)
        waiting = waiting_claims(everything, sort)
        for c in waiting:
            c["triage"] = triage(c["reasons"])
        counts = {k.key: 0 for k in KINDS}
        for c in waiting:
            for key in {r.kind.key for r in c["triage"]}:
                counts[key] += 1
        shown = [c for c in waiting if not kind or kind in {r.kind.key for r in c["triage"]}]
        decided = [c for c in everything if c["final"]]
        return TEMPLATES.TemplateResponse(
            request,
            "queue.html",
            {
                "claims": shown,
                "total": len(waiting),
                "decided": decided,
                "kinds": [k for k in KINDS if counts[k.key] or k.key == kind],
                "counts": counts,
                "kind": kind,
                "sort": sort if sort in SORTS else "risk",
            },
        )

    @app.get("/claims/{claim_id}", response_class=HTMLResponse)
    def claim(request: Request, claim_id: str) -> HTMLResponse:
        with open_graph() as graph:
            c = detail(graph, claim_id)
            order = [w["claim_id"] for w in waiting_claims(claims(graph))]
        return TEMPLATES.TemplateResponse(request, "claim.html", page(c, order))

    def page(c: dict[str, Any], order: list[str]) -> dict[str, Any]:
        eds = policy_editions()
        reasons = triage(c["pending"]["reasons"]) if c["pending"] else []
        edition, clauses = policy_clauses(
            c["facts"], c["adjudication"].get("citations", []), reasons, eds
        )
        others = [x for x in order if x != c["claim_id"]]
        nxt = None
        if c["claim_id"] in order:
            i = order.index(c["claim_id"])
            nxt = (order[i + 1 :] + order[:i])[0] if len(order) > 1 else None
        elif others:
            nxt = others[0]
        return {
            "c": c,
            "reasons": reasons,
            "notes_html": highlight(c["notes"]),
            "steps": engine_steps(c["facts"], eds) if c["facts"] else [],
            "edition": edition,
            "clauses": clauses,
            "position": order.index(c["claim_id"]) + 1 if c["claim_id"] in order else None,
            "waiting": len(order),
            "next_id": nxt,
        }

    @app.post("/claims/{claim_id}/decide", response_class=HTMLResponse)
    def decide(
        request: Request,
        claim_id: str,
        decision: str = Form(...),
        reviewer: str = Form(...),
        amount: str = Form(""),
        note: str = Form(""),
    ) -> HTMLResponse:
        answer: dict[str, Any] = {"decision": decision, "reviewer": reviewer, "note": note}
        if amount.strip():
            try:
                answer["amount"] = float(amount.replace(",", "").replace("$", ""))
            except ValueError as e:
                raise HTTPException(422, "amount must be a number") from e
        with open_graph() as graph:
            before = detail(graph, claim_id)
            if before["pending"] is None:
                raise HTTPException(409, "claim is not waiting for review")
            if overrides(before, decision, answer.get("amount")) and not note.strip():
                raise HTTPException(
                    422, "a reason is required when the decision differs from the system's"
                )
            try:
                graph.invoke(Command(resume=answer), thread_config(claim_id), durability="sync")
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
            c = detail(graph, claim_id)
            order = [w["claim_id"] for w in waiting_claims(claims(graph))]
        return TEMPLATES.TemplateResponse(
            request, "_result.html", {"c": c, "next_id": order[0] if order else None}
        )

    return app


def overrides(c: dict[str, Any], decision: str, amount: float | None) -> bool:
    """Would this answer differ from the system's decision? Mirrors graph/build.py's
    review node, so the form can ask for a reason before the graph records an override."""
    p = c["pending"]
    decision = decision.upper()
    if decision != p["system_decision"]:
        return True
    if decision == "PAY" and amount is not None:
        return abs(amount - float(p["system_amount"])) > 1.0
    return False


@contextmanager
def _postgres_graph() -> Iterator[Any]:
    from graph.run import open_graph

    with open_graph() as (graph, _):
        yield graph


app = create_app(_postgres_graph)
