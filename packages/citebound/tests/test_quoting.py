"""Every quote is an exact slice of its passage, and shows what the claim needs."""

from __future__ import annotations

from urllib.parse import unquote

from citebound import Claim, ClaimStatus, Passage, Quote, passages_from_texts, quotes, verify

POLICY = (
    "Refunds and returns\n"
    "Customers may request a refund within 30 days of purchase. Gift cards are excluded.\n"
    "Requests above 500 USD require manager approval. Payment takes 5 business days."
)


def found(answer: str, *passages: Passage | str, question: str = "") -> list[tuple[Quote, ...]]:
    given = [p if isinstance(p, Passage) else Passage(text=p) for p in passages]
    verdict = verify(answer, given, question, citation_style="numeric")
    texts = {p.id or f"p{i}": p.text for i, p in enumerate(given, start=1)}
    out = [quotes(claim, given) for claim in verdict.claims]
    for quote in (q for group in out for q in group):
        assert texts[quote.passage_id][quote.start : quote.end] == quote.text
        assert 0 <= quote.match <= 1
    return out


def texts(groups: list[tuple[Quote, ...]]) -> list[list[str]]:
    return [[q.text for q in group] for group in groups]


def test_the_sentence_behind_each_claim() -> None:
    answer = "You can get a refund within 30 days [1]. Above 500 USD a manager must approve [1]."
    assert texts(found(answer, POLICY)) == [
        ["Customers may request a refund within 30 days of purchase."],
        ["Requests above 500 USD require manager approval."],
    ]


def test_one_more_sentence_for_each_figure_the_first_one_lacks() -> None:
    answer = "Refund requests within 30 days above 500 USD are paid in 5 business days [1]."
    assert texts(found(answer, POLICY)) == [
        [
            "Customers may request a refund within 30 days of purchase.",
            "Requests above 500 USD require manager approval.",
            "Payment takes 5 business days.",
        ]
    ]


def test_each_supporting_passage_gives_its_own() -> None:
    groups = found(
        "The pilot runs 90 days and meets ISO 27001 [1][2].",
        "The pilot runs for 90 days. It is free.",
        "We are audited. Our pilot hosting meets ISO 27001.",
    )
    assert [(q.passage_id, q.text) for q in groups[0]] == [
        ("p1", "The pilot runs for 90 days."),
        ("p2", "Our pilot hosting meets ISO 27001."),
    ]


def test_a_rare_word_says_more_than_a_common_one() -> None:
    source = "The plan covers the plan owner. The plan covers dental care. The plan covers rent."
    assert texts(found("The plan covers dental work [1].", source)) == [
        ["The plan covers dental care."]
    ]


def test_match_tells_a_close_quote_from_a_loose_one() -> None:
    close, loose = found(
        "Gift cards are excluded [1]. Gift vouchers bought abroad remain excluded always [1].",
        POLICY,
    )
    assert close[0].match == 1
    assert loose[0].match < 0.5


def test_nothing_for_a_removed_claim_or_one_about_the_passages() -> None:
    answer = "Refunds take 90 days [1]. I cannot answer from the given passages [1]."
    assert found(answer, POLICY) == [(), ()]
    unknown = Claim("Gift cards are excluded", ClaimStatus.SUPPORTED, ("x",), ("x",))
    assert quotes(unknown, passages_from_texts([POLICY])) == ()


def test_a_figure_from_the_question_needs_no_quote() -> None:
    answer = "A request after 90 days misses the 30 days for a refund [1]."
    groups = found(answer, POLICY, question="What about 90 days?")
    assert texts(groups) == [["Customers may request a refund within 30 days of purchase."]]


def test_an_abbreviation_does_not_end_a_sentence() -> None:
    source = "Acme Inc. reported 40 offices. See No. 7 for more."
    assert texts(found("Acme reported 40 offices [1].", source)) == [
        ["Acme Inc. reported 40 offices."]
    ]


def test_passages_that_share_their_documents_id() -> None:
    claim = Claim("Gift cards are excluded", ClaimStatus.SUPPORTED, ("p2",), ("p2",))
    same_id = [Passage(text="Something else.", id="doc"), Passage(text=POLICY, id="doc")]
    assert [q.text for q in quotes(claim, same_id)] == ["Gift cards are excluded."]


def test_a_link_opens_the_source_at_the_quote() -> None:
    def link(source: str, text: str = "Pre-tax fees, taxes & 5% VAT are excluded.") -> str:
        passage = Passage(text=text, source=source)
        return found(f"{text[:-1]} [1].", passage)[0][0].url

    assert link("https://x.io/p") == (
        "https://x.io/p#:~:text=Pre%2Dtax%20fees%2C%20taxes%20%26%205%25%20VAT%20are%20excluded."
    )
    assert link("https://x.io/p#terms").startswith("https://x.io/p#terms:~:text=Pre")
    assert link("policy.pdf") == ""

    long = " ".join(f"Clause {i} covers item{i}" for i in range(40)) + "."
    start, end = link("http://x.io", long).split("text=")[1].split(",")
    assert unquote(start) == "Clause 0 covers item0 Clause"
    assert unquote(end) == "item38 Clause 39 covers item39."
