import asyncio
import json
import sys
from typing import Any

import pytest
from mcp.client.client import Client, StdioServerParameters

from corpus.editions import RAW
from mcp_server.server import mcp

pytestmark = pytest.mark.skipif(not (RAW / "ecfr").exists(), reason="corpus not fetched")
D = {"policy_form": "DWELLING", "date_of_loss": "2012-06-01"}


def call(server: Any, name: str, args: dict[str, Any]) -> Any:
    async def go() -> Any:
        async with Client(server) as c:
            return await c.call_tool(name, args)

    return asyncio.run(go())


def data(result: Any) -> Any:
    assert not result.is_error, result.content
    s = result.structured_content
    return s["result"] if isinstance(s, dict) and set(s) == {"result"} else s


def test_tools_are_listed_read_only() -> None:
    async def go() -> Any:
        async with Client(mcp) as c:
            return (await c.list_tools()).tools

    tools = {t.name: t for t in asyncio.run(go())}
    assert set(tools) == {"search_policy", "get_clause", "settle_claim", "claim_status"}
    assert all(t.annotations and t.annotations.read_only_hint for t in tools.values())


def test_search_uses_the_edition_in_force() -> None:
    hits = data(call(mcp, "search_policy", {**D, "query": "sewer backup drains", "k": 3}))
    assert hits and all(h["edition"] == "2011-10-01" for h in hits)
    assert any(h["path"] == "V" for h in hits)  # Exclusions


def test_get_clause_and_unknown_clause() -> None:
    c = data(call(mcp, "get_clause", {**D, "path": "III.A"}))
    assert c["citation"] == "44 CFR Part 61 App. A(1), III.A" and len(c["text"]) > 200
    bad = call(mcp, "get_clause", {**D, "path": "ZZ"})
    assert bad.is_error and "not a clause" in bad.content[0].text


def test_settle_matches_the_engine() -> None:
    args = {
        **D,
        "building_damage": 30_000,
        "building_coverage": 250_000,
        "building_deductible": 1_000,
    }
    s = data(call(mcp, "settle_claim", args))
    assert s["total"] == 29_000 and [x["rule"] for x in s["steps"]] == [
        "adjusted damage",
        "deductible",
    ]


def test_claim_status_needs_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    r = call(mcp, "claim_status", {"claim_id": "x"})
    assert r.is_error and "DATABASE_URL" in r.content[0].text


def test_stdio_transport() -> None:
    """A real client process talks to the server over stdio."""
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"])
    args = {**D, "building_damage": 800, "building_deductible": 1_000, "building_coverage": 100_000}
    s = data(call(params, "settle_claim", args))
    assert s["total"] == 0 and json.dumps(s)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"policy_form": "HOMEOWNERS", "date_of_loss": "2012-06-01"}, "policy_form must be"),
        ({"policy_form": "DWELLING", "date_of_loss": "June 1"}, "YYYY-MM-DD"),
        ({"policy_form": "DWELLING", "date_of_loss": "1990-01-01"}, "no policy edition"),
    ],
)
def test_bad_inputs_get_clear_errors(args: dict[str, str], message: str) -> None:
    r = call(mcp, "get_clause", {**args, "path": "III.A"})
    assert r.is_error and message in r.content[0].text
