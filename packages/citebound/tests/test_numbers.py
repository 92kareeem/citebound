"""Figures are compared by value, however either side writes them."""

import pytest

from citebound import ClaimStatus, passages_from_texts, verify
from citebound.numbers import scan, stated


def status(evidence: str, claim: str, question: str = "") -> ClaimStatus:
    v = verify(f"{claim} [1].", passages_from_texts([evidence]), question, citation_style="numeric")
    assert len(v.claims) == 1
    return v.claims[0].status


@pytest.mark.parametrize(
    ("evidence", "claim"),
    [
        ("Refunds are accepted within thirty days.", "Refunds are accepted within 30 days"),
        ("Refunds are accepted within 30 days.", "Refunds are accepted within thirty days"),
        ("The shop is rated 4.0 stars.", "The shop is rated 4 stars"),
        ("The shop is rated 4 stars.", "The shop is rated 4.0 stars"),
        ("The shop is rated 4.5 stars.", "The shop is rated four and a half stars"),
        ("The shop closes at 17:00.", "The shop closes at 5:00 pm"),
        ('{"Monday": "11:0-21:30"}', "Monday hours are 11:00 AM to 9:30 p.m"),
        ("The shop closes at 5 p.m. daily.", "The shop closes at 17:00 daily"),
        ("The shop closes at 0:30.", "The shop closes at 12:30 am"),
        ("The hall seats 2,500 people.", "The hall seats two thousand five hundred people"),
    ],
)
def test_the_same_quantity_written_differently_is_kept(evidence: str, claim: str) -> None:
    assert status(evidence, claim) is ClaimStatus.SUPPORTED


@pytest.mark.parametrize(
    ("evidence", "claim"),
    [
        ("Refunds are accepted within 30 days.", "Refunds are accepted within sixty days"),
        ("Refunds are accepted within thirty days.", "Refunds are accepted within 60 days"),
        ("Refunds are accepted within 30 days.", "Refunds are accepted within two days"),
        ("Refunds are accepted within thirty days.", "Refunds are accepted within 30 weeks"),
        ("Refunds are accepted within 30 days.", "Refunds are accepted within thirty weeks"),
        ("The shop closes at 17:00.", "The shop closes at 5:00 am"),
        ("The shop closes at 17:00.", "The shop closes at 6:00 pm"),
        ("The shop closes at 17:00.", "The shop closes with 5 staff"),
        ("The tool needs Python 3.1.", "The tool needs Python 3.10"),
        ("The shop is rated 4.5 stars.", "The shop is rated 4 stars"),
    ],
)
def test_a_different_quantity_is_stripped(evidence: str, claim: str) -> None:
    assert status(evidence, claim) is ClaimStatus.STRIPPED


def test_a_small_count_in_words_needs_no_figure_in_the_evidence() -> None:
    evidence = "Sally met Heather, and the women argued about the lease."
    assert status(evidence, "The two women argued about the lease") is ClaimStatus.SUPPORTED
    assert status(evidence, "The nine women argued about the lease") is ClaimStatus.STRIPPED


def test_a_figure_from_the_question_may_be_repeated_in_words() -> None:
    evidence = "Refunds are accepted within 30 days."
    claim = "Refunds are not accepted within sixty days but within 30"
    assert status(evidence, claim) is ClaimStatus.STRIPPED
    claim = "Refunds are accepted within 30 days, less than sixty"
    assert status(evidence, claim) is ClaimStatus.STRIPPED
    assert status(evidence, claim, "Is it 60 days?") is ClaimStatus.SUPPORTED


def test_the_missing_figure_is_reported_in_digits() -> None:
    passages = passages_from_texts(["Refunds are accepted within 30 days."])
    v = verify("Refunds are accepted within sixty days [1].", passages, citation_style="numeric")
    assert v.claims[0].unsupported_numbers == ("60",)


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("two hundred and five", ["205"]),
        ("Twenty-Five, thirty", ["25", "30"]),
        ("one million two hundred thousand and six", ["1200006"]),
        ("two or three", ["2", "3"]),
        ("nineteen ninety", ["19", "90"]),
        ("ten hundred", ["10"]),
        ("one million and a half", ["1000000"]),
        ("hundreds, a hundred men, a million", []),
        ("often someone weighed the tenth stone", []),
        ("1,200 and 4.00 and 4.50", ["1200", "4", "4.50"]),
        ("version 2.0.1", ["2.0", "1"]),
        ("version 1.2.0.0", ["1.2", "0.0"]),
        ("COVID-19, covid-19-related, Covid-19.", []),
        ("COVID-190, COVID-19.5, COVID 19, SARS-19", ["190", "19.5", "19", "19"]),
        ("19 COVID-19 cases in 19 days", ["19", "19"]),
    ],
)
def test_scan(text: str, values: list[str]) -> None:
    assert [f.value for f in scan(text)] == values


@pytest.mark.parametrize(
    ("text", "times"),
    [
        ("9:0-21:0", {"@09:00", "@21:00"}),
        ("12 am, 12 PM", {"@00:00", "@12:00"}),
        ("13 pm, 24:10, 9:75", set()),
        ("0:30 am", set()),
        ("17:00:30, 5 amber lamps, 1.5 pm", set()),
    ],
)
def test_times_of_day(text: str, times: set[str]) -> None:
    assert {s for s in stated(text) if s.startswith("@")} == times


@pytest.mark.parametrize(
    ("claim", "evidence", "ok"),
    [
        ("The clinic closed during the COVID-19 pandemic", "The clinic closed for COVID.", True),
        ("The clinic reported 19 new cases", "The clinic reported new COVID-19 cases.", False),
        ("The clinic saw 40 COVID-19 cases", "The clinic saw 30 COVID-19 cases.", False),
    ],
)
def test_the_19_in_covid_19_is_not_a_figure(claim: str, evidence: str, ok: bool) -> None:
    v = verify(f"{claim} [1].", passages_from_texts([evidence]), citation_style="numeric")
    assert v.ok is ok
