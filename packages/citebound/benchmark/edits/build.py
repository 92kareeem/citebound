"""Make one small, known error in real model answers.

    python benchmark/edits/build.py [--ragtruth <dir>]

Each case starts from an answer that RAGTruth's annotators marked clean, takes
one sentence of it, and changes one thing: a figure, a unit, a negation or a
name. A detector gets the point only if it flags the changed sentence and does
not flag the original, so flagging everything scores zero.

RAGTruth's test split only, which ``citebound`` is not tuned on; README.md notes
the one rule these cases prompted. The code below shares nothing with the
package, so the edits do not inherit its idea of a figure or a sentence.

``cases.jsonl`` holds the edits and points at the answer each came from.
RAGTruth itself is downloaded once, at a pinned commit, into ``.ragtruth``.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.jsonl"
CACHE = HERE / ".ragtruth"

_COMMIT = "c103204b9ce28d6bbad859304bf30de72b8ed8fe"
_URL = f"https://raw.githubusercontent.com/ParticleMedia/RAGTruth/{_COMMIT}/dataset/"
_SEED = 11
_PER_KIND = 200
_MIN_WORDS = 5

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
# Whole numbers standing alone: not part of a date, a time, a decimal or an id.
_NUMBER = re.compile(
    r"(?<![\w.,:/-])\d{1,3}(?:,\d{3})+(?![\w,]|\.\d)|(?<![\w.,:/-])\d+(?![\w,:/-]|\.\d)"
)
_NAME = re.compile(r"(?<=[a-z,] )[A-Z][a-z]{3,}\b")
_OTHER_UNIT = {
    "seconds": "minutes",
    "minute": "hour",
    "minutes": "hours",
    "hour": "minute",
    "hours": "minutes",
    "day": "week",
    "days": "weeks",
    "weeks": "days",
    "months": "years",
    "year": "month",
    "years": "months",
    "miles": "feet",
    "pounds": "ounces",
}
_UNIT = re.compile(rf"(?<=\d )(?:{'|'.join(_OTHER_UNIT)})\b")
_VERB = r"is|are|was|were|can|should|will|must|does|did"
_ADD_NOT = re.compile(rf"\b(?:{_VERB}|has been|have been)\b(?! not|n't)")
_DROP_NOT = re.compile(rf"\b({_VERB}) not\b")

Edit = Callable[[str, str, random.Random], "str | None"]


def ragtruth(folder: Path | None = None) -> tuple[dict[str, dict], list[dict]]:
    """RAGTruth's sources by id, and its responses. Downloads them if needed."""
    folder = folder or CACHE
    out = []
    for name in ("source_info.jsonl", "response.jsonl"):
        path = folder / name
        if not path.exists():
            folder.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".part")
            urllib.request.urlretrieve(_URL + name, partial)  # noqa: S310 - fixed https URL
            partial.replace(path)
        with path.open(encoding="utf-8") as fh:
            out.append([json.loads(line) for line in fh])
    return {s["source_id"]: s for s in out[0]}, out[1]


def evidence(source: dict) -> str:
    info = source["source_info"]
    if isinstance(info, str):
        return info
    return info.get("passages") or json.dumps(info, ensure_ascii=False)


def question(source: dict) -> str:
    info = source["source_info"]
    return info.get("question", "") if isinstance(info, dict) else ""


def _replace(text: str, m: re.Match[str], new: str) -> str:
    return text[: m.start()] + new + text[m.end() :]


def _invented_number(text: str, source: str, rng: random.Random) -> str | None:
    known = set(_NUMBER.findall(source))
    found = [m for m in _NUMBER.finditer(text) if m.start() > 3 and m[0] in known]
    if not found:
        return None
    m = rng.choice(found)
    value = int(m[0].replace(",", ""))
    options = [value + 3, value * 2, value + 7, max(1, value - 2)]
    written = {f"{v:,}" if "," in m[0] else str(v) for v in options}
    unseen = sorted(w for w in written if w not in source)
    return _replace(text, m, rng.choice(unseen)) if unseen else None


def _borrowed_number(text: str, source: str, rng: random.Random) -> str | None:
    known = set(_NUMBER.findall(source))
    found = [m for m in _NUMBER.finditer(text) if m.start() > 3 and m[0] in known]
    if not found:
        return None
    m = rng.choice(found)
    others = sorted(n for n in known if n != m[0] and len(n) == len(m[0]) and n not in text)
    return _replace(text, m, rng.choice(others)) if others else None


def _swapped_unit(text: str, source: str, rng: random.Random) -> str | None:
    found = list(_UNIT.finditer(text))
    if not found:
        return None
    m = rng.choice(found)
    return _replace(text, m, _OTHER_UNIT[m[0]])


def _flipped_negation(text: str, source: str, rng: random.Random) -> str | None:
    if text.rstrip().endswith("?"):
        return None
    for pattern in rng.sample([_ADD_NOT, _DROP_NOT], 2):
        m = pattern.search(text)
        if m:
            return _replace(text, m, m[1] if pattern is _DROP_NOT else f"{m[0]} not")
    return None


def _borrowed_name(text: str, source: str, rng: random.Random) -> str | None:
    found = [m for m in _NAME.finditer(text) if m[0] in source]
    if not found:
        return None
    m = rng.choice(found)
    others = sorted(set(_NAME.findall(source)) - set(re.findall(r"\w+", text)))
    return _replace(text, m, rng.choice(others)) if others else None


KINDS: dict[str, Edit] = {
    "invented-number": _invented_number,
    "swapped-unit": _swapped_unit,
    "borrowed-number": _borrowed_number,
    "flipped-negation": _flipped_negation,
    "borrowed-name": _borrowed_name,
}


def _sentences(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    for end, following in [*(m.span() for m in _SENTENCE_END.finditer(text)), (len(text), 0)]:
        if len(text[start:end].split()) >= _MIN_WORDS:
            yield start, end
        start = following


def build(sources: dict[str, dict], responses: list[dict]) -> list[dict]:
    rng = random.Random(_SEED)
    clean = [
        r for r in responses if r["split"] == "test" and r["quality"] == "good" and not r["labels"]
    ]
    rng.shuffle(clean)
    cases = []
    for kind, edit in KINDS.items():
        used: set[str] = set()  # one case per source document and kind
        for r in clean:
            if len(used) == _PER_KIND:
                break
            if r["source_id"] in used:
                continue
            source = evidence(sources[r["source_id"]])
            spans = list(_sentences(r["response"]))
            rng.shuffle(spans)
            for start, end in spans:
                original = r["response"][start:end]
                edited = edit(original, source, rng)
                if edited is None:
                    continue
                used.add(r["source_id"])
                cases.append(
                    {
                        "id": f"{kind}-{r['id']}",
                        "kind": kind,
                        "response_id": r["id"],
                        "start": start,
                        "original": original,
                        "edited": edited,
                    }
                )
                break
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ragtruth", type=Path, help="folder holding RAGTruth's two jsonl files")
    cases = build(*ragtruth(parser.parse_args().ragtruth))
    with CASES.open("w", encoding="utf-8", newline="\n") as fh:
        for case in cases:
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(dict(Counter(c["kind"] for c in cases)))


if __name__ == "__main__":
    main()
