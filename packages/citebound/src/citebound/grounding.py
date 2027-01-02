"""The deterministic grounding gate: the last check before a reader.

An LLM judge can be wrong. This adds deterministic string checks; they can
also miss errors and do not establish semantic entailment.
It answers one question per sentence: is there a retrieved passage that
actually supports this, and is the sentence pointing at it?

Three outcomes per sentence:

* supported by the passages it cites           -> kept as written
* supported by a DIFFERENT retrieved passage   -> citation repaired to that one
* supported by nothing retrieved               -> stripped

If more than ``max_stripped_ratio`` of the sentences are stripped the answer
is untrustworthy and the verdict is ``ok=False``: refuse, or repair upstream.

An English operator guard also rejects explicit polarity changes when the
claim and an evidence sentence have matching normalized content anchors.
A unit guard rejects a passage that quotes the claim's own figure with a
different unit, so "3 days" cannot support "3 months". Both apply to the
original citations and to candidate citation repairs.

What this deliberately does NOT do is judge semantic entailment. Lexical
overlap is a weak signal, and a deterministic checker that tried to be clever
about paraphrase would produce false refusals on good answers. Entailment is
a judge's job; this gate catches claims with no evidentiary basis at all, and
makes sure every citation points where it says it does. In particular:
**every number in a claim must appear in a passage that claim cites.** For a
system answering questions about refund windows, notice periods and limits,
a plausible-but-wrong number is the most damaging thing it can say.

One sentence shape is an explicit exception to "every claim needs lexical
support": a blanket statement that no answer is available, such as "unable to
answer based on given passages", or a bare pointer to citations with no
assertion at all, such as "(Passages 1, 2, 3)". Neither names anything
specific the evidence supposedly lacks, so neither can be a false claim about
evidence coverage; stripping them punishes a model for honestly admitting it
has nothing to add. This gate accepts such a sentence outright rather than
discarding it the way a true lead-in is discarded, so the reader still sees
it. A sentence naming a SPECIFIC absent topic - "the passages do not mention
pricing" - is deliberately NOT included here, even though it reads the same
way: measured against real labelled data, models also use that exact wording
to falsely deny that the evidence covers something it actually does, and
lexical overlap cannot tell a true denial from a false one. A sentence
carrying any digit is never accepted this way either: a number is the single
highest-stakes thing this gate exists to check, so a figure can never ride
through on the back of surrounding meta-language.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from .citations import (
    CITATION_RE,
    CitationStyle,
    normalize_citations,
    numeric_to_tags,
    tags_to_numeric,
)
from .numbers import Need, missing, needed, stated
from .passages import Passage, _with_ids
from .polarity import PolarityGuard, statement
from .refusal import RefusalReason, is_refusal, refusal_text
from .stopwords import ENGLISH, OTHER_LANGUAGES, STOPWORDS
from .units import UnitGuard, figures
from .words import words

# Refuse only if MOST of the answer is ungrounded. A single weak sentence in an
# otherwise-cited answer is stripped and the rest still ships.
MAX_STRIPPED_RATIO = 0.50

# Fraction of a claim's content words that must appear in its evidence. Low on
# purpose: see the module docstring.
MIN_LEXICAL_OVERLAP = 0.25

# A "sentence" that is only whitespace before its citation has no claim to
# falsify, so a degenerate generation (bare tags, no content) would sail
# through. Require at least this many real words to count as a claim.
MIN_WORDS_PER_SENTENCE = 2

# Markdown list markers. Stripped before numbers are extracted, so "1. The
# window is 30 days" is not read as a factual claim about the number one.
_LIST_MARKER_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
# What may sit between two tags for them to be one group: whitespace and the
# punctuation a model puts around stacked tags ("[a] [b]", "[a], [b].").
_BETWEEN_TAGS_RE = re.compile(r"^[\s.,;:]*$")
# A sentence ends at terminal punctuation followed by whitespace, or at a line
# break (list items and table rows are claims in their own right).
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
# A passage id written INTO the prose rather than inside a tag: "the table in
# chunk a63a..._p0_s27_c0 lists...". Its digits would otherwise be read as
# figures the evidence must contain, and it means nothing to a reader anyway.
_CHUNK_REF_RE = re.compile(r"(?:\bchunks?\s*)?[\w-]*_(?:p\d+_)?s\d+_c\d+\b|(?<![\w])_c\d+\b")
_EMPTY_PARENS_RE = re.compile(r"\(\s*[,;\s]*\)")

# Each alternative is a wording that makes NO topic-specific claim about what
# the evidence does or doesn't cover - only a blanket statement that no answer
# is available. That distinction was reached empirically, not assumed: an
# earlier, broader draft of this pattern also matched "the passages do not
# provide X" for a named X (pricing, a procedure, a date). Measured against
# RAGTruth's labels, four marked hallucinations used exactly that wording to
# FALSELY deny that the evidence covers something it actually does, and lexical
# overlap could not separate those from genuine true denials (both ranged
# 0.06-0.40 on their own topic words). A claim naming a specific absent fact is
# a real, falsifiable claim about evidence coverage, even if this gate cannot
# verify it; only a claim that names nothing specific is safe to accept
# outright. "Based on the passages, X happens" is excluded for the same
# reason: X is a checkable claim, and only its citation attribution mentions
# the evidence.
_EVIDENCE_COMMENTARY_RE = re.compile(
    r"\b(?:"
    r"(?:unable|not\s+able|cannot|can\s+not|can'?t)\s+(?:to\s+)?answer\b.*?\b"
    r"(?:passages?|context|documents?|information)"
    r"|(?:may\s+not|do(?:es)?\s+not|don'?t|doesn'?t)\s+have\s+"
    r"(?:all\s+the\s+|sufficient\s+|enough\s+|complete\s+)?(?:necessary\s+)?information"
    r"\s+to\s+answer\s+the\s+question\b"
    r")",
    re.IGNORECASE,
)
# A sentence that is nothing but a pointer to its own citations - "(Passages 1,
# 2, and 3)" - rather than any assertion. Full-string anchored so this can
# never match a real sentence that merely happens to end in a parenthetical.
_BARE_CITATION_RE = re.compile(
    r"^\(?(?:see\s+)?passages?\s+\d+(?:\s*(?:,\s*and|,|and|-|to)\s*\d+)*\)?\.?$", re.IGNORECASE
)
_HAS_DIGIT_RE = re.compile(r"\d")
# Chat pleasantries: "Sure, I can help you with that!", "I hope this helps!".
# The whole sentence must match and every word is fixed, so there is no slot
# for a topic. "I hope these suggestions help you find the updates you are
# looking for" is left out on purpose: RAGTruth's annotators marked it.
_QUESTIONS = r"any\s+(?:(?:other|further|more|additional)\s+)?questions"
_PLEASANTRY_RE = re.compile(
    r"(?:"
    r"(?:sure|certainly|absolutely|of\s+course)[,!.]?\s+"
    r"i(?:\s+can|\s+will|['’]ll|['’]d\s+be\s+(?:happy|glad)\s+to)\s+help"
    r"(?:\s+you)?(?:\s+with\s+(?:this|that))?"
    r"|(?:i\s+)?hope\s+(?:this|that|it)\s+(?:helps|answers\s+your\s+question)"
    r"|(?:please\s+)?let\s+me\s+know\s+if\s+you\s+"
    rf"(?:have\s+{_QUESTIONS}|need\s+(?:any\s+)?(?:further|more)\s+(?:help|assistance|clarification))"
    r"(?:\s+or\s+(?:need\s+further\s+clarification"
    r"|if\s+there['’]s\s+anything\s+else\s+i\s+can\s+help\s+with))?"
    rf"|if\s+you\s+have\s+{_QUESTIONS}(?:\s+or\s+concerns)?,?\s+"
    r"(?:please\s+)?(?:feel\s+free\s+to\s+ask|let\s+me\s+know)"
    rf"|(?:please\s+)?feel\s+free\s+to\s+ask(?:\s+if\s+you\s+have\s+{_QUESTIONS})?"
    r")[.!]*",
    re.IGNORECASE,
)


# A caller's own test of a claim against the evidence it rests on: an NLI
# model, an LLM judge, a business rule. False rejects the claim.
Check = Callable[[str, str], bool]


class ClaimStatus(str, Enum):
    SUPPORTED = "supported"  # kept, cited passages support it
    REPAIRED = "repaired"  # kept, citation re-pointed to the passage that supports it
    STRIPPED = "stripped"  # removed, nothing retrieved supports it

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Claim:
    """One sentence of the answer and what happened to it."""

    text: str
    status: ClaimStatus
    cited: tuple[str, ...]  # passage ids the model cited for it
    supported_by: tuple[str, ...]  # passage ids that actually support it (empty if stripped)
    unsupported_numbers: tuple[str, ...] = ()  # figures no cited passage contained


@dataclass(frozen=True)
class Verdict:
    """What the gate decided. ``ok`` is the one bit that matters; the rest explains it."""

    ok: bool
    answer: str  # the supported subset, re-cited; empty when nothing survived
    claims: tuple[Claim, ...]
    stripped_ratio: float
    cited_ids: tuple[str, ...]  # passages the surviving answer rests on, first-seen order
    repaired_citations: int
    refusal: RefusalReason | None  # set when ok is False, or when the model refused
    is_refusal: bool = False  # the model itself said the evidence was insufficient

    @property
    def stripped(self) -> tuple[Claim, ...]:
        return tuple(c for c in self.claims if c.status is ClaimStatus.STRIPPED)

    @property
    def passed(self) -> bool:
        """True when a verified answer exists. False for refusals of any kind."""
        return self.ok and not self.is_refusal and bool(self.answer.strip())

    def safe_text(self) -> str:
        """The verified answer, or refusal prose generated from the reason code.

        Never the rejected draft: that is the one text the gate just decided
        it could not stand behind.
        """
        if self.passed:
            return self.answer
        return refusal_text(self.refusal or RefusalReason.UNVERIFIABLE_ANSWER)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view of the verdict: plain strings, lists and numbers.

        The same shape the CLI prints with ``--json`` and the playground
        renders, so a verdict logged from any of them reads the same.
        """
        d = asdict(self, dict_factory=_json_dict)
        d["refusal"] = self.refusal.value if self.refusal else None
        d["passed"] = self.passed
        d["safe_text"] = self.safe_text()
        return d


def _json_dict(items: list[tuple[str, Any]]) -> dict[str, Any]:
    """``asdict`` factory: tuples become lists and enums their values."""
    out: dict[str, Any] = {}
    for k, v in items:
        if isinstance(v, tuple):
            v = list(v)
        elif isinstance(v, Enum):
            v = v.value
        out[k] = v
    return out


@dataclass
class _Options:
    max_stripped_ratio: float = MAX_STRIPPED_RATIO
    min_lexical_overlap: float = MIN_LEXICAL_OVERLAP
    question_numbers: set[str] = field(default_factory=set)
    # Each passage's content words and figures, read once per call to verify.
    evidence: dict[str, tuple[set[str], set[str]]] = field(default_factory=dict)

    def read(self, passage: Passage) -> tuple[set[str], set[str]]:
        found = self.evidence.get(passage.id)
        if found is None:
            found = (_content_terms(passage.evidence), stated(passage.evidence))
            self.evidence[passage.id] = found
        return found


# ------------------------------------------------------------------ helpers


def _content_terms(text: str) -> set[str]:
    return {w.lower() for w in words(text) if w.lower() not in ENGLISH}


def _claim_terms(text: str) -> set[str]:
    """A claim's content words, without the function words of its language.

    A claim with more of another language's function words than English ones
    loses those too. English claims lose only the English list, exactly as
    before, so a foreign phrase quoted in English ("pico de gallo", "C'est
    Cheese", "al-Qaeda") keeps its words. Only the claim's side needs this:
    overlap is the share of the claim's words found in the evidence.
    """
    found = [w.lower() for w in words(text)]
    english = sum(w in ENGLISH for w in found)
    other = sum(w in OTHER_LANGUAGES for w in found)
    drop = ENGLISH if english >= other else STOPWORDS
    return {w for w in found if w not in drop}


def _overlap(claim_terms: set[str], passage: Passage, opt: _Options) -> float:
    terms, _ = opt.read(passage)
    if not terms or not claim_terms:
        return 0.0
    return len(claim_terms & terms) / len(claim_terms)


def _without_chunk_refs(sentence: str) -> str:
    text = _CHUNK_REF_RE.sub(" ", sentence)
    text = _EMPTY_PARENS_RE.sub("", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _asserts_nothing(sentence: str) -> bool:
    """A lead-in ("The main ones are:"), a pleasantry, or too short to be a claim."""
    text = sentence.strip()
    return (
        text.endswith(":")
        or len(words(text)) < MIN_WORDS_PER_SENTENCE
        or _PLEASANTRY_RE.fullmatch(text) is not None
    )


def _is_evidence_commentary(sentence: str) -> bool:
    """Is this a blanket admission of no answer, naming no specific topic?

    "Unable to answer based on given passages" and "(Passages 1, 2, 3)" assert
    nothing checkable, so stripping them punishes a model for honestly
    admitting it has nothing to add. Unlike a lead-in, a matching sentence is
    kept, not discarded, since it still carries information the reader should
    see.

    Deliberately narrower than "any sentence reporting on the evidence":
    "the passages do not mention pricing" names a specific absent topic, which
    IS a falsifiable claim about coverage, just one this gate cannot verify.
    Measured against RAGTruth's labels, models use that wording both honestly
    and to falsely deny covered information, and lexical overlap could not
    separate the two (see the module docstring). Only a sentence that names
    nothing specific is safe to accept outright.

    A sentence carrying any digit is excluded even if the wording matches: a
    number is the one thing this gate always checks, so no figure may ride
    through on the back of surrounding meta-language. The bare-citation
    pattern is the one exception, since its only digits are passage indices
    inside a full-string match that admits nothing else to hide behind them.
    """
    if _BARE_CITATION_RE.match(sentence.strip()):
        return True
    if _HAS_DIGIT_RE.search(sentence):
        return False
    return bool(_EVIDENCE_COMMENTARY_RE.search(sentence))


def cited_units(answer: str) -> list[tuple[str, list[str]]]:
    """Pair each GROUP of citation tags with the text before it.

    Consecutive tags are one group: "...decisions. [a] [b] [c]" means these
    three passages together support what came before, which is how a summary
    drawing on several passages is naturally cited. Walking tag to tag means a
    period inside the text (an abbreviation, a decimal) can never make a tag
    unparseable, and every character before the last tag is accounted for.
    """
    units: list[tuple[str, list[str]]] = []
    pos = 0
    for m in CITATION_RE.finditer(answer):
        between = answer[pos : m.start()]
        if units and _BETWEEN_TAGS_RE.match(between):
            if m.group(1) not in units[-1][1]:
                units[-1][1].append(m.group(1))
        else:
            units.append((between, [m.group(1)]))
        pos = m.end()
    return units


def _sentences(text: str) -> list[str]:
    """The individual claims before a citation group, each checked on its own.

    Scoring a whole cited paragraph as one unit would let an invented sentence
    ride along inside an otherwise-true paragraph, diluted by its neighbours.
    A fragment too short to be a claim ("e.g.", "No.") is joined to the next
    piece rather than scored.
    """
    text = text.strip().lstrip(".!?").strip()
    out: list[str] = []
    carry = ""
    for piece in _SENTENCE_SPLIT_RE.split(text):
        piece = piece.strip()
        if not piece:
            continue
        if carry:
            piece = f"{carry} {piece}"
        if len(words(piece)) < MIN_WORDS_PER_SENTENCE:
            carry = piece
            continue
        carry = ""
        out.append(piece)
    if carry and out:
        out[-1] = f"{out[-1]} {carry}"
    return out


def _supported_by_group(
    claim_terms: set[str],
    claim_numbers: frozenset[Need],
    passages: Sequence[Passage],
    opt: _Options,
) -> bool:
    """Do the passages this claim cites, taken together, support it?

    Together, because that is what citing several passages asserts: the
    "90-day pilot" may come from one and "ISO 27001" from another. Every
    figure must still appear in something the claim actually cites.
    """
    if not passages or not claim_terms:
        return False
    evidence_terms: set[str] = set()
    evidence_numbers: set[str] = set()
    for p in passages:
        terms, figures_stated = opt.read(p)
        evidence_terms |= terms
        evidence_numbers |= figures_stated
    if len(claim_terms & evidence_terms) / len(claim_terms) < opt.min_lexical_overlap:
        return False
    return not missing(claim_numbers, evidence_numbers | opt.question_numbers)


def _minimal_support(
    claim_terms: set[str],
    claim_numbers: frozenset[Need],
    passages: Sequence[Passage],
    opt: _Options,
) -> list[Passage] | None:
    """The smallest set of these passages that together support the claim.

    A group cited after a paragraph applies to every sentence in it, but each
    sentence should keep only the passages it rests on, so a reader who clicks
    a citation lands on text about THAT sentence. Greedy: take the passage
    that supplies the most missing figures, then the most new words, until
    the claim is supported. Deterministic, and exact for the two or three
    passages a sentence cites in practice.
    """
    if not _supported_by_group(claim_terms, claim_numbers, passages, opt):
        return None
    needed_numbers = missing(claim_numbers, opt.question_numbers)
    evidence = {p.id: opt.read(p) for p in passages}
    chosen: list[Passage] = []
    covered_terms: set[str] = set()
    remaining = list(passages)
    while not _supported_by_group(claim_terms, claim_numbers, chosen, opt):
        best = max(
            remaining,
            key=lambda p: (
                -len(missing(needed_numbers, evidence[p.id][1])),
                len((claim_terms - covered_terms) & evidence[p.id][0]),
            ),
        )
        chosen.append(best)
        remaining.remove(best)
        covered_terms |= evidence[best.id][0] & claim_terms
        needed_numbers = missing(needed_numbers, evidence[best.id][1])
    return chosen


def _best_supporting(
    claim_terms: set[str],
    claim_numbers: frozenset[Need],
    candidates: Sequence[Passage],
    opt: _Options,
    sentence: str,
    checks: Sequence[Check],
) -> Passage | None:
    """The retrieved passage that best supports this claim, or None.

    Reached only after the cited passages have failed. Highest overlap wins,
    because a reader will click the citation expecting to read exactly that.
    """
    supporting = [
        p for p in candidates if _supported_by_group(claim_terms, claim_numbers, [p], opt)
    ]
    supporting.sort(key=lambda p: _overlap(claim_terms, p, opt), reverse=True)  # stable: first wins
    return next((p for p in supporting if _passes(sentence, [p], checks)), None)


def _passes(sentence: str, support: Sequence[Passage], checks: Sequence[Check]) -> bool:
    evidence = "\n\n".join(p.evidence for p in support)
    for check in checks:
        result = check(sentence, evidence)
        # A score or an un-awaited coroutine is truthy, and would approve
        # every claim without anyone noticing.
        if not isinstance(result, bool):
            raise TypeError(f"a check must return True or False, not {type(result).__name__}")
        if not result:
            return False
    return True


# --------------------------------------------------------------------- gate


def verify(
    answer: str,
    passages: Sequence[Passage],
    question: str = "",
    *,
    citation_style: CitationStyle = "tag",
    max_stripped_ratio: float = MAX_STRIPPED_RATIO,
    min_lexical_overlap: float = MIN_LEXICAL_OVERLAP,
    checks: Sequence[Check] = (),
) -> Verdict:
    """Check an answer against the passages it was generated from.

    ``question`` matters: numbers echoed from it are not fabrications. "Is 20
    days within the window?" invites an answer that restates 20 while the
    evidence contains only 30, and stripping that would refuse a correct answer.

    ``citation_style="numeric"`` reads ``[1]``, ``[2, 3]`` as 1-based positions
    in ``passages`` and writes the verified answer back in that style.

    ``checks`` adds your own tests, such as an NLI model, an LLM judge or
    ``names_in_evidence``. Each is called as ``check(claim, evidence)`` and only
    on claims that already passed the built-in ones, so it can reject a claim
    but never rescue one. A rejected claim is tried against the other retrieved
    passages, then stripped. An exception from a check propagates.

    Thresholds must be finite numbers in [0, 1]; invalid options raise
    ``ValueError`` before verification. Even at ``max_stripped_ratio=1``,
    at least one claim must survive for the answer to pass.
    """
    gate = Gate(
        passages,
        question,
        citation_style=citation_style,
        max_stripped_ratio=max_stripped_ratio,
        min_lexical_overlap=min_lexical_overlap,
        checks=checks,
    )
    text = gate.with_tags(answer)
    if is_refusal(text):
        return refused()
    for prose, tag_ids in cited_units(text):
        gate.add(prose, tag_ids)
    return gate.verdict()


class Gate:
    """One answer's checking in progress: cited units go in, a verdict comes out.

    ``verify`` hands it a whole answer and ``VerifiedStream`` hands it one that
    is still being written, so the two cannot disagree.
    """

    def __init__(
        self,
        passages: Sequence[Passage],
        question: str,
        *,
        citation_style: CitationStyle,
        max_stripped_ratio: float,
        min_lexical_overlap: float,
        checks: Sequence[Check],
    ) -> None:
        if citation_style not in ("tag", "numeric"):
            raise ValueError("citation_style must be 'tag' or 'numeric'")
        for name, value in (
            ("max_stripped_ratio", max_stripped_ratio),
            ("min_lexical_overlap", min_lexical_overlap),
        ):
            # The bounded comparison rejects NaN/infinities as well as out-of-range
            # values without coercing strings, booleans or other caller mistakes.
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not 0 <= value <= 1
            ):
                raise ValueError(f"{name} must be a finite number between 0 and 1")
        self._passages = _with_ids(passages)
        self._ids = [p.id for p in self._passages]
        self._by_id = {p.id: p for p in self._passages}
        self._numeric = citation_style == "numeric"
        self._opt = _Options(max_stripped_ratio, min_lexical_overlap, stated(question))
        self._checks = checks
        self._polarity_guard = PolarityGuard()
        self._unit_guard = UnitGuard()
        self._claims: list[Claim] = []
        self._kept: list[str] = []
        self._cited_ids: list[str] = []
        self._stripped = self._repaired = self._total = 0

    def with_tags(self, answer: str) -> str:
        """The answer with every citation as ``[chunk:<passage id>]``."""
        text = normalize_citations(answer)
        return numeric_to_tags(text, self._ids) if self._numeric else text

    def add(self, prose: str, tag_ids: Sequence[str]) -> list[str]:
        """Check the sentences before one citation group. Returns the ones kept, re-cited."""
        before = len(self._kept)
        self._check(prose, tag_ids)
        return self._kept[before:]

    def verdict(self) -> Verdict:
        if self._total == 0:
            # No citations, or nothing but lead-ins, pleasantries and passage
            # references: no claim was made that anything stands behind. Fail closed.
            return _failed(tuple(self._claims), 1.0)
        ratio = self._stripped / self._total
        ok = bool(self._kept) and ratio <= self._opt.max_stripped_ratio
        return Verdict(
            ok=ok,
            # A failed verdict carries no text at all. The surviving sentences are
            # still in ``claims`` for diagnosis, but handing back a partial answer
            # the gate just judged untrustworthy invites a caller to ship it.
            answer=". ".join(self._kept) + "." if ok else "",
            claims=tuple(self._claims),
            stripped_ratio=ratio,
            cited_ids=tuple(self._cited_ids),
            repaired_citations=self._repaired,
            refusal=None if ok else RefusalReason.UNVERIFIABLE_ANSWER,
        )

    def _keep(
        self,
        text: str,
        prose: str,
        status: ClaimStatus,
        tag_ids: Sequence[str],
        support: Sequence[Passage],
    ) -> None:
        tags = " ".join(f"[chunk:{p.id}]" for p in support)
        cited = f"{prose} {tags}".rstrip()
        self._kept.append(tags_to_numeric(cited, self._ids) if self._numeric else cited)
        self._claims.append(Claim(text, status, tuple(tag_ids), tuple(p.id for p in support)))
        for p in support:
            if p.id not in self._cited_ids:
                self._cited_ids.append(p.id)

    def _check(self, prose: str, tag_ids: Sequence[str]) -> None:
        # Tags naming passages that were never retrieved are fabricated; they
        # cannot support anything, so they simply drop out of the group.
        cited = [self._by_id[i] for i in tag_ids if i in self._by_id]
        sentences = _sentences(prose)
        if not sentences:
            # Too sparse for `_sentences` to keep at all (fewer than
            # MIN_WORDS_PER_SENTENCE words in the whole unit): still worth one
            # more check before giving up on it, since "(Passage 1)" is
            # exactly this sparse and is legitimate evidence commentary.
            candidate = prose.strip(" .,;:\n\t")
            if _is_evidence_commentary(candidate):
                self._accept_commentary(candidate, tag_ids, cited)
                return
            self._total += 1
            self._stripped += 1  # degenerate: tags with nothing to stand behind
            self._claims.append(Claim(candidate, ClaimStatus.STRIPPED, tuple(tag_ids), ()))
            return

        for raw in sentences:
            sentence = _without_chunk_refs(raw)
            if _is_evidence_commentary(sentence):
                self._accept_commentary(sentence.rstrip(".").strip(), tag_ids, cited)
                continue
            if _asserts_nothing(sentence):
                continue  # not a claim; counts neither for nor against
            self._total += 1
            plain = _LIST_MARKER_RE.sub("", sentence)
            terms = _claim_terms(sentence)
            polarity = statement(plain)
            quoted = figures(plain)
            numbers = needed(plain, quoted)
            eligible = [
                p
                for p in cited
                if self._polarity_guard.allows(polarity, p) and self._unit_guard.allows(quoted, p)
            ]
            support = _minimal_support(terms, numbers, eligible, self._opt)
            if support is not None and not _passes(sentence, support, self._checks):
                # The smallest support may leave out a cited passage that
                # holds what the check looks for, so ask about all of them.
                whole = len(eligible) > len(support) and _passes(sentence, eligible, self._checks)
                support = eligible if whole else None
            status = ClaimStatus.SUPPORTED
            if support is None:
                # The passages it cites do not support it (or were never
                # retrieved). Before stripping, look for one that does, and
                # re-point the citation so that clicking it lands on the
                # claim. Accepting the sentence with its wrong tag would read
                # fine and break the moment anyone checked.
                eligible = [
                    p
                    for p in self._passages
                    if self._polarity_guard.allows(polarity, p)
                    and self._unit_guard.allows(quoted, p)
                ]
                found = _best_supporting(
                    terms, numbers, eligible, self._opt, sentence, self._checks
                )
                if found is None:
                    self._stripped += 1
                    known = self._opt.question_numbers | _all_numbers(cited, self._opt)
                    absent = tuple(sorted({n.value for n in missing(numbers, known)}))
                    self._claims.append(
                        Claim(sentence, ClaimStatus.STRIPPED, tuple(tag_ids), (), absent)
                    )
                    continue
                support = [found]
                status = ClaimStatus.REPAIRED
                self._repaired += 1

            # In retrieval order, not the order the greedy cover found them,
            # so "[1][2]" never comes out as "[2][1]" for the same evidence.
            support.sort(key=lambda p: self._ids.index(p.id))
            self._keep(sentence, sentence.rstrip(".").strip(), status, tag_ids, support)

    def _accept_commentary(
        self, text: str, tag_ids: Sequence[str], cited: Sequence[Passage]
    ) -> None:
        # Accepted outright: see _is_evidence_commentary. Kept, with whatever
        # it was originally cited with, never verified against evidence
        # content, since there is none to check it against.
        self._total += 1
        self._keep(text, text, ClaimStatus.SUPPORTED, tag_ids, cited)


def refused() -> Verdict:
    """The model itself said the evidence was insufficient."""
    return Verdict(
        ok=True,
        answer="",
        claims=(),
        stripped_ratio=0.0,
        cited_ids=(),
        repaired_citations=0,
        refusal=RefusalReason.INSUFFICIENT_EVIDENCE,
        is_refusal=True,
    )


def _all_numbers(passages: Sequence[Passage], opt: _Options) -> set[str]:
    out: set[str] = set()
    for p in passages:
        out |= opt.read(p)[1]
    return out


def _failed(claims: tuple[Claim, ...], ratio: float) -> Verdict:
    return Verdict(
        ok=False,
        answer="",
        claims=claims,
        stripped_ratio=ratio,
        cited_ids=(),
        repaired_citations=0,
        refusal=RefusalReason.UNVERIFIABLE_ANSWER,
    )
