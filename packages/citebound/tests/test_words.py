"""Content words in any script, and the gate working on them.

Each language gets the same three questions: is a faithful sentence kept, is a
sentence with an invented figure stripped, and is a sentence about something
the evidence never mentions stripped. Keeping the faithful one is the new
behaviour; the other two make sure it did not come from a looser match.
"""

from __future__ import annotations

import unicodedata

import pytest

from citebound import ClaimStatus, passages_from_texts, verify
from citebound._marks import MARKS
from citebound.words import words


def _status(answer: str, *passages: str) -> list[str]:
    v = verify(answer, passages_from_texts(list(passages)), citation_style="numeric")
    return [c.status.value for c in v.claims]


# ---------------------------------------------------------------- the cutter


def test_ascii_text_is_cut_exactly_as_before() -> None:
    assert words("Customers may request a refund, e.g. within 30 days.") == [
        "Customers",
        "may",
        "request",
        "refund",
        "within",
        "days",
    ]
    assert words("foo_bar abc123def x") == ["foo", "bar", "abc", "def"]


def test_accented_latin_words_stay_whole() -> None:
    assert words("können días naïve Øresund") == ["können", "días", "naïve", "Øresund"]


def test_combining_marks_keep_indic_words_whole() -> None:
    # Python's \w matches none of these vowel signs and viramas.
    assert words("ग्राहक धनवापसी") == ["ग्राहक", "धनवापसी"]
    assert words("வாடிக்கையாளர்") == ["வாடிக்கையாளர்"]


def test_nfkc_folds_ligatures_and_full_width_forms() -> None:
    assert words("ﬁnancial ＡＢＣ") == ["financial", "ABC"]


def test_decomposed_and_composed_accents_give_the_same_word() -> None:
    composed = unicodedata.normalize("NFC", "días")
    decomposed = unicodedata.normalize("NFD", "días")
    assert composed != decomposed
    assert words(composed) == words(decomposed)


def test_unspaced_scripts_are_cut_into_character_pairs() -> None:
    assert words("申请退款") == ["申请", "请退", "退款"]
    assert words("返金を申請") == ["返金", "金を", "を申", "申請"]
    assert words("ภาษา") == ["ภา", "าษ", "ษา"]


def test_digits_and_punctuation_break_an_unspaced_run() -> None:
    assert words("在30天内。") == ["在", "天内"]
    assert words("๑๒ ไทย") == ["ไท", "ทย"]  # Thai digits are numbers, not words


def test_a_lone_unspaced_character_is_a_word_and_a_lone_latin_letter_is_not() -> None:
    assert words("a 天 b") == ["天"]


def test_spaced_scripts_keep_whole_words() -> None:
    assert words("한국어 단어 ΣΟΦΟΣ") == ["한국어", "단어", "ΣΟΦΟΣ"]


@pytest.mark.skipif(
    unicodedata.unidata_version != "15.0.0",
    reason="the table is pinned to Unicode 15.0, the version Python 3.12 ships",
)
def test_the_mark_table_is_unicode_category_m() -> None:
    ranges: list[str] = []
    start = None
    for cp in range(0x110001):
        is_mark = cp < 0x110000 and unicodedata.category(chr(cp)).startswith("M")
        if is_mark and start is None:
            start = cp
        elif not is_mark and start is not None:
            end = cp - 1
            ranges.append(chr(start) if start == end else f"{chr(start)}-{chr(end)}")
            start = None
    expected = "".join(ranges)
    assert expected == MARKS, "regenerate citebound/_marks.py from unicodedata"


# ---------------------------------------------------------------- the gate

HINDI = "ग्राहक 30 दिनों के भीतर धनवापसी का अनुरोध कर सकते हैं।"
CHINESE = "客户可在30天内申请退款。"
JAPANESE = "お客様は購入後30日以内に返金を申請できます。"
THAI = "ลูกค้าสามารถขอคืนเงินได้ภายใน 30 วัน"
GERMAN = "Kunden können innerhalb von 30 Tagen eine Rückerstattung beantragen."
SPANISH = "Los clientes pueden solicitar un reembolso en un plazo de 30 días."


@pytest.mark.parametrize(
    ("evidence", "faithful", "invented_figure", "unrelated"),
    [
        (
            HINDI,
            "ग्राहक 30 दिनों के भीतर धनवापसी का अनुरोध कर सकते हैं [1]।",
            "ग्राहक 90 दिनों के भीतर धनवापसी का अनुरोध कर सकते हैं [1]।",
            "हमारा कार्यालय मुंबई में स्थित है और सोमवार को बंद रहता है [1]।",
        ),
        (
            CHINESE,
            "客户可在30天内申请退款 [1]。",
            "客户可在90天内申请退款 [1]。",
            "我们的办公室位于上海，周一闭馆 [1]。",
        ),
        (
            JAPANESE,
            "お客様は購入後30日以内に返金を申請できます [1]。",
            "お客様は購入後90日以内に返金を申請できます [1]。",
            "当社の事務所は大阪にあり月曜日は休業です [1]。",
        ),
        (
            THAI,
            "ลูกค้าสามารถขอคืนเงินได้ภายใน 30 วัน [1]",
            "ลูกค้าสามารถขอคืนเงินได้ภายใน 90 วัน [1]",
            "สำนักงานของเราตั้งอยู่ที่เชียงใหม่และปิดทำการวันจันทร์ [1]",
        ),
        (
            GERMAN,
            "Kunden können innerhalb von 30 Tagen eine Rückerstattung beantragen [1].",
            "Kunden können innerhalb von 60 Tagen eine Rückerstattung beantragen [1].",
            "Unser Büro in München schließt montags früher [1].",
        ),
        (
            SPANISH,
            "Los clientes pueden solicitar un reembolso en 30 días [1].",
            "Los clientes pueden solicitar un reembolso en 90 días [1].",
            "Nuestra oficina en Bogotá está cerrada los lunes [1].",
        ),
    ],
    ids=["hindi", "chinese", "japanese", "thai", "german", "spanish"],
)
def test_each_language_keeps_the_faithful_claim_and_strips_the_invented_figure(
    evidence: str, faithful: str, invented_figure: str, unrelated: str
) -> None:
    assert _status(faithful, evidence) == ["supported"]
    assert _status(invented_figure, evidence) == ["stripped"]
    assert _status(unrelated, evidence) == ["stripped"]


def test_a_chinese_claim_citing_the_wrong_passage_is_repointed() -> None:
    v = verify(
        "客户可在30天内申请退款 [2]。",
        passages_from_texts([CHINESE, "国际订单的运费由买家承担。"]),
        citation_style="numeric",
    )
    assert v.ok
    assert v.claims[0].status is ClaimStatus.REPAIRED
    assert v.claims[0].supported_by == ("p1",)
    assert "[1]" in v.answer and "[2]" not in v.answer


def test_a_pdf_ligature_in_the_evidence_matches_the_plain_letters() -> None:
    # Extracted PDF text often keeps the "ﬁ" ligature; a model never writes it.
    evidence = "Annual ﬁnancial ﬁlings are certiﬁed by the ﬁrm."
    assert _status("Annual financial filings are certified by the firm [1].", evidence) == [
        "supported"
    ]


# Each pair below differs only in what one rule of the cutter decides, with a
# full-overlap bar so that any change in the words changes the verdict.


def _strict(answer: str, evidence: str) -> str:
    v = verify(
        answer, passages_from_texts([evidence]), citation_style="numeric", min_lexical_overlap=1.0
    )
    return v.claims[0].status.value


def test_a_vowel_sign_makes_a_different_word() -> None:
    # काम (work) and कम (less) differ only by a vowel sign.
    assert _strict("काम करना होगा [1]।", "कम करना होगा।") == "stripped"
    assert _strict("काम करना होगा [1]।", "काम करना होगा।") == "supported"


def test_numeric_letters_are_words() -> None:
    # Roman numerals with no NFKC decomposition (category Nl).
    assert _strict("Vault ↁↂ holds the archive [1].", "Vault holds the archive.") == "stripped"
    assert _strict("Vault ↁↂ holds the archive [1].", "Vault ↁↂ holds the archive.") == (
        "supported"
    )


def test_unspaced_pairs_match_inside_a_longer_run() -> None:
    assert _strict("申请退款 [1]。", "关于申请退款的政策。") == "supported"
    assert _strict("申请退款 [1]。", "关于退款申请的政策。") == "stripped"


# ------------------------------------------------- function words, by language
# Each unrelated claim shares only function words with its evidence, enough of
# them to reach the 25% bar when they counted; each fails on 0.3.0 without the
# lists. The evidence sentence itself, cited, must still be kept.

FUNCTION_WORD_CASES = [
    (SPANISH, "Nuestra oficina en Bogotá está cerrada los lunes [1]."),
    (
        "Les clients peuvent demander un remboursement dans un délai de 30 jours.",
        "Les bureaux de la société sont fermés le lundi dans la région [1].",
    ),
    (
        "Os clientes podem pedir o reembolso em até 30 dias após a compra.",
        "Os escritórios ficam em Lisboa [1].",
    ),
    (
        "I clienti possono richiedere un rimborso entro 30 giorni dall'acquisto.",
        "Gli uffici possono chiudere un lunedì [1].",
    ),
    (GERMAN, "Das Büro ist von Berlin eine Stunde entfernt [1]."),
    (
        "Klanten kunnen binnen 30 dagen een terugbetaling aanvragen bij de winkel.",
        "Het kantoor is op maandag gesloten bij de stad [1].",
    ),
    (
        "Клиенты могут вернуть деньги за покупку, если это не подарок.",
        "Офис не работает, это за городом [1].",
    ),
]
FUNCTION_WORD_IDS = ["spanish", "french", "portuguese", "italian", "german", "dutch", "russian"]


@pytest.mark.parametrize(("evidence", "unrelated"), FUNCTION_WORD_CASES, ids=FUNCTION_WORD_IDS)
def test_shared_function_words_alone_do_not_support_a_claim(evidence: str, unrelated: str) -> None:
    assert _status(unrelated, evidence) == ["stripped"]


@pytest.mark.parametrize(("evidence", "unrelated"), FUNCTION_WORD_CASES, ids=FUNCTION_WORD_IDS)
def test_the_evidence_itself_is_still_supported(evidence: str, unrelated: str) -> None:
    assert _status(evidence.rstrip(".") + " [1].", evidence) == ["supported"]


def test_an_english_claim_keeps_foreign_words_it_quotes() -> None:
    # More English function words than foreign ones: only the English list
    # applies, so "de" and "est" stay content words here.
    evidence = "Customers praise the pico de gallo served at C'est Cheese."
    assert _status("Customers praise the pico de gallo at C'est Cheese [1].", evidence) == [
        "supported"
    ]
    assert _status("The pico de gallo is served with chips [1].", "Chips come plain.") == [
        "stripped"
    ]


def test_a_name_is_not_supported_by_its_article_alone() -> None:
    # From RAGTruth: the evidence mentions an unrelated "Al" and no Sharpton.
    evidence = "Al Green performed at the service, which was held on Tuesday."
    assert _status("Al Sharpton [1].", evidence) == ["stripped"]


def test_a_tie_between_english_and_foreign_function_words_counts_as_english() -> None:
    # "is" against "la": one each, so only the English list applies and "la"
    # stays a word the evidence must contain.
    def strict(evidence: str) -> str:
        return _strict("La Paloma Cafe is popular [1].", evidence)

    assert strict("Paloma Cafe is popular.") == "stripped"
    assert strict("La Paloma Cafe is popular.") == "supported"
