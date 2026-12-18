"""MCP server: the policy corpus and the rules engine as tools any MCP client can call.

    python -m mcp_server.server                 # stdio (Claude Desktop, IDEs)
    python -m mcp_server.server --http 8001     # streamable HTTP

Every tool is read-only. The rules engine is exposed as a calculator: it never records
a decision; deciding and paying stay inside the claim graph, behind its review gate.
claim_status reads the graph's checkpoints when DATABASE_URL is set.
"""

from __future__ import annotations

import argparse
import os
from datetime import date
from functools import cache
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from corpus.editions import Edition, build_editions, edition_on
from corpus.search import ClauseSearch
from ingest.derive import PolicyForm
from rules.engine import ClaimInput, settle

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)

mcp = MCPServer(
    name="claims-copilot",
    instructions=(
        "Standard Flood Insurance Policy clauses by form and edition, and the NFIP "
        "settlement rules engine. Dates are ISO (YYYY-MM-DD). policy_form is DWELLING, "
        "GENERAL_PROPERTY or RCBAP."
    ),
)


@cache
def _editions() -> tuple[Edition, ...]:
    return tuple(build_editions())


@cache
def _search() -> ClauseSearch:
    return ClauseSearch(list(_editions()))


def _form(policy_form: str) -> PolicyForm:
    try:
        return PolicyForm(policy_form.upper())
    except ValueError:
        names = ", ".join(f.value for f in PolicyForm)
        raise ToolError(f"policy_form must be one of {names}") from None


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError(f"date_of_loss must be YYYY-MM-DD, got {value!r}") from None


def _edition(date_of_loss: str) -> Edition:
    ed = edition_on(list(_editions()), _date(date_of_loss))
    if ed is None:
        raise ToolError(f"no policy edition in the corpus covers {date_of_loss}")
    return ed


@mcp.tool(annotations=READ_ONLY)
def search_policy(
    query: str, policy_form: str, date_of_loss: str, k: int = 5
) -> list[dict[str, Any]]:
    """Find the policy clauses most relevant to a question, in the policy form and the
    edition that was in force on the date of loss (BM25 over clause text)."""
    hits = _search().search(query, _form(policy_form), _date(date_of_loss), max(1, min(k, 20)))
    return [
        {
            "path": h.clause.path,
            "title": h.clause.title,
            "citation": h.clause.citation,
            "edition": h.edition_id,
            "score": round(h.score, 3),
            "snippet": h.clause.text[:300],
        }
        for h in hits
    ]


@mcp.tool(annotations=READ_ONLY)
def get_clause(path: str, policy_form: str, date_of_loss: str) -> dict[str, Any]:
    """Full text of one clause (e.g. "III.A") as it read on the date of loss."""
    ed = _edition(date_of_loss)
    for c in ed.for_form(_form(policy_form)):
        if c.path == path:
            return {
                "path": c.path,
                "title": c.title,
                "citation": c.citation,
                "edition": ed.edition_id,
                "text": c.text,
            }
    raise ToolError(f"{path} is not a clause of the {policy_form} form, edition {ed.edition_id}")


@mcp.tool(annotations=READ_ONLY)
def settle_claim(
    policy_form: str,
    date_of_loss: str,
    building_damage: float = 0,
    contents_damage: float = 0,
    building_coverage: float = 0,
    contents_coverage: float = 0,
    building_deductible: int | None = None,
    contents_deductible: int | None = None,
    building_replacement_cost: float | None = None,
    units: int = 1,
) -> dict[str, Any]:
    """What the policy pays for adjusted damage: coinsurance (RCBAP), deductible, then
    the lesser of coverage purchased and the program limit. Deductibles in dollars.
    Computes only; nothing is recorded."""
    s = settle(
        ClaimInput(
            form=_form(policy_form),
            date_of_loss=_date(date_of_loss),
            building_damage=building_damage,
            contents_damage=contents_damage,
            building_coverage=building_coverage,
            contents_coverage=contents_coverage,
            building_deductible=building_deductible,
            contents_deductible=contents_deductible,
            building_replacement_cost=building_replacement_cost,
            units=units,
        )
    )
    return {
        "building": s.building,
        "contents": s.contents,
        "total": s.total,
        "steps": [
            {
                "coverage": x.coverage,
                "rule": x.rule,
                "topic": x.topic.value,
                "before": round(x.before, 2),
                "after": round(x.after, 2),
                "note": x.note,
            }
            for x in s.steps
        ],
        "review_reasons": s.review_reasons,
    }


@mcp.tool(annotations=READ_ONLY)
def claim_status(claim_id: str) -> dict[str, Any]:
    """Where a claim is in the graph: new, paused for review (with the reasons), or done
    (with the recorded decision). Needs DATABASE_URL."""
    if not os.environ.get("DATABASE_URL"):
        raise ToolError("claim status needs DATABASE_URL (the graph's Postgres)")
    from graph.run import open_graph, summary

    with open_graph() as (graph, _):
        return summary(graph, claim_id)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", type=int, help="serve streamable HTTP on this port")
    args = ap.parse_args(argv)
    if args.http:
        mcp.run("streamable-http", port=args.http)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
