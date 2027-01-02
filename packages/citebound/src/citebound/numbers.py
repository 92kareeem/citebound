"""Reading figures, however they are written.

"4.0" and "4", "sixty" and "60", "5:00 pm" and "17:00" are the same quantity.
Comparing the characters alone rejects a claim that merely rewords its source,
and never sees a figure that was spelled out: "sixty days" against "30 days".

Both the numeric check and the unit guard read figures through this module, so
a figure one of them recognises can never be invisible to the other.
"""

from __future__ import annotations

import re
from collections.abc import Container, Iterable, Iterator
from typing import NamedTuple

_DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
# "4.0" is "4", but "3.10" is not "3.1" (a version, not a decimal), and the
# "2.0" inside "2.0.1" is not a figure of its own. So only an all-zero
# fraction is dropped, and only where nothing else is attached to it.
_ZERO_FRACTION = re.compile(r"\.0+$")
_ATTACHED = re.compile(r"\.\d")
# The 19 in "COVID-19" is part of a name: evidence that says "COVID" supports
# it, and evidence that says "COVID-19" states no 19 of anything.
_COVID_19 = re.compile(r"[Cc][Oo][Vv][Ii][Dd]-19(?![0-9]|[.,][0-9])")
_COVID = len("COVID-")

_TO_NINETEEN = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
)
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
_SMALL = {word: i for i, word in enumerate(_TO_NINETEEN.split())}
_SMALL.update((word, 10 * i) for i, word in enumerate(_TENS.split(), 2))
_SCALES = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_STARTS = "|".join(_SMALL)
_CONTINUES = "|".join((*_SMALL, "hundred", *_SCALES))
# A run of number words, always opening with one that is a figure by itself:
# "hundreds of" and "a million" state no exact amount. Matched against text that
# is already lower-cased: IGNORECASE also folds a few non-ASCII letters.
_WORD_RUN = re.compile(
    rf"(?<!\w)(?:{_STARTS})(?:(?:[ \t]+and[ \t]+|[ \t]+|-)(?:{_CONTINUES}))*(?!\w)"
)
_WORD = re.compile(r"[a-z]+")
_HALF = re.compile(r"(?:[ \t]+|-)and(?:[ \t]+|-)a(?:[ \t]+|-)half(?!\w)")
_COUNTS = frozenset("0123")

# "5 pm", "5:30 p.m.", "17:00" and the "17:0" that JSON opening hours use.
_CLOCK = re.compile(
    r"(?<![\w:.,])([0-9]{1,2})(?::([0-9]{1,2}))?(?:[ \t]?([AaPp])\.?[Mm])?(?![\w:])"
)


class Figure(NamedTuple):
    value: str
    start: int
    end: int
    spelled: bool


class Need(NamedTuple):
    """A figure a claim states, and every reading of it that evidence may give."""

    value: str
    accepted: frozenset[str]


def scan(text: str) -> Iterator[Figure]:
    """Every figure in ``text``, digits first and then the spelled-out ones."""
    for match in _DIGITS.finditer(text):
        if _COVID_19.match(text, max(0, match.start() - _COVID)):
            continue
        value = match.group().replace(",", "")
        before = text[max(0, match.start() - 1) : match.start()]
        if before != "." and not _ATTACHED.match(text, match.end()):
            value = _ZERO_FRACTION.sub("", value)
        yield Figure(value, match.start(), match.end(), False)
    yield from _spelled(text)


def _spelled(text: str) -> Iterator[Figure]:
    lowered = _ascii_lower(text)
    for run in _WORD_RUN.finditer(lowered):
        *earlier, last = _read_run(lowered, run.start(), run.end())
        yield from earlier
        half = _HALF.match(lowered, last.end)
        if half is not None and int(last.value) < 100:  # "four and a half"
            last = last._replace(value=f"{last.value}.5", end=half.end())
        yield last


_ASCII_LOWER = {c: c + 32 for c in range(ord("A"), ord("Z") + 1)}


def _ascii_lower(text: str) -> str:
    """Lower-case without changing length, so offsets still fit the original."""
    return text.translate(_ASCII_LOWER)


def _read_run(text: str, start: int, end: int) -> Iterator[Figure]:
    """Read "two hundred and five" as one figure and "twenty, thirty" as two.

    ``group`` is the part below a thousand being read, ``total`` what the
    scales before it add up to. A word that cannot continue the figure ends it
    and starts the next one.
    """
    total = group = 0
    first = last = -1  # offsets of the figure being read; -1 when there is none
    room = scale = 0  # the next word must be below ``room``, a scale below ``scale``
    joined = False
    for match in _WORD.finditer(text, start, end):
        word = match.group()
        if word == "and":
            joined = True
            continue
        small = _SMALL.get(word)
        if first >= 0 and small is not None and 0 < small < room and (not joined or room != 10):
            group += small
            room = 10 if small >= 20 else 0
        elif first >= 0 and word == "hundred" and not joined and 0 < group < 10:
            group, room = group * 100, 100
        elif first >= 0 and not joined and group > 0 and _SCALES.get(word, scale) < scale:
            scale = _SCALES[word]
            total, group, room = total + group * scale, 0, 100
        else:
            if first >= 0:
                yield Figure(str(total + group), first, last, True)
            first = -1
            if small is not None:
                total, group, first = 0, small, match.start()
                room, scale = (10 if small >= 20 else 0), 10**12
        last = match.end()
        joined = False
    if first >= 0:
        yield Figure(str(total + group), first, last, True)


def _clock_times(text: str) -> Iterator[tuple[int, int, str]]:
    """Times of day as (start, end, "@HH:MM"), on the 24-hour clock."""
    for match in _CLOCK.finditer(text):
        hour, minute, half = int(match[1]), int(match[2] or 0), (match[3] or "").lower()
        if (match[2] is None and not half) or minute > 59 or hour > 23:
            continue
        if half:
            if not 1 <= hour <= 12:
                continue
            hour = hour % 12 + (12 if half == "p" else 0)
        yield match.start(), match.end(), f"@{hour:02}:{minute:02}"


def stated(text: str) -> set[str]:
    """Every reading of every figure in a piece of evidence."""
    return {f.value for f in scan(text)} | {time for _, _, time in _clock_times(text)}


def needed(text: str, measured: Container[str] = ()) -> frozenset[Need]:
    """The figures a claim states, each of which its evidence must contain.

    ``measured`` holds the figures the claim gives a unit. A small number
    written as a word is only required with one: "two days" is a figure, but
    "the two women" counts people the passage may simply name.
    """
    times = list(_clock_times(text))
    out = set()
    for figure in scan(text):
        if figure.spelled and figure.value in _COUNTS and figure.value not in measured:
            continue
        time = [t for start, end, t in times if start <= figure.start and figure.end <= end]
        out.add(Need(figure.value, frozenset([figure.value, *time])))
    return frozenset(out)


def missing(needs: Iterable[Need], evidence: set[str]) -> set[Need]:
    """The needs that nothing in ``evidence`` meets."""
    return {n for n in needs if n.accepted.isdisjoint(evidence)}
