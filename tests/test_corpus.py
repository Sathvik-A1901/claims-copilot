from datetime import date
from pathlib import Path

import pytest

from corpus.citations import check, hallucinated_rate
from corpus.editions import build_editions, edition_on
from corpus.parse import parse
from corpus.search import ClauseSearch
from ingest.derive import PolicyForm

RAW = Path(__file__).parent / "fixtures" / "corpus" / "raw"
D = PolicyForm.DWELLING


@pytest.fixture(scope="module")
def editions():  # type: ignore[no-untyped-def]
    return build_editions(RAW)


def test_parse_govinfo_structure() -> None:
    clauses = parse((RAW / "govinfo" / "2001.xml").read_bytes())
    paths = [(c.appendix, c.path) for c in clauses]
    assert ("A(1)", "PREAMBLE") in paths
    assert ("A(1)", "III.A") in paths and ("A(1)", "III.B") in paths
    assert ("A(1)", "V") in paths
    assert ("A(3)", "I") in paths
    a = next(c for c in clauses if c.path == "III.A" and c.appendix == "A(1)")
    assert a.title.startswith("Coverage A") and "dwelling" in a.text
    assert a.citation == "44 CFR Part 61 App. A(1), III.A"


def test_parse_ecfr_emphasised_article_heading() -> None:
    clauses = parse((RAW / "ecfr" / "2021-10-01.xml").read_bytes())
    assert {c.path for c in clauses} == {"I", "III.A", "III.C", "V"}


def test_identical_snapshots_collapse(editions) -> None:  # type: ignore[no-untyped-def]
    assert [e.edition_id for e in editions] == ["2000-12-31", "2021-10-01"]
    assert editions[0].sources == ["govinfo/2001.xml", "govinfo/2002.xml"]


def test_edition_on(editions) -> None:  # type: ignore[no-untyped-def]
    assert edition_on(editions, date(1999, 5, 1)) is None
    assert edition_on(editions, date(2001, 3, 1)).edition_id == "2000-12-31"
    assert edition_on(editions, date(2021, 9, 30)).edition_id == "2000-12-31"
    assert edition_on(editions, date(2023, 1, 1)).edition_id == "2021-10-01"


def test_search_respects_edition_and_form(editions) -> None:  # type: ignore[no-untyped-def]
    s = ClauseSearch(editions)
    old = s.search("sandbags debris removal", D, date(2010, 1, 1))
    new = s.search("sandbags debris removal", D, date(2022, 1, 1))
    assert all(h.clause.path != "III.C" for h in old)
    assert new[0].clause.path == "III.C" and new[0].edition_id == "2021-10-01"
    rcbap = s.search("condominium building", PolicyForm.RCBAP, date(2010, 1, 1))
    assert rcbap and all(h.clause.form is PolicyForm.RCBAP for h in rcbap)


def test_citation_check(editions) -> None:  # type: ignore[no-untyped-def]
    res = check(editions, D, date(2010, 1, 1), ["III.A", "III.C"])
    assert [r.valid for r in res] == [True, False]
    assert hallucinated_rate([res]) == 0.5
    assert not check(editions, D, date(1990, 1, 1), ["I"])[0].valid


def test_citation_subpoint_resolves_to_leaf_ancestor(editions) -> None:  # type: ignore[no-untyped-def]
    res = check(editions, D, date(2010, 1, 1), ["III.A.1", "III.A.2.b", "III.C.1", "XII.Z"])
    assert [r.valid for r in res] == [True, True, False, False]
    assert res[0].resolved == "III.A" and res[0].subpoint and "sub-point" in res[0].reason
    exact = check(editions, D, date(2010, 1, 1), ["III.A"])[0]
    assert exact.valid and not exact.subpoint


def test_citation_missing_sibling_is_not_a_subpoint() -> None:
    from corpus.citations import ancestor

    known = {"III", "III.A", "III.B", "IV"}
    assert ancestor("III.C", known) is None  # III has sections, so III.C would exist
    assert ancestor("IV.A", known) == "IV"  # IV is one clause; IV.A is a point in it
    assert ancestor(" III.A. ", known) == "III.A"


def test_quoted_clause_text_resolves_to_its_path(editions) -> None:  # type: ignore[no-untyped-def]
    ed = editions[-1]
    clause = next(c for c in ed.for_form(D) if c.path == "III.A")
    shown = f"A. {clause.title}: {clause.text[:200]}"
    (c,) = check(editions, D, ed.effective_from, [shown])
    assert c.valid and c.quoted and c.resolved == "III.A" and not c.subpoint
    (short,) = check(editions, D, ed.effective_from, ["We pay for direct physical loss"])
    assert not short.valid  # too little text to identify one clause
