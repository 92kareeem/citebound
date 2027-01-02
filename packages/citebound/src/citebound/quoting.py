"""Show the reader where a claim comes from: the sentence, not just the document.

    for claim in verdict.claims:
        for quote in quotes(claim, passages):
            highlight(quote.passage_id, quote.start, quote.end)

``verify`` decides whether a passage supports a claim. This finds the sentence
of that passage to show for it. It shares the gate's limits: it goes by figures
and words, not meaning.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from urllib.parse import quote as percent_encoded

from .grounding import (
    _LIST_MARKER_RE,
    _SENTENCE_SPLIT_RE,
    MIN_WORDS_PER_SENTENCE,
    Claim,
    _claim_terms,
    _content_terms,
    _is_evidence_commentary,
)
from .numbers import missing, needed, stated
from .passages import Passage, _numbered
from .units import figures
from .words import words

# A longer quote is linked by its ends, which also survives a footnote mark or
# a line break in the middle of it.
_LONGEST_WHOLE_LINK = 300
_WORDS_AT_EACH_END = 5


@dataclass(frozen=True)
class Quote:
    """A sentence of a passage that stands behind a claim."""

    passage_id: str
    text: str  # exactly passage.text[start:end]
    start: int
    end: int
    match: float  # share of the claim's content words found in it, 0 to 1
    url: str = ""  # opens the source at this text, when ``Passage.source`` is a web address


def quotes(claim: Claim, passages: Sequence[Passage]) -> tuple[Quote, ...]:
    """The sentences that best show the claim, from the passages that support it.

    One sentence per supporting passage, and another for each figure the first
    one lacks. In reading order. Empty for a claim that was removed, and for one
    that only says the passages hold no answer.

    ``match`` tells a close quote from a loose one: the more of the claim's
    words a sentence holds, the more likely it is the one a person would pick.

    ``passages`` are the ones given to ``verify``. To place a quote in the
    original document, add ``Passage.char_start`` to its offsets.
    """
    if _is_evidence_commentary(claim.text):
        return ()
    terms = _claim_terms(claim.text)
    plain = _LIST_MARKER_RE.sub("", claim.text)
    figures_needed = needed(plain, figures(plain))
    out: list[Quote] = []
    for passage in _numbered(list(passages)):
        if passage.id not in claim.supported_by:
            continue
        sentences = [
            (start, end, _content_terms(text) & terms, stated(text))
            for start, end in _sentence_spans(passage.text)
            for text in [passage.text[start:end]]
        ]
        found_in = Counter(term for _, _, shared, _ in sentences for term in shared)
        chosen: list[tuple[int, int, set[str], set[str]]] = []
        open_figures = figures_needed
        while sentences:
            # The sentence with most of the figures still to be shown, then the
            # one sharing most words, where a word found in few of the
            # sentences says more than one found in all. The first wins a tie.
            best = max(
                sentences,
                key=lambda s: (
                    -len(missing(open_figures, s[3])),
                    sum(len(sentences) + 1 - found_in[term] for term in s[2]),
                ),
            )
            still_open = frozenset(missing(open_figures, best[3]))
            if still_open == open_figures and (chosen or not best[2]):
                break  # it would show nothing new
            chosen.append(best)
            sentences.remove(best)
            open_figures = still_open
            if not open_figures:
                break
        for start, end, shared, _ in sorted(chosen, key=lambda s: s[0]):
            text = passage.text[start:end]
            match = len(shared) / len(terms) if terms else 0.0
            url = _link(passage.source, text)
            out.append(Quote(passage.id, text, start, end, match, url))
    return tuple(out)


def _sentence_spans(text: str) -> Iterator[tuple[int, int]]:
    """Offsets of each sentence or line, without the white space around it."""
    start = 0
    breaks = [(m.start(), m.end(), m.group()) for m in _SENTENCE_SPLIT_RE.finditer(text)]
    for end, after, gap in [*breaks, (len(text), len(text), "\n")]:
        piece = text[start:end]
        if "\n" not in gap and (
            len(words(piece)) < MIN_WORDS_PER_SENTENCE
            or unicodedata.category(text[after : after + 1] or " ") == "Ll"
        ):
            continue  # "No. 5", "Acme Inc. reported": not the end of a sentence
        if piece.strip():
            yield start + len(piece) - len(piece.lstrip()), start + len(piece.rstrip())
        start = after


def _link(source: str, text: str) -> str:
    """A link that scrolls to the text and highlights it, in any current browser."""
    if not source.startswith(("https://", "http://")):
        return ""
    tokens = text.split()
    whole = " ".join(tokens)
    ends = [whole]
    if len(whole) > _LONGEST_WHOLE_LINK and len(tokens) > 2 * _WORDS_AT_EACH_END:
        ends = [" ".join(tokens[:_WORDS_AT_EACH_END]), " ".join(tokens[-_WORDS_AT_EACH_END:])]
    # "-" separates parts of the directive, so it must be encoded too.
    target = ",".join(
        percent_encoded(end, safe="", errors="replace").replace("-", "%2D") for end in ends
    )
    return f"{source}{'' if '#' in source else '#'}:~:text={target}"
