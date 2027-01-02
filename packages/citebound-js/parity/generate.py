"""Write golden.jsonl: the Python library's verdicts, for the TypeScript port to match.

    python parity/generate.py            # rewrite golden.jsonl
    python parity/generate.py --check    # fail if golden.jsonl is out of date

Every record is one call into the Python library in ../citebound/src (this
checkout, never an installed copy) and its exact output. The TypeScript
suite replays each input and requires the same output, so the two
implementations cannot drift apart: CI runs --check, then the JS tests.

Three sources of inputs:

  benchmark  every case in both benchmark sets, scored the way run.py scores them
  tests      every verify() call the Python test suite makes, recorded while it runs
  generated  seeded random answers built to hit the places Python and JavaScript
             differ: Unicode digits, whitespace and case, units, negation,
             citation shapes, list markers, refusals, option edge cases
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import sys
import unicodedata
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent.parent / "citebound"
sys.path.insert(0, str(PACKAGE / "src"))

import citebound  # noqa: E402
from citebound import (  # noqa: E402
    citations,
    grounding,
    names,
    numbers,
    refusal,
    stopwords,
    units,
)
from citebound.passages import Passage, passages_from_texts  # noqa: E402
from citebound.quoting import quotes  # noqa: E402

GOLDEN = HERE / "golden.jsonl"
SEED = 20261226
GENERATED_VERIFY = 1500
GENERATED_TEXT = 400

# --------------------------------------------------------------- recording


def passage_json(p: Passage) -> dict[str, Any]:
    d = {f.name: getattr(p, f.name) for f in dataclasses.fields(Passage) if f.name != "metadata"}
    return d


def verify_record(source: str, answer: str, passages: list[Passage], question: str, **options: Any):
    inp = {
        "answer": answer,
        "passages": [passage_json(p) for p in passages],
        "question": question,
        "options": options,
    }
    try:
        call_options = {k: _python_value(v) for k, v in options.items()}
        verdict = grounding.verify(answer, passages, question, **call_options)
        rec = {"kind": "verify", "source": source, "input": inp, "output": verdict.to_dict()}
        if shown := [[dataclasses.asdict(q) for q in quotes(c, passages)] for c in verdict.claims]:
            rec["quotes"] = shown
    except ValueError as exc:
        rec = {"kind": "verify", "source": source, "input": inp, "error": str(exc)}
    return rec


class Recorder:
    """Wraps verify() while the Python test suite runs, keeping every input."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.original = grounding.verify

    def __enter__(self) -> Recorder:
        def recording(answer, passages, question="", **options):  # type: ignore[no-untyped-def]
            plist = list(passages)
            if (
                isinstance(answer, str)
                and isinstance(question, str)
                and all(isinstance(p, Passage) for p in plist)
                # Only the built-in check exists on both sides.
                and all(c is names.names_in_evidence for c in options.get("checks", ()))
            ):
                self.calls.append(
                    {"answer": answer, "passages": plist, "question": question, "options": options}
                )
            return self.original(answer, plist, question, **options)

        grounding.verify = recording  # type: ignore[assignment]
        citebound.verify = recording  # type: ignore[attr-defined]
        return self

    def __exit__(self, *exc: object) -> None:
        grounding.verify = self.original  # type: ignore[assignment]
        citebound.verify = self.original  # type: ignore[attr-defined]


def from_tests() -> list[dict[str, Any]]:
    import pytest

    with Recorder() as rec:
        code = pytest.main(
            ["-q", "-p", "no:cacheprovider", "-p", "no:randomly", str(PACKAGE / "tests")]
        )
    if code != 0:
        raise SystemExit(f"the Python test suite failed (exit {code}); fix it before generating")
    return [
        verify_record("tests", c["answer"], c["passages"], c["question"], **_jsonable(c["options"]))
        for c in rec.calls
    ]


def _jsonable(options: dict[str, Any]) -> dict[str, Any]:
    """Options as JSON. NaN and infinities (the tests check they are rejected)
    are not JSON, so they travel as {"float": "nan" | "inf" | "-inf"}."""
    out: dict[str, Any] = {}
    for k, v in options.items():
        if isinstance(v, float) and v != v:
            out[k] = {"float": "nan"}
        elif isinstance(v, float) and v in (float("inf"), float("-inf")):
            out[k] = {"float": "inf" if v > 0 else "-inf"}
        elif k == "checks":
            if v:
                out[k] = ["names_in_evidence"]
        elif isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
    return out


def _python_value(v: Any) -> Any:
    if isinstance(v, dict) and set(v) == {"float"}:
        return float(v["float"])
    if v == ["names_in_evidence"]:
        return [names.names_in_evidence]
    return v


def from_benchmarks() -> list[dict[str, Any]]:
    out = []
    for path in (PACKAGE / "benchmark" / "cases.jsonl", PACKAGE / "benchmark/derived/cases.jsonl"):
        # split("\n"), as run.py reads it: splitlines() would also break on
        # U+2028 or U+0085 inside a JSON string.
        for line in path.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            case = json.loads(line)
            out.append(
                verify_record(
                    f"benchmark:{case['id']}",
                    case["answer"],
                    citebound.passages_from_texts(case["passages"]),
                    case.get("question", ""),
                    citation_style=case.get("citation_style", "numeric"),
                )
            )
    return out


# ---------------------------------------------------------------- generated

UNITS = [
    "days",
    "business days",
    "months",
    "weeks",
    "hours",
    "years",
    "GB",
    "MB",
    "%",
    "percent",
    "km",
    "miles",
    "kg",
    "lbs",
    "euros",
    "dollars",
    "seats",
    "",
]
CURRENCY_PREFIX = ["$", "USD ", "€", "£", "₹", "EUR ", "USD\n", ""]
SUBJECTS = [
    "Refunds",
    "Contractors",
    "Employees",
    "The API",
    "Customers",
    "Interns",
    "Managers",
    "The warranty",
    "Uploads",
    "Payments",
    "Access requests",
    "The pilot",
]
VERBS = [
    "are processed within",
    "must be submitted before",
    "may be claimed after",
    "are limited to",
    "is capped at",
    "should be renewed every",
    "can be extended by",
    "are not permitted after",
    "never exceed",
    "require at least",
    "take no more than",
    "are available for",
    "cost",
    "last",
]
FILLERS = [
    "",
    " for all staff",
    " in every region",
    " under the standard plan",
    " according to policy",
    " for some teams",
]
DIGIT_SETS = [
    "0123456789",
    "٠١٢٣٤٥٦٧٨٩",
    "०१२३४५६७८९",
    "０１２３４５６７８９",
    "".join(chr(0x1D7CE + i) for i in range(10)),
]
SPACES = [" ", " ", " ", "\u00a0", "\u2009", "\u3000", "\t", "\x85", "\ufeff", "\u2028"]
# Whitespace on which Python and JavaScript disagree, placed where it decides
# something: after a full stop (sentence splits), at the ends (strip) and
# before punctuation (citation stripping). U+FEFF is whitespace only to
# JavaScript; U+0085 and U+001C-U+001F only to Python.
DISPUTED = ["\x85", "\x1c", "\x1f", "\ufeff", "\u2028", "\u180e", "\u200b"]
COMMENTARY = [
    "I am unable to answer this based on the given passages",
    "The passages do not have enough information to answer the question",
    "Unable to answer from the context provided",
    "(Passages 1, 2, and 3)",
    "See passage 2",
    "The documents don't have the necessary information to answer the question",
    "UNABLE TO ANSWER WİTH THE İNFORMATİON",
]
REFUSALS = [
    "INSUFFICIENT_CONTEXT",
    "insufficient_context.",
    '"INSUFFICIENT_CONTEXT"',
    "INSUFFİCIENT_CONTEXT",
    "INSUFFıCIENT_CONTEXT [1]",
    "  INSUFFICIENT_CONTEXT\n",
    "INSUFFICIENT_CONTEXT because the documents are silent",
]
NOISE = [
    "The main ones are:",
    "In short:",
    "Note:",
    "e.g.",
    "No.",
    "1.",
    "- ",
    "* ",
    "2) ",
    "see chunk a63a_p0_s27_c0 for details",
    "per _c12 above",
    "(  )",
    "",
    "Σ ΑΣ ΣΑΣ",
    "İstanbul office",
    "ﬁnancial",
    "naïve users",
    "😀 bonus of $5",
]


def number(rng: random.Random) -> str:
    whole = rng.choice([1, 2, 3, 5, 7, 10, 14, 30, 45, 60, 90, 100, 250, 1200, 15000, 1720000])
    text = f"{whole:,}" if rng.random() < 0.3 else str(whole)
    if rng.random() < 0.2:
        text += rng.choice([".5", ".25", ".0", "."])
    if rng.random() < 0.12:  # same figure in another script's digits
        digits = rng.choice(DIGIT_SETS[1:])
        text = "".join(digits[int(c)] if c.isdigit() else c for c in text)
    return text


def fact(rng: random.Random) -> str:
    n = number(rng)
    unit = rng.choice(UNITS)
    quantity = f"{rng.choice(CURRENCY_PREFIX)}{n}" if rng.random() < 0.2 else f"{n} {unit}".strip()
    return f"{rng.choice(SUBJECTS)} {rng.choice(VERBS)} {quantity}{rng.choice(FILLERS)}."


def mutate(rng: random.Random, sentence: str) -> str:
    choice = rng.randrange(10)
    if choice == 0:  # change a figure
        return sentence.replace("0", "5", 1) if "0" in sentence else sentence.replace("1", "2", 1)
    if choice == 1:  # swap the unit
        for a, b in (
            ("days", "months"),
            ("GB", "MB"),
            ("hours", "minutes"),
            ("$", "€"),
            ("USD\n", rng.choice(["EUR ", "€", "USD "])),
            ("EUR ", "USD\n"),
        ):
            if a in sentence:
                return sentence.replace(a, b, 1)
    if choice == 2:  # add or drop a negation
        return (
            sentence.replace(" not ", " ")
            if " not " in sentence
            else sentence.replace(" are ", " are not ", 1)
        )
    if choice == 3:  # flip modality or comparison
        for a, b in (
            ("must", "may"),
            ("may", "must"),
            ("before", "after"),
            ("no more than", "at least"),
            ("never", "always"),
        ):
            if a in sentence:
                return sentence.replace(a, b, 1)
    if choice == 4:  # contraction
        return sentence.replace(" are not ", " aren't ").replace(" can be ", " can't be ")
    if choice == 5:  # unrelated invention
        return rng.choice(["The moon is made of cheese.", "Bonuses double every 3 quarters."])
    if choice == 6:  # whitespace and case noise
        return rng.choice(SPACES).join(sentence.split(" "))
    return sentence


def cite(rng: random.Random, n_passages: int, numeric: bool, ids: list[str]) -> str:
    k = rng.choice([1, 1, 1, 2, 3])
    picks = [rng.randint(1, n_passages + 2) for _ in range(k)]  # sometimes out of range
    if numeric:
        shape = rng.randrange(5)
        if shape == 0:
            return "[" + ", ".join(map(str, picks)) + "]"
        if shape == 1:
            return "".join(f"[{p}]" for p in picks)
        if shape == 2:
            return "【" + "; ".join(map(str, picks)) + "】"
        if shape == 3:
            digits = rng.choice(DIGIT_SETS)
            return "[" + ",".join("".join(digits[int(c)] for c in str(p)) for p in picks) + "]"
        return " ".join(f"[{p}]" for p in picks)
    names = [ids[p - 1] if p <= len(ids) else f"ghost{p}" for p in picks]
    shape = rng.randrange(4)
    if shape == 0:
        return " ".join(f"[chunk:{n}]" for n in names)
    if shape == 1:
        return "".join(f"【chunk:{n}】" for n in names)
    if shape == 2:
        return ", ".join(f"[ chunk : {n} ]" for n in names)
    return "".join(f"［chunk:{n}］" for n in names)


def generated_verify(rng: random.Random) -> list[dict[str, Any]]:
    out = []
    for i in range(GENERATED_VERIFY):
        n_passages = rng.randint(1, 5)
        joiner = rng.choice([" ", " ", " ", *DISPUTED])
        facts = [
            joiner.join(fact(rng) for _ in range(rng.randint(1, 3))) for _ in range(n_passages)
        ]
        style = rng.choice(["numeric", "tag"])
        ids = [rng.choice(["", f"doc{j}", f"c-{j}_x", f"ü{j}"]) for j in range(n_passages)]
        if len(set(i for i in ids if i)) != len([i for i in ids if i]):
            ids = [""] * n_passages
        passages = [
            Passage(
                text=t,
                id=ids[j],
                section=rng.choice(["", "", "Refunds > Item 7.2", "Pricing", "Leave policy"]),
            )
            for j, t in enumerate(facts)
        ]
        resolved = [p.id or f"p{j + 1}" for j, p in enumerate(passages)]
        if rng.random() < 0.08:
            answer = rng.choice(REFUSALS)
        else:
            parts = []
            for _ in range(rng.randint(1, 4)):
                source = rng.choice(facts)
                sentence = rng.choice([s for s in source.split(". ") if s])
                r = rng.random()
                if r < 0.5:
                    sentence = mutate(rng, sentence)
                elif r < 0.6:
                    sentence = rng.choice(COMMENTARY)
                elif r < 0.7:
                    sentence = f"{rng.choice(NOISE)} {sentence}"
                sentence = sentence.rstrip(".")
                if rng.random() < 0.15:  # an inner sentence break on disputed whitespace
                    sentence = sentence.replace(" ", f".{rng.choice(DISPUTED)}", 1)
                end = rng.choice([".", "", ". ", ".\n", " .", "." + rng.choice(DISPUTED)])
                space = rng.choice([" ", " ", " ", rng.choice(DISPUTED)])
                parts.append(
                    f"{sentence}{space}{cite(rng, n_passages, style == 'numeric', resolved)}{end}"
                )
            sep = rng.choice([" ", "\n", "\n\n", " ", "\n- ", *DISPUTED])
            answer = sep.join(parts)
            if rng.random() < 0.05:
                answer = rng.choice(NOISE) + " " + answer
            if rng.random() < 0.1:
                answer = rng.choice(DISPUTED) + answer + rng.choice(DISPUTED)
        question = rng.choice(
            [
                "",
                "",
                "",
                "Is 20 days within the window?",
                f"Can I get {number(rng)} days?",
                "What is the fee?",
            ]
        )
        options: dict[str, Any] = {"citation_style": style}
        if rng.random() < 0.15:
            options["max_stripped_ratio"] = rng.choice([0, 0.0, 0.25, 0.5, 1, 1.0, 0.999])
        if rng.random() < 0.15:
            options["min_lexical_overlap"] = rng.choice([0, 0.1, 0.5, 0.75, 1])
        if rng.random() < 0.01:
            options["max_stripped_ratio"] = rng.choice([1.5, -0.1])
        out.append(verify_record(f"generated:{i}", answer, passages, question, **options))
    return out


def generated_text(
    rng: random.Random, verify_records: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """normalize_citations, strip_citations, is_refusal and the numeric
    conversions on their own, over the generated answers plus extra shapes."""
    texts = (
        [r["input"]["answer"] for r in verify_records[:GENERATED_TEXT]]
        + REFUSALS
        + [
            "[sic] is not a citation [1].",
            "Sizes [1,2;3] and [ 4 ] and [99999999999999999999].",
            "Tags [chunk:a]  ,  [chunk:b] .",
            "【chunk: 甲 】 and 〔chunk:x〕 and ［chunk:y］",
            "[٣] and [𝟐] and [０]",
            *(f"{w}Refunds take 3 days{w}[chunk:a]{w},{w}done{w}.{w}" for w in DISPUTED),
            *(f"{w}INSUFFICIENT_CONTEXT{w}" for w in DISPUTED),
        ]
    )
    out = []
    for i, t in enumerate(texts):
        ids = ["a", "b", "c"][: 1 + i % 3]
        tagged = citations.numeric_to_tags(t, ids)
        out.append(
            {
                "kind": "text",
                "source": f"text:{i}",
                "input": {"text": t, "ids": ids},
                "output": {
                    "normalize_citations": citations.normalize_citations(t),
                    "strip_citations": citations.strip_citations(t),
                    "is_refusal": refusal.is_refusal(t),
                    "numeric_to_tags": tagged,
                    "tags_to_numeric": citations.tags_to_numeric(tagged, ids),
                },
            }
        )
    return out


# Words in other scripts: where Python and JavaScript could cut or lower-case
# a word differently (marks, NFKC, final sigma, dotted I, astral Han, numeric
# letters, half-width kana). Facts per language, mutated and mixed.
MULTILINGUAL_VERIFY = 400
MULTI_FACTS = [
    "ग्राहक {n} दिनों के भीतर धनवापसी का अनुरोध कर सकते हैं।",
    "कर्मचारियों को हर साल {n} दिन की छुट्टी मिलती है।",
    "வாடிக்கையாளர்கள் {n} நாட்களுக்குள் பணத்தைத் திரும்பப் பெறலாம்.",
    "客户可在{n}天内申请退款。",
    "国际订单的运费由买家承担，最多{n}美元。",
    "お客様は購入後{n}日以内に返金を申請できます。",
    "ｶｽﾀﾏｰｻﾎﾟｰﾄは{n}時間対応です。",
    "ลูกค้าสามารถขอคืนเงินได้ภายใน {n} วัน",
    "고객은 {n}일 이내에 환불을 요청할 수 있습니다.",
    "Kunden können innerhalb von {n} Tagen eine Rückerstattung beantragen.",
    "Los clientes pueden solicitar un reembolso en un plazo de {n} días.",
    "Les employés reçoivent une prime de {n} € après la période d'essai.",
    "Η ΕΤΑΙΡΕΙΑ ΔΙΝΕΙ {n} ΗΜΕΡΕΣ ΑΔΕΙΑΣ ΣΤΟΥΣ ΥΠΑΛΛΗΛΟΥΣ ΤΗΣ.",
    "İSTANBUL OFİSİ {n} ÇALIŞANA SAHİPTİR.",
    "DIE STRAẞE IST {n} KILOMETER LANG.",
    "Annual ﬁnancial ﬁlings are certiﬁed within {n} days.",
    "Ｔｈｅ ｑｕｏｔａ ｉｓ {n} ＧＢ per user.",
    "Storage grows by {n} m² per office, Ⅻ floors in total.",
    "العملاء يمكنهم طلب استرداد خلال {n} يومًا.",
    "הַלָּקוֹחוֹת יְכוֹלִים לְבַקֵּשׁ הֶחְזֵר תּוֹךְ {n} יָמִים.",
    "𠀀𠀁 archive holds {n} records 𪚥𪚥.",
    "Пользователи получают {n} ГБ хранилища бесплатно.",
    "I clienti possono richiedere un rimborso entro {n} giorni dall'acquisto.",
    "Os clientes podem pedir o reembolso em até {n} dias após a compra.",
    "Klanten kunnen binnen {n} dagen een terugbetaling aanvragen bij de winkel.",
    "Het kantoor van de stad is op maandag {n} uur gesloten.",
    "Los Angeles and La Paloma Cafe serve {n} tacos de pescado a day.",
    "El Encanto in Santa Barbara has {n} rooms and a view of the sea.",
    "Gli uffici della società sono chiusi {n} giorni.",
    "Das Büro ist von Berlin {n} Stunden entfernt.",
]


def _multi_variant(rng: random.Random, text: str) -> str:
    choice = rng.randrange(8)
    if choice == 0:
        return unicodedata.normalize("NFD", text)
    if choice == 1:
        return text.upper()
    if choice == 2:
        return text.lower()
    if choice == 3:  # drop or double a character inside a word
        i = rng.randrange(len(text))
        return text[:i] + text[i + 1 :] if rng.random() < 0.5 else text[:i] + text[i] + text[i:]
    if choice == 4:  # a mark with nothing to sit on
        return text.replace(" ", " \u0301", 1)
    return text


NAME_WORDS = [
    *("Brazil", "Brazilian", "Acme", "Rao", "NASA", "McKinsey", "O'Brien", "Smith-Jones", "II"),
    *("Zoë", "Zoe\u0308", "Émile", "İstanbul", "Ωμέγα", "ΟΔΟΣ", "Οδος", "Москва", "ﬁnance"),
    *(
        "Ｔｏｋｙｏ",
        "ǅungla",
        "December",
        "Mondays",
        "United",
        "Step",
        "The",
        "Al",
        "Straße",
        "𝐁𝐨𝐥𝐝",
    ),
    *("team", "office", "signed", "opened", "in", "with", "客户", "of", "report", "ग्राहक", "30"),
]
NAME_FILLERS = ["the", "team", "signed", "opened", "in", "with", "report", "for"]
NAME_JOINERS = [
    " ",
    " ",
    " ",
    " ",
    ", ",
    ": ",
    ' "',
    " (",
    ". ",
    "-",
    "’",
    " “",
    "\u3000",
    "\x1c",
    ":\x1c",
    ":\ufeff",
]


def generated_names(rng: random.Random) -> list[dict[str, Any]]:
    out = []
    for i in range(600):
        parts = [
            rng.choice(NAME_WORDS if rng.random() < 0.35 else NAME_FILLERS)
            for _ in range(rng.randint(0, 12))
        ]
        claim = "".join(w + rng.choice(NAME_JOINERS) for w in parts)
        evidence = " ".join(rng.choice(NAME_WORDS) for _ in range(rng.randint(0, 6)))
        if rng.random() < 0.3:
            evidence = rng.choice([evidence.upper(), evidence.lower()])
        rec = {"claim": claim, "evidence": evidence}
        unseen = names.unseen_names(claim, evidence)
        out.append({"kind": "names", "source": f"names:{i}", "input": rec, "output": unseen})
    # The hook itself: a rejected citation re-pointed, widened or stripped.
    people = ["Rao", "Mehta", "Émile", "Okafor"]
    for i in range(200):
        texts = [
            f"{rng.choice(['Dr ', 'The analyst '])}{rng.choice(people)} signed off on the "
            f"{rng.choice(['budget', 'protocol', 'revised protocol'])} in {rng.randint(2, 3)} days."
            for _ in range(rng.randint(1, 4))
        ]
        said = rng.choice(texts).rstrip(".").replace("Mehta", rng.choice(people))
        cites = "".join(f"[{rng.randint(1, len(texts))}]" for _ in range(rng.randint(1, 3)))
        out.append(
            verify_record(
                f"names:verify{i}",
                f"{said} {cites}.",
                passages_from_texts(texts),
                "",
                citation_style="numeric",
                checks=["names_in_evidence"],
            )
        )
    return out


FIGURE_VOCABULARY = """
zero one two three five nine ten eleven nineteen twenty thirty sixty ninety Two SIXTY Forty-Five
hundred thousand million billion hundreds and a half days weeks stars % $ often tenth
am pm AM p.m. a.m. P.M p.mx \u017fix \u0130 \u00e9 \U0001f600 \u0665 \u0664.0
4.0 4 4.00 4.50 4.5 2.0.1 1.2.0.0 3.10 1,200 1,200.0 60 12
5:00 17:00 17:0 9:75 24:10 0:30 12:30 17:00:30 11:0-21:30 5:0 05:00
"""
FIGURE_WORDS = FIGURE_VOCABULARY.split()
# Shapes too rare for the generator to reach by chance.
FIGURE_CASES = [
    "two thousand million",
    "two thousand five million",
    "one million two hundred thousand and six",
    "one million and a half",
    "ninety and a half",
    "two and a halfpenny",
    "four-and-a-half-star",
    "0 am, 0:30 pm, 13 pm",
    "ZERO AND TWO HUNDRED",
]
FIGURE_JOINERS = [" ", " ", " ", " ", "-", "  ", "\t", ", ", " and ", "\n", "\u00a0", "", ".", "_"]


def generated_figures(rng: random.Random) -> list[dict[str, Any]]:
    """How figures are read, and what the gate makes of rewritten ones."""
    out = []
    generated = [
        "".join(
            rng.choice(FIGURE_WORDS) + rng.choice(FIGURE_JOINERS) for _ in range(rng.randint(1, 8))
        )
        for _ in range(900)
    ]
    for i, text in enumerate(FIGURE_CASES + generated):
        # Python counts code points and JavaScript UTF-16 units, so compare the
        # text each figure covers and not its offsets.
        found = [[f.value, text[f.start : f.end], f.spelled] for f in numbers.scan(text)]
        output = {"figures": found, "stated": sorted(numbers.stated(text))}
        out.append(
            {"kind": "figures", "source": f"figures:{i}", "input": {"text": text}, "output": output}
        )
    same = [
        ("30 days", "thirty days", "30.0 days"),
        ("60 days", "sixty days", "60 weeks"),
        ("2 days", "two days", "two people"),
        ("5:00 pm", "17:00", "17:0"),
        ("5 a.m.", "5:00 AM", "05:00"),
        ("4.0 stars", "4 stars", "four stars"),
        ("4.5 stars", "four and a half stars", "4.50 stars"),
        ("2,500 seats", "two thousand five hundred seats", "2500 seats"),
    ]
    for i in range(300):
        rows = [rng.choice(same) for _ in range(rng.randint(1, 3))]
        texts = [
            f"The hall on level {chr(65 + j)} lists {rng.choice(r)}." for j, r in enumerate(rows)
        ]
        said = " and ".join(
            rng.choice(rng.choice([rows[0], *rows, rng.choice(same)])) for _ in "ab"
        )
        cites = "".join(f"[{rng.randint(1, len(texts))}]" for _ in range(rng.randint(1, 3)))
        out.append(
            verify_record(
                f"figures:verify{i}",
                f"The hall lists {said} {cites}.",
                passages_from_texts(texts),
                rng.choice(["", "", "", "Is it sixty days?", "Open at 5 pm?"]),
                citation_style="numeric",
            )
        )
    return out


# Every branch of the pleasantry wording, and near misses that must be checked.
PLEASANTRIES = [
    "Sure, I can help you with that!",
    "Certainly! I will help",
    "Of course, I'll help you.",
    "ABSOLUTELY I’D BE GLAD TO HELP WİTH THIS",
    "I hope this helps!",
    "Hope that answers your question",
    "Let me know if you have any questions.",
    "Please let me know if you need any further clarification!!",
    "Let me know if you have any more questions or need further clarification.",
    "Let me know if you need more help or if there's anything else I can help with.",
    "If you have any additional questions or concerns, please let me know.",
    "If you have any other questions feel free to ask",
    "Feel free to ask",
    "Please feel free to ask if you have any further questions.",
    "I hope this helps you",
    "I hope this helps?",
    "Sure, I can help you with that refund.",
    "Sure I'd help",
    "Let me know if you need help.",
    "Refunds take 30 days, I hope this helps!",
    "- I hope this helps!",
]


def unit_pairs() -> list[dict[str, Any]]:
    """Every spelling of every unit, against its own unit and the next one."""
    groups = list(units._UNIT_GROUPS.items())
    out = []
    for g, (name, spellings) in enumerate(groups):
        for i, said in enumerate(spellings):
            hyphen = "-" if i % 2 else " "
            for other in (spellings[0], groups[(g + 1) % len(groups)][1][-1]):
                passage = f"The item measures 40{hyphen}{other} overall."
                out.append(
                    verify_record(
                        f"units:{name}.{i}",
                        f"The item measures 40 {said} overall [1].",
                        passages_from_texts([passage]),
                        "",
                    )
                )
    return out


def pleasantries() -> list[dict[str, Any]]:
    fact = "Refunds take 30 days"
    out = []
    for i, text in enumerate(PLEASANTRIES):
        for j, spaced in enumerate(
            [text, *(text.replace(" ", ws).rstrip() + ws for ws in DISPUTED), text.lower()]
        ):
            for k, answer in enumerate([f"{spaced} [1]", f"{fact} [1]. {spaced}\n{fact} [1]."]):
                source = f"pleasantry:{i}.{j}.{k}"
                out.append(verify_record(source, answer, passages_from_texts([f"{fact}."]), ""))
    return out


def stopword_lists() -> list[dict[str, Any]]:
    """Pin the function-word lists, so a typo in either port fails parity."""
    lists = {
        "english": sorted(stopwords.ENGLISH),
        "other_languages": sorted(stopwords.OTHER_LANGUAGES),
    }
    return [{"kind": "stopwords", "source": "constants:stopwords", "input": {}, "output": lists}]


def generated_multilingual(rng: random.Random) -> list[dict[str, Any]]:
    out = []
    for i in range(MULTILINGUAL_VERIFY):
        n_passages = rng.randint(1, 3)
        templates = [rng.choice(MULTI_FACTS) for _ in range(n_passages)]
        figures = [number(rng) for _ in range(n_passages)]
        texts = [t.format(n=f) for t, f in zip(templates, figures, strict=True)]
        passages = passages_from_texts([_multi_variant(rng, t) for t in texts])
        parts = []
        for _ in range(rng.randint(1, 3)):
            j = rng.randrange(n_passages)
            r = rng.random()
            if r < 0.5:
                sentence = texts[j]
            elif r < 0.7:  # another figure
                sentence = templates[j].format(n=number(rng))
            elif r < 0.85:  # another language's fact
                sentence = rng.choice(MULTI_FACTS).format(n=figures[j])
            else:
                sentence = _multi_variant(rng, texts[j])
            sentence = sentence.rstrip(".。।")
            cited = rng.choice([j + 1, j + 1, rng.randint(1, n_passages + 1)])
            parts.append(f"{sentence} [{cited}]{rng.choice(['.', '。', '।', ''])}")
        answer = rng.choice([" ", "\n", ""]).join(parts)
        question = rng.choice(["", "", texts[0][:12], "返金は何日以内ですか？"])
        out.append(verify_record(f"multilingual:{i}", answer, passages, question))
    return out


# --------------------------------------------------------------------- main


def build() -> str:
    records = from_benchmarks() + from_tests()
    generated = generated_verify(random.Random(SEED))
    records += generated
    records += generated_text(random.Random(SEED + 1), generated)
    records += generated_multilingual(random.Random(SEED + 2))
    records += stopword_lists()
    records += generated_names(random.Random(SEED + 3))
    records += generated_figures(random.Random(SEED + 4))
    records += pleasantries()
    records += unit_pairs()
    seen: set[str] = set()
    lines = []
    for r in records:
        key = json.dumps([r["kind"], r["input"]], sort_keys=True, ensure_ascii=False)
        if key in seen:
            continue
        seen.add(key)
        lines.append(json.dumps(r, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="fail if golden.jsonl is stale")
    args = parser.parse_args()
    text = build()
    count = text.count("\n")
    if args.check:
        current = GOLDEN.read_bytes().decode("utf-8") if GOLDEN.exists() else ""
        if current != text:
            print(
                "parity/golden.jsonl is out of date: the Python library's verdicts changed. "
                "Run `python parity/generate.py`, then make the TypeScript tests pass.",
                file=sys.stderr,
            )
            return 1
        print(f"golden.jsonl is current ({count} records)")
        return 0
    GOLDEN.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {GOLDEN.name}: {count} records")
    return 0


if __name__ == "__main__":
    sys.exit(main())
