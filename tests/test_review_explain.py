from review_ui.explain import classify, highlight, risk, triage


def test_classify_reads_the_gates_sentences() -> None:
    r = classify(
        "adjuster notes contradict the payment: water not from a flood ('Roof leak'); "
        "no general condition of flooding ('No surface flooding')"
    )
    assert r.kind.key == "contradicts" and r.phrases == ["Roof leak", "No surface flooding"]
    assert r.flags[0]["guide"] is not None
    assert classify("payment above the $200,000 auto-pay limit").kind.key == "over_limit"
    assert classify("possible prompt injection in a document").kind.key == "injection"
    assert classify("low extraction confidence: estimate").kind.key == "low_confidence"
    assert classify("something new").kind.key == "other"


def test_triage_puts_the_serious_reason_first() -> None:
    reasons = [
        "payment above the $200,000 auto-pay limit",
        "possible prompt injection in a document",
    ]
    assert [r.kind.key for r in triage(reasons)] == ["injection", "over_limit"]
    assert risk(reasons) < risk(reasons[:1])


def test_highlight_marks_flag_phrases_and_escapes() -> None:
    out = str(highlight("Roof leak let rain in. <b>No surface flooding</b>."))
    assert "<mark>Roof leak</mark>" in out and "<mark>No surface flooding</mark>" in out
    assert "&lt;b&gt;" in out
