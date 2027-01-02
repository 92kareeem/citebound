"""Check an answer while the model is still writing it.

    stream = VerifiedStream(passages, question, citation_style="numeric")
    for token in llm_tokens:
        show(stream.feed(token))
    show(stream.finish())

A sentence is held back until its citation arrives, checked, and only then
released. So a sentence that fails the check is never shown, and the reader
sees a sentence at a time instead of waiting for the whole answer.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .citations import CITATION_RE, CitationStyle
from .grounding import (
    MAX_STRIPPED_RATIO,
    MIN_LEXICAL_OVERLAP,
    Check,
    Gate,
    Verdict,
    cited_units,
    refused,
)
from .passages import Passage
from .refusal import is_refusal

_CLOSING = frozenset("]】］〕")
# After a citation group: what may still be followed by another tag of the
# same group, then a bracket that may turn out to be that tag.
_GROUP_MAY_GO_ON_RE = re.compile(r"[\s.,;:]*(?:[\[【［〔][^\]】］〕]*)?")


class VerifiedStream:
    """``verify`` for an answer that arrives in pieces.

    Takes the same options and reaches the same verdict. When the answer
    passes, the released text put together is exactly ``verdict.answer``.

    Whether *most* of an answer is unsupported is known only at its end. If the
    answer is then refused, the sentences already shown did each pass, and
    ``finish`` returns the refusal to show after them. To show nothing of a
    refused answer, use ``verify``, or replace the text with
    ``verdict.safe_text()``.
    """

    def __init__(
        self,
        passages: Sequence[Passage],
        question: str = "",
        *,
        citation_style: CitationStyle = "tag",
        max_stripped_ratio: float = MAX_STRIPPED_RATIO,
        min_lexical_overlap: float = MIN_LEXICAL_OVERLAP,
        checks: Sequence[Check] = (),
    ) -> None:
        self._gate = Gate(
            passages,
            question,
            citation_style=citation_style,
            max_stripped_ratio=max_stripped_ratio,
            min_lexical_overlap=min_lexical_overlap,
            checks=checks,
        )
        self._draft = ""
        self._units_checked = 0
        self._citation_pending = False
        self._has_shown = False
        self._verdict: Verdict | None = None

    @property
    def verdict(self) -> Verdict:
        """The verdict on the whole answer. Available once ``finish`` was called."""
        if self._verdict is None:
            raise RuntimeError("the verdict is known only after finish()")
        return self._verdict

    def feed(self, text: str) -> str:
        """Add the next piece of the draft. Returns what may now be shown, often nothing."""
        if self._verdict is not None:
            raise RuntimeError("feed() was called after finish()")
        self._draft += text
        # Nothing can be released before a citation closes, so most pieces
        # cost no more than this.
        if not self._citation_pending and _CLOSING.isdisjoint(text):
            return ""
        tagged = self._gate.with_tags(self._draft)
        after_last_tag = CITATION_RE.split(tagged)[-1]
        self._citation_pending = _GROUP_MAY_GO_ON_RE.fullmatch(after_last_tag) is not None
        return "" if is_refusal(tagged) else self._release(tagged, hold_last=self._citation_pending)

    def finish(self) -> str:
        """End the draft. Returns the last text to show, which is a refusal if it failed."""
        if self._verdict is not None:
            raise RuntimeError("finish() was called twice")
        tagged = self._gate.with_tags(self._draft)
        if is_refusal(tagged):
            self._verdict = refused()
            return self._verdict.safe_text()
        had_shown = self._has_shown
        rest = self._release(tagged, hold_last=False)
        self._verdict = self._gate.verdict()
        if self._verdict.ok:
            return rest
        return ("\n\n" if had_shown else "") + self._verdict.safe_text()

    def _release(self, tagged: str, *, hold_last: bool) -> str:
        units = cited_units(tagged)
        ready = len(units) - 1 if hold_last else len(units)
        out = ""
        for prose, tag_ids in units[self._units_checked : ready]:
            for sentence in self._gate.add(prose, tag_ids):
                out += f" {sentence}." if self._has_shown else f"{sentence}."
                self._has_shown = True
        self._units_checked = max(self._units_checked, ready)
        return out
