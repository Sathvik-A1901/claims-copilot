from pathlib import Path

from ingest.derive import Outcome, PolicyForm, outcome, policy_form

SQL = (Path(__file__).parents[1] / "ingest" / "sql" / "010_core_claims.sql").read_text()


def test_policy_form_rules() -> None:
    assert policy_form(1, "N") is PolicyForm.DWELLING
    assert policy_form(2, None) is PolicyForm.DWELLING
    assert policy_form(4, "N") is PolicyForm.GENERAL_PROPERTY
    assert policy_form(3, "N") is PolicyForm.GENERAL_PROPERTY
    assert policy_form(1, "a") is PolicyForm.RCBAP
    assert policy_form(None, None) is None


def test_outcome() -> None:
    assert outcome(0, 0, 0) is Outcome.CLOSED_WITHOUT_PAYMENT
    assert outcome(None, None, None) is Outcome.CLOSED_WITHOUT_PAYMENT
    assert outcome(0, 12.5, None) is Outcome.PAID


def test_sql_mirrors_python_code_sets() -> None:
    assert "('A', 'H', 'L')" in SQL
    assert "(4, 6, 17, 18, 19)" in SQL
    assert "(3, 13, 15)" in SQL
