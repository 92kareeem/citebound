"""Names in a claim that its evidence never mentions.

``verify`` checks every figure but not every name: "Dr Rao signed off" is kept
against "Dr Mehta signed off". ``names_in_evidence`` is an opt-in check for
that::

    verify(answer, passages, checks=[names_in_evidence])

It is not on by default because it is strict. On prose in RAGTruth's held-out
split, 41 to 44% of the sentences it flags are hallucinated, against 5 to 6%
of all sentences; the rest are correct sentences that expand an abbreviation
or add common knowledge ("Detroit, Michigan"). It finds 8 to 9% of the
hallucinated sentences. On structured data (JSON records) it does no better
than chance. Use it where an unsupported name costs more than a lost sentence,
or call ``unseen_names`` to send those sentences to a reviewer instead.

A name is a capitalised word that does not open the sentence, since every
opening word is capitalised. All-capital abbreviations, months, weekdays and
headings are ignored, and a word counts as seen when the evidence holds
another form of it ("Venezuelan" for "Venezuela"). This suits languages that
capitalise only names; German capitalises every noun, and scripts without
capitals have nothing to check.
"""

from __future__ import annotations

import re
import unicodedata

_WORD_RE = re.compile(r"[^\W\d_]+")
MIN_NAME_LENGTH = 3
# After these a capital may open a quotation, a list item or a sentence.
_OPENERS = frozenset(":\"“‘'’.!?*•-(")
_IGNORED = (
    "january february march april may june july august september october november december "
    "monday tuesday wednesday thursday friday saturday sunday "
    "mondays tuesdays wednesdays thursdays fridays saturdays sundays "
    "united states america american british english fahrenheit celsius passage passages step "
    "the and for but not are was his her its our they this that these those"
)
_NOT_NAMES = frozenset(_IGNORED.split())


def _is_upper(ch: str) -> bool:
    return unicodedata.category(ch) == "Lu"


def unseen_names(claim: str, evidence: str) -> list[str]:
    """The names in ``claim`` that ``evidence`` never mentions, in order."""
    claim = unicodedata.normalize("NFKC", claim)
    found = list(_WORD_RE.finditer(claim))
    # A heading or a title capitalises most words, so capitals say nothing.
    if 2 * sum(_is_upper(m.group()[0]) for m in found) > len(found):
        return []
    seen = unicodedata.normalize("NFKC", evidence).lower()
    out: list[str] = []
    for m in found[1:]:
        word = m.group()
        if len(word) < MIN_NAME_LENGTH or not _is_upper(word[0]) or all(map(_is_upper, word)):
            continue
        lower = word.lower()
        before = claim[: m.start()].rstrip()
        if lower in _NOT_NAMES or before[-1:] in _OPENERS:
            continue
        # The stem, so that an inflected or derived form counts as the name.
        if lower[: max(4, len(lower) - 3)] not in seen and word not in out:
            out.append(word)
    return out


def names_in_evidence(claim: str, evidence: str) -> bool:
    """A check for ``verify``: does the evidence mention every name?"""
    return not unseen_names(claim, evidence)
