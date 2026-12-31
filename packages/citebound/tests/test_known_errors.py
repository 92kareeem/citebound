"""The known-errors benchmark's published files agree with each other.

Scoring needs RAGTruth, which CI does not download; this needs only what is
committed, and fails if the report no longer follows from the saved scores.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

EDITS = Path(__file__).resolve().parents[1] / "benchmark" / "edits"
if not EDITS.exists():
    pytest.skip("benchmark is not part of this install", allow_module_level=True)


@pytest.fixture(scope="module")
def edits(request: pytest.FixtureRequest):
    """The scorer, imported by path: ``benchmark/run.py`` has the same module name."""
    saved = {name: sys.modules.pop(name, None) for name in ("run", "build")}
    sys.path.insert(0, str(EDITS))
    try:
        import run

        yield run
    finally:
        sys.path.remove(str(EDITS))
        for name, module in saved.items():
            sys.modules.pop(name, None)
            if module is not None:
                sys.modules[name] = module


def test_every_case_changes_its_sentence(edits) -> None:
    cases = edits.load_cases()
    assert len({c["id"] for c in cases}) == len(cases)
    assert all(c["original"] != c["edited"] for c in cases)


def test_the_report_follows_from_the_saved_scores(edits) -> None:
    ours = edits.SCORES / f"{edits.OURS}.jsonl"
    paths = [ours, *sorted(p for p in edits.SCORES.glob("*.jsonl") if p != ours)]
    scores = {p.stem: edits.read_rows(p) for p in paths}
    assert edits.report(edits.load_cases(), scores) == edits.REPORT.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("original", "edited", "right"),
    [(0.1, 0.9, True), (0.9, 0.9, False), (0.1, 0.1, False), (0.9, 0.1, False)],
)
def test_only_telling_the_two_apart_scores(edits, original, edited, right) -> None:
    rows = [{"id": "a", "original": original, "edited": edited}]
    assert edits.correct(edits.flags(rows, [{"id": "a"}])[0]) is right


def test_a_tool_with_missing_scores_is_refused(edits) -> None:
    with pytest.raises(ValueError, match="no score for 1 cases"):
        edits.flags([], [{"id": "a"}])
