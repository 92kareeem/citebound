"""Score citebound on known errors, next to published detectors.

    python benchmark/edits/run.py             # score and write report.md
    python benchmark/edits/run.py --check     # fail if citebound got worse

See README.md for how the cases are made and what they do not show. To add
another tool, save ``scores/<name>.jsonl`` with one row per case, giving its
probability that each sentence is hallucinated:

    {"id": "swapped-unit-13", "original": 0.02, "edited": 0.91}
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from build import CASES, evidence, question, ragtruth

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from citebound import ClaimStatus, passages_from_texts, verify  # noqa: E402

SCORES = HERE / "scores"
REPORT = HERE / "report.md"
OURS = "citebound"
# The decision threshold each detector ships with.
THRESHOLD = 0.5

# A tool's result on one case: did it flag the original, did it flag the edit.
Flags = tuple[bool, bool]


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def load_cases() -> list[dict]:
    return read_rows(CASES)


def score_citebound(cases: list[dict], folder: Path | None) -> list[dict]:
    sources, responses = ragtruth(folder)
    source_of = {r["id"]: sources[r["source_id"]] for r in responses}

    def flagged(source: dict, sentence: str) -> int:
        verdict = verify(
            f"{sentence} [1]",
            passages_from_texts([evidence(source)]),
            question(source),
            citation_style="numeric",
        )
        return int(any(c.status is ClaimStatus.STRIPPED for c in verdict.claims))

    return [
        {
            "id": c["id"],
            "original": flagged(source_of[c["response_id"]], c["original"]),
            "edited": flagged(source_of[c["response_id"]], c["edited"]),
        }
        for c in cases
    ]


def flags(rows: list[dict], cases: list[dict], threshold: float = THRESHOLD) -> list[Flags]:
    by_id = {r["id"]: r for r in rows}
    missing = [c["id"] for c in cases if c["id"] not in by_id]
    if missing:
        raise ValueError(f"no score for {len(missing)} cases, first {missing[0]}")
    return [
        (by_id[c["id"]]["original"] >= threshold, by_id[c["id"]]["edited"] >= threshold)
        for c in cases
    ]


def correct(result: Flags) -> bool:
    original, edited = result
    return edited and not original


def interval(hits: int, n: int) -> tuple[float, float]:
    """95% Wilson score interval for a share."""
    z = 1.96
    p = hits / n
    middle = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (middle - spread) / (1 + z * z / n), (middle + spread) / (1 + z * z / n)


def cell(results: list[Flags]) -> str:
    hits = sum(map(correct, results))
    low, high = interval(hits, len(results))
    return f"{hits / len(results):.0%} ({low * 100:.0f}–{high * 100:.0f})"


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    align = ["---", *["---:"] * (len(header) - 1)]
    return ["| " + " | ".join(row) + " |" for row in [header, align, *rows]] + [""]


def report(cases: list[dict], scores: dict[str, list[dict]]) -> str:
    kinds = list(dict.fromkeys(c["kind"] for c in cases))
    where = {k: [i for i, c in enumerate(cases) if c["kind"] == k] for k in kinds}
    results = {tool: flags(rows, cases) for tool, rows in scores.items()}
    others = [t for t in results if t != OURS]

    def by_kind(per_tool: dict[str, list[Flags]]) -> list[list[str]]:
        return [
            [f"`{k}`", str(len(where[k]))]
            + [cell([r[i] for i in where[k]]) for r in per_tool.values()]
            for k in kinds
        ]

    together = {
        f"{t} + {OURS}": [
            (a or c, b or d) for (a, b), (c, d) in zip(results[t], results[OURS], strict=True)
        ]
        for t in others
    }
    # The threshold that suits each detector best on each kind, chosen with the
    # answers in view: more than any user of it could get.
    levels = [i / 100 for i in range(1, 100)]
    best = []
    for k in kinds:
        chosen = [cases[i] for i in where[k]]
        row = [f"`{k}`"]
        for t in others:
            hits = max(sum(map(correct, flags(scores[t], chosen, x))) for x in levels)
            row.append(f"{hits / len(chosen):.0%}")
        best.append(row)

    alarms = [
        [t, f"{sum(a for a, _ in r) / len(r):.0%}", f"{sum(b for _, b in r) / len(r):.0%}"]
        for t, r in results.items()
    ]
    return "\n".join(
        [
            "# Known errors in real answers",
            "",
            "Written by `run.py`. A case counts only if the edited sentence is flagged and",
            "the original is not. Brackets: 95% interval. Method and limits: README.md.",
            "",
            "## Each tool alone",
            "",
            *table(["Edit", "Cases", *results], by_kind(results)),
            "## Each detector with citebound",
            "",
            "Flagged if either one flags it.",
            "",
            *table(["Edit", "Cases", *together], by_kind(together)),
            "## Detectors at their best threshold for each edit",
            "",
            "Picked with the answers in view, so this is an upper limit, not a usable setting.",
            "",
            *table(["Edit", *others], best),
            "## Sentences flagged",
            "",
            *table(["Tool", "Originals", "Edited"], alarms),
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ragtruth", type=Path, help="folder holding RAGTruth's two jsonl files")
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args()

    cases = load_cases()
    ours = score_citebound(cases, args.ragtruth)
    saved = SCORES / f"{OURS}.jsonl"
    if args.check:
        before = flags(read_rows(saved), cases)
        after = flags(ours, cases)
        worse = [
            c["id"]
            for c, b, a in zip(cases, before, after, strict=True)
            if correct(b) and not correct(a)
        ]
        print("\n".join(worse) or "no case got worse")
        return int(bool(worse))

    saved.parent.mkdir(exist_ok=True)
    saved.write_text("".join(json.dumps(r) + "\n" for r in ours), encoding="utf-8", newline="\n")
    detectors = sorted(p for p in SCORES.glob("*.jsonl") if p != saved)
    scores = {OURS: ours} | {p.stem: read_rows(p) for p in detectors}
    text = report(cases, scores)
    REPORT.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
