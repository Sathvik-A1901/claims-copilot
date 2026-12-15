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

from graph.build import thread_config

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


def create_app(open_graph: GraphFactory) -> FastAPI:
    app = FastAPI(title="Claims Copilot review")

    @app.get("/", response_class=HTMLResponse)
    def queue(request: Request) -> HTMLResponse:
        with open_graph() as graph:
            everything = claims(graph)
        waiting = [c["pending"] for c in everything if c["pending"]]
        decided = [c for c in everything if c["final"]]
        return TEMPLATES.TemplateResponse(
            request, "queue.html", {"claims": waiting, "decided": decided}
        )

    @app.get("/claims/{claim_id}", response_class=HTMLResponse)
    def claim(request: Request, claim_id: str) -> HTMLResponse:
        with open_graph() as graph:
            c = detail(graph, claim_id)
        return TEMPLATES.TemplateResponse(request, "claim.html", {"c": c})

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
            if detail(graph, claim_id)["pending"] is None:
                raise HTTPException(409, "claim is not waiting for review")
            try:
                graph.invoke(Command(resume=answer), thread_config(claim_id), durability="sync")
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
            c = detail(graph, claim_id)
        return TEMPLATES.TemplateResponse(request, "_result.html", {"c": c})

    return app


@contextmanager
def _postgres_graph() -> Iterator[Any]:
    from graph.run import open_graph

    with open_graph() as (graph, _):
        yield graph


app = create_app(_postgres_graph)
