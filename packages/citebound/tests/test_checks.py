"""Caller-supplied checks, and the built-in one for names."""

from __future__ import annotations

from typing import Any

import pytest

from citebound import names_in_evidence, passages_from_texts, unseen_names, verify

ALICE = "Alice approved the vendor request on March 3."
MEHTA = "Dr Mehta signed off on the revised protocol."
RAO = "Dr Rao signed off on the revised budget and protocol."


def _run(answer: str, *passages: str, checks: Any = ()) -> list[tuple[str, tuple[str, ...]]]:
    v = verify(answer, passages_from_texts(list(passages)), citation_style="numeric", checks=checks)
    return [(c.status.value, c.supported_by) for c in v.claims]


# ----------------------------------------------------------------- the hook


def test_a_check_can_reject_a_claim_the_gate_accepts() -> None:
    answer = "Alice approved the vendor request [1]."
    assert _run(answer, ALICE) == [("supported", ("p1",))]
    assert _run(answer, ALICE, checks=[lambda c, e: False]) == [("stripped", ())]


def test_a_check_cannot_rescue_a_claim_and_is_not_asked_about_it() -> None:
    asked: list[str] = []

    def approve(claim: str, evidence: str) -> bool:
        asked.append(claim)
        return True

    assert _run("Alice approved it on March 9 [1].", ALICE, checks=[approve]) == [("stripped", ())]
    assert asked == []


def test_a_check_sees_the_claim_and_only_the_evidence_it_rests_on() -> None:
    seen: list[tuple[str, str]] = []

    def spy(claim: str, evidence: str) -> bool:
        seen.append((claim, evidence))
        return True

    _run("Alice approved the vendor request [1][2].", ALICE, "Unrelated text.", checks=[spy])
    assert seen == [("Alice approved the vendor request", ALICE)]


def test_every_check_must_pass() -> None:
    yes, no = (lambda c, e: True), (lambda c, e: False)
    answer = "Alice approved the vendor request [1]."
    assert _run(answer, ALICE, checks=[yes, yes]) == [("supported", ("p1",))]
    assert _run(answer, ALICE, checks=[yes, no]) == [("stripped", ())]


def test_a_rejected_citation_is_repointed_to_a_passage_that_passes() -> None:
    assert _run("Dr Rao signed off [1].", MEHTA, RAO, checks=[names_in_evidence]) == [
        ("repaired", ("p2",))
    ]


def test_all_cited_passages_are_tried_before_rejecting() -> None:
    # The first passage alone carries the words; the name is in the second.
    assert _run(
        "The revised protocol was signed off by Rao [1][2].",
        "The revised protocol was signed off.",
        "Rao leads the team.",
        checks=[names_in_evidence],
    ) == [("supported", ("p1", "p2"))]


def test_a_repeated_citation_is_written_once_when_support_widens() -> None:
    assert _run(
        "The revised protocol was signed off by Rao [1][1][2].",
        "The revised protocol was signed off.",
        "Rao leads the team.",
        checks=[names_in_evidence],
    ) == [("supported", ("p1", "p2"))]


@pytest.mark.parametrize("value", [0.2, 1, None, "no"])
def test_a_check_that_does_not_return_a_bool_is_an_error(value: Any) -> None:
    with pytest.raises(TypeError, match="True or False"):
        _run("Alice approved the vendor request [1].", ALICE, checks=[lambda c, e: value])


def test_an_error_in_a_check_is_not_swallowed() -> None:
    def broken(claim: str, evidence: str) -> bool:
        raise ConnectionError("judge unreachable")

    with pytest.raises(ConnectionError):
        _run("Alice approved the vendor request [1].", ALICE, checks=[broken])


# --------------------------------------------------------------- the names


def test_names_are_not_checked_unless_asked() -> None:
    answer = "Dr Rao signed off on the revised protocol [1]."
    assert _run(answer, MEHTA) == [("supported", ("p1",))]
    assert _run(answer, MEHTA, checks=[names_in_evidence]) == [("stripped", ())]


@pytest.mark.parametrize(
    ("claim", "evidence", "unseen"),
    [
        ("Service is available in India and Brazil", "Service is available in India.", ["Brazil"]),
        ("The Venezuelan team won", "The team from Venezuela won.", []),
        ("It closes in December on Mondays", "It closes at year end.", []),  # calendar words
        ("The NASA office is open", "The office is open.", []),  # abbreviation
        ("Bob approved the request", ALICE, []),  # opens the sentence: not decidable
        ("The Annual Report Of Acme", "A report.", []),  # heading
        ('He said "Never again" to them', "He refused.", []),  # opens a quotation
        ("Later that day Zoë met with Zoë and Émile", "They met.", ["Zoë", "Émile"]),
        ("客户可在 Paris 申请", "客户可申请", ["Paris"]),
        ("", "", []),
    ],
)
def test_unseen_names(claim: str, evidence: str, unseen: list[str]) -> None:
    assert unseen_names(claim, evidence) == unseen
