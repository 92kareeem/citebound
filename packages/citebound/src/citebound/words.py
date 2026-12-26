"""Content words, in any script.

The overlap check compares the words of a claim with the words of the
evidence, so the two must be cut the same way whatever the language:

* A word is a run of letters and combining marks, after NFKC normalisation.
  Marks keep a Hindi or Thai word whole; NFKC folds the forms that PDF
  extraction and IMEs produce ("ﬁ" ligatures, full-width Latin) into the
  ones a model writes.
* Scripts written without spaces between words (Chinese, Japanese kana,
  Thai, Lao, Khmer, Myanmar) are cut into overlapping character pairs, the
  usual way to search such text without a dictionary. A single character
  between other text stands alone.
* Elsewhere a word needs at least two characters, as before.

Pure-ASCII text takes the original ``[A-Za-z]{2,}`` path, so English verdicts
are exactly what they were.
"""

from __future__ import annotations

import re
import unicodedata

from ._marks import MARKS

_ASCII_WORD_RE = re.compile(r"[A-Za-z]{2,}")

# Han (with extensions and compatibility ideographs), hiragana, katakana
# (with half-width forms), Thai, Lao, Myanmar and Khmer. Only the letters and
# marks inside these blocks count; their digits and punctuation do not.
_UNSPACED = (
    "\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u31f0-\u31ff"
    "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff"
)
_LETTER = rf"(?:[^\W\d_]|[{MARKS}])"
_WORD_RE = re.compile(rf"((?:(?=[{_UNSPACED}]){_LETTER})+)|(?:(?![{_UNSPACED}]){_LETTER})+")


def words(text: str) -> list[str]:
    """The words of ``text``, in order, case preserved."""
    if text.isascii():
        return _ASCII_WORD_RE.findall(text)
    out: list[str] = []
    for m in _WORD_RE.finditer(unicodedata.normalize("NFKC", text)):
        run = m.group()
        if m.group(1) is None:
            if len(run) >= 2:
                out.append(run)
        elif len(run) == 1:
            out.append(run)
        else:
            out.extend(run[i : i + 2] for i in range(len(run) - 1))
    return out
