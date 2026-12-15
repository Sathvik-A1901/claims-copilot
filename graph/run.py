"""Run claims through the graph with the Postgres checkpointer and ledger.

    python -m graph.run start CLAIM_ID --docs DIR      # DIR holds the three claim PDFs
    python -m graph.run resume CLAIM_ID --decision PAY|DENY [--amount N] --reviewer NAME
    python -m graph.run status CLAIM_ID

DATABASE_URL (default postgresql://claims:claims@localhost:5432/claims) holds both the
checkpoints and the decision ledger, so a claim paused for review survives a restart of
this process or of the container. Checkpoints are written with durability="sync": with
the default async writes, a short-lived process can exit before its last checkpoint is
saved.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from corpus.editions import build_editions
from graph.build import DOC_TYPES, Deps, make_graph, thread_config
from graph.ledger import PostgresLedger
from graph.overrides import JsonlOverrides

DEFAULT_URL = "postgresql://claims:claims@localhost:5432/claims"


@contextmanager
def open_graph(
    url: str | None = None, overrides: Path | None = None
) -> Iterator[tuple[Any, PostgresLedger]]:
    url = url or os.environ.get("DATABASE_URL", DEFAULT_URL)
    with (
        PostgresSaver.from_conn_string(url) as saver,
        psycopg.connect(url, autocommit=True) as conn,
    ):
        saver.setup()
        ledger = PostgresLedger(conn)
        sink = JsonlOverrides(overrides) if overrides else JsonlOverrides()
        yield make_graph(Deps(build_editions(), ledger=ledger, overrides=sink), saver), ledger


def summary(graph: Any, claim_id: str) -> dict[str, Any]:
    snap = graph.get_state(thread_config(claim_id))
    v = snap.values
    pending = [i.value for t in snap.tasks for i in t.interrupts]
    return {
        "claim_id": claim_id,
        "status": "paused" if pending else ("done" if v.get("final") else "new"),
        "review_reasons": v.get("review_reasons", []),
        "final": v.get("final"),
        "pending": pending,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("claim_id")
    s.add_argument("--docs", type=Path, required=True)
    r = sub.add_parser("resume")
    r.add_argument("claim_id")
    r.add_argument("--decision", required=True)
    r.add_argument("--amount", type=float)
    r.add_argument("--reviewer", required=True)
    r.add_argument("--note", default="")
    st = sub.add_parser("status")
    st.add_argument("claim_id")
    ap.add_argument("--overrides", type=Path)
    args = ap.parse_args(argv)
    with open_graph(overrides=args.overrides) as (graph, _):
        cfg = thread_config(args.claim_id)
        if args.cmd == "start":
            if summary(graph, args.claim_id)["status"] != "new":
                print(json.dumps(summary(graph, args.claim_id)))  # idempotent: already started
                return 0
            docs = {
                t: str(args.docs / f"{t}.pdf")
                for t in DOC_TYPES
                if (args.docs / f"{t}.pdf").exists()
            }
            graph.invoke({"claim_id": args.claim_id, "documents": docs}, cfg, durability="sync")
        elif args.cmd == "resume":
            if summary(graph, args.claim_id)["status"] != "paused":
                print(json.dumps(summary(graph, args.claim_id)))
                return 0
            answer: dict[str, Any] = {
                "decision": args.decision,
                "reviewer": args.reviewer,
                "note": args.note,
            }
            if args.amount is not None:
                answer["amount"] = args.amount
            graph.invoke(Command(resume=answer), cfg, durability="sync")
        print(json.dumps(summary(graph, args.claim_id), default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
