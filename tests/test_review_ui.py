from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from corpus.editions import RAW, build_editions
from graph.build import Deps, make_graph, thread_config
from graph.overrides import JsonlOverrides
from review_ui.app import create_app
from tests.test_graph import write_claim

pytestmark = pytest.mark.skipif(not (RAW / "ecfr").exists(), reason="corpus not fetched")


@pytest.fixture
def setup(tmp_path: Path):  # type: ignore[no-untyped-def]
    sink = JsonlOverrides(tmp_path / "o.jsonl")
    graph = make_graph(Deps(build_editions(), overrides=sink), InMemorySaver())
    (tmp_path / "p").mkdir()
    (tmp_path / "a").mkdir()
    graph.invoke(
        {"claim_id": "paused-1", "documents": write_claim(tmp_path / "p", claimed=40_000)},
        thread_config("paused-1"),
    )
    graph.invoke(
        {"claim_id": "auto-1", "documents": write_claim(tmp_path / "a")}, thread_config("auto-1")
    )

    @contextmanager
    def factory():  # type: ignore[no-untyped-def]
        yield graph

    return TestClient(create_app(factory)), sink


def waiting(page: str) -> str:
    return page.split("<h2>Decided")[0]


def test_queue_splits_waiting_and_decided(setup) -> None:  # type: ignore[no-untyped-def]
    client, _ = setup
    page = client.get("/").text
    assert "Waiting for review (1)" in page and "Decided (1)" in page
    assert "paused-1" in waiting(page) and "auto-1" not in waiting(page)
    assert "claimed exceeds adjusted damage" in page


def test_claim_page_shows_reasons_notes_and_form(setup) -> None:  # type: ignore[no-untyped-def]
    client, _ = setup
    page = client.get("/claims/paused-1").text
    assert (
        "high-water line" in page
        and "III.A" in page
        and 'hx-post="/claims/paused-1/decide"' in page
    )
    assert client.get("/claims/nope").status_code == 404


def test_decide_resumes_the_claim_and_records_override(setup) -> None:  # type: ignore[no-untyped-def]
    client, sink = setup
    no_reason = client.post("/claims/paused-1/decide", data={"decision": "DENY", "reviewer": "kim"})
    assert no_reason.status_code == 422 and "reason is required" in no_reason.text
    r = client.post(
        "/claims/paused-1/decide",
        data={"decision": "DENY", "reviewer": "kim", "note": "claimed amount not supported"},
    )
    assert r.status_code == 200 and "Recorded: <strong>DENY</strong>" in r.text
    assert "saved as an eval case" in r.text
    assert sink.read()[0]["review"]["decision"] == "DENY"
    assert "Queue is empty" in r.text  # it was the only claim waiting
    page = client.get("/").text
    assert "paused-1" not in waiting(page) and "Decided (2)" in page
    again = client.post("/claims/paused-1/decide", data={"decision": "PAY", "reviewer": "kim"})
    assert again.status_code == 409


def test_bad_input_is_rejected(setup) -> None:  # type: ignore[no-untyped-def]
    client, _ = setup
    bad = {"decision": "PAY", "reviewer": "kim", "amount": "lots"}
    assert client.post("/claims/paused-1/decide", data=bad).status_code == 422
    maybe = {"decision": "MAYBE", "reviewer": "kim"}
    assert client.post("/claims/paused-1/decide", data=maybe).status_code == 422
    assert "paused-1" in waiting(client.get("/").text)  # still waiting


def test_queue_tiles_filter_and_sort(setup) -> None:  # type: ignore[no-untyped-def]
    client, _ = setup
    page = client.get("/").text
    assert "Highest risk first" in page and 'href="/?kind=' in page
    assert "paused-1" in waiting(client.get("/?kind=documents&sort=amount").text)
    assert "paused-1" not in waiting(client.get("/?kind=injection").text)


def test_claim_page_shows_engine_steps_and_policy_text(setup) -> None:  # type: ignore[no-untyped-def]
    client, _ = setup
    page = client.get("/claims/paused-1").text
    assert "How the engine got" in page and "Why this claim needs you" in page
    assert "SFIP edition in force" in page and "44 CFR Part 61" in page
    assert 'name="decision" value="DENY"' in page
