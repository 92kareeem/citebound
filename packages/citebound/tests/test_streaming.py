"""Checking a draft while it is written must agree with checking it whole."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from citebound import VerifiedStream, passages_from_texts, verify

PASSAGES = passages_from_texts(
    [
        "Customers may request a refund within 30 days of purchase.",
        "Refund requests above 500 USD require manager approval.",
        "Refunds are paid to the original payment method within 5 business days.",
    ]
)
NUMERIC = {"citation_style": "numeric"}


def run(pieces, passages=PASSAGES, question="", **options):
    stream = VerifiedStream(passages, question, **options)
    shown = [stream.feed(p) for p in pieces]
    return [*shown, stream.finish()], stream.verdict


def test_each_sentence_is_shown_as_soon_as_it_passed() -> None:
    shown, verdict = run(
        ["Refunds are open for 30 days", " [1", "].", " Requests", " take 90 days [2]. ", "They "],
        **NUMERIC,
    )
    # The group could still go on after "]" and "]." ("[1]. [2]"), and no longer after "R".
    assert shown == ["", "", "", "Refunds are open for 30 days [1].", "", "", ""]
    assert [c.status.value for c in verdict.claims] == ["supported", "stripped"]


def test_an_invented_figure_is_never_shown() -> None:
    draft = (
        "Refunds are open for 30 days [1]. Payment takes 2 days [3]. Large ones need approval [2]."
    )
    shown, verdict = run(list(draft), **NUMERIC)
    assert "2 days" not in "".join(shown)
    assert "".join(shown) == verdict.answer == verify(draft, PASSAGES, **NUMERIC).answer


def test_a_group_of_citations_is_read_whole() -> None:
    shown, _ = run(
        ["Refund within 30 days, paid in 5 business days [1]", " [", "3", "] ok"], **NUMERIC
    )
    assert "".join(shown) == "Refund within 30 days, paid in 5 business days [1][3]."


def test_a_bracket_that_is_no_citation_does_not_hold_the_text_back() -> None:
    shown, _ = run(["Refunds are open for 30 days [1]", " [", "sic", "]", " and"], **NUMERIC)
    assert shown == ["", "", "", "Refunds are open for 30 days [1].", "", ""]


def test_an_answer_that_fails_at_the_end_says_so_after_what_was_shown() -> None:
    draft = "Refunds are open for 30 days [1]. They cost 9 EUR [1]. They need 4 forms [2]. Bye"
    shown, verdict = run(list(draft), **NUMERIC)
    assert not verdict.ok
    assert "".join(shown) == "Refunds are open for 30 days [1].\n\n" + verdict.safe_text()


@pytest.mark.parametrize("draft", ["Refunds take 90 days [1].", "No citation here.", "", "[1]"])
def test_an_answer_with_nothing_to_show_is_refused(draft: str) -> None:
    shown, verdict = run(list(draft), **NUMERIC)
    assert "".join(shown) == verdict.safe_text()
    assert verdict == verify(draft, PASSAGES, **NUMERIC)


def test_the_models_own_refusal() -> None:
    shown, verdict = run(["INSUFF", "ICIENT_CONTEXT", " [1]", " !"], **NUMERIC)
    assert verdict.is_refusal
    assert "".join(shown) == verdict.safe_text()


def test_options_and_question_reach_the_gate() -> None:
    draft = ["The 90 day request is outside the 30 days allowed for a refund [1]."]
    assert not run(draft, **NUMERIC)[1].ok
    assert run(draft, question="After 90 days?", **NUMERIC)[1].ok
    assert not run(["Refund within 30 days [1]."], checks=[lambda *_: False], **NUMERIC)[1].ok
    with pytest.raises(ValueError, match="max_stripped_ratio"):
        VerifiedStream(PASSAGES, max_stripped_ratio=2)


def test_calls_out_of_order() -> None:
    stream = VerifiedStream(PASSAGES)
    with pytest.raises(RuntimeError, match="after finish"):
        _ = stream.verdict
    stream.finish()
    with pytest.raises(RuntimeError, match="after finish"):
        stream.feed("x")
    with pytest.raises(RuntimeError, match="twice"):
        stream.finish()


def test_any_way_of_cutting_an_answer_gives_the_same_verdict() -> None:
    benchmark = Path(__file__).resolve().parent.parent / "benchmark"
    rng = random.Random(7)
    for cases in (benchmark / "cases.jsonl", benchmark / "derived" / "cases.jsonl"):
        for line in cases.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            passages = passages_from_texts(case["passages"])
            # The benchmarks hold single sentences, so string a few together.
            said = case["answer"]
            draft = f"{said} Also, {said} In short, {said[:-1]} [9], [1] and so on [1]. Done"
            whole, verdict = run([draft], passages, **NUMERIC)
            pieces = []
            rest = draft
            while rest:
                size = rng.randint(1, 15)
                pieces.append(rest[:size])
                rest = rest[size:]
            cut, cut_verdict = run(pieces, passages, **NUMERIC)
            assert cut_verdict == verdict, draft
            assert "".join(cut) == "".join(whole), draft
