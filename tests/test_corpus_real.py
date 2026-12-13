"""Checks against the committed SFIP snapshots in corpus/raw/."""

from collections import Counter
from datetime import date

import pytest

from corpus.editions import RAW, build_editions, edition_on
from corpus.search import ClauseSearch
from ingest.derive import PolicyForm

pytestmark = pytest.mark.skipif(not (RAW / "ecfr").exists(), reason="corpus not fetched")

D, GP, R = PolicyForm.DWELLING, PolicyForm.GENERAL_PROPERTY, PolicyForm.RCBAP


@pytest.fixture(scope="module")
def editions():  # type: ignore[no-untyped-def]
    return build_editions()


def _title(editions, form, d, path):  # type: ignore[no-untyped-def]
    e = edition_on(editions, d)
    return next(c.title for c in e.for_form(form) if c.path == path)


def test_paths_unique_within_each_form(editions) -> None:  # type: ignore[no-untyped-def]
    for e in editions:
        for form in PolicyForm:
            dupes = [p for p, n in Counter(c.path for c in e.for_form(form)).items() if n > 1]
            assert not dupes, (e.edition_id, form, dupes)


def test_every_edition_has_all_three_forms(editions) -> None:  # type: ignore[no-untyped-def]
    for e in editions:
        for form in PolicyForm:
            assert len(e.for_form(form)) >= 30, (e.edition_id, form)


@pytest.mark.parametrize(
    ("form", "loss", "path", "title"),
    [
        (D, date(2012, 6, 1), "VII.J", "Requirements in Case of Loss"),
        (D, date(2023, 6, 1), "VII.G", "Requirements in Case of Loss"),
        (D, date(2012, 6, 1), "VII.V", "Loss Settlement"),
        (GP, date(2012, 6, 1), "VII.I", "Conditions Suspending or Restricting Insurance"),
        (R, date(2018, 6, 1), "VIII.A", "Pair and Set Clause"),
        (R, date(2018, 6, 1), "VIII.J", "Requirements in Case of Loss"),
        (D, date(2023, 6, 1), "III.A", "Coverage A—Building Property"),
    ],
)
def test_known_clause_titles(editions, form, loss, path, title) -> None:  # type: ignore[no-untyped-def]
    assert _title(editions, form, loss, path) == title


def test_2021_revision_is_its_own_edition(editions) -> None:  # type: ignore[no-untyped-def]
    assert edition_on(editions, date(2021, 9, 30)).edition_id < "2021-10-01"
    assert edition_on(editions, date(2021, 10, 1)).edition_id == "2021-10-01"


def test_search_finds_proof_of_loss_clause(editions) -> None:  # type: ignore[no-untyped-def]
    hits = ClauseSearch(editions).search("proof of loss within 60 days", D, date(2012, 6, 1))
    assert "VII.J" in [h.clause.path for h in hits]
