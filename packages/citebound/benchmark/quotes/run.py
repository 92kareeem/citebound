"""Does ``quotes`` show the sentence an expert would? Measured on SciFact.

    curl -O https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz
    tar xzf data.tar.gz
    python benchmark/quotes/run.py data

SciFact (Wadden et al., 2020) pairs scientific claims with abstracts in which
experts marked the sentences that support or refute each claim. The claims were
written to be reworded, so this is harder than an answer that follows its source.
The data is not copied into this repository.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from citebound import Claim, ClaimStatus, Passage, quotes


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def main(data: Path) -> None:
    abstracts = {d["doc_id"]: d["abstract"] for d in read(data / "corpus.jsonl")}
    chance = random.Random(0)
    rows: list[tuple[float, bool]] = []
    by_chance = 0
    for case in read(data / "claims_train.jsonl") + read(data / "claims_dev.jsonl"):
        claim = Claim(case["claim"], ClaimStatus.SUPPORTED, ("a",), ("a",))
        for doc_id, evidence in case["evidence"].items():
            sentences = [s.strip() for s in abstracts[int(doc_id)]]
            marked = {i for e in evidence for i in e["sentences"]}
            passage = Passage(text="\n".join(sentences), id="a")
            # The closest quote, when a figure made it return more than one.
            best = max(quotes(claim, [passage]), key=lambda q: q.match, default=None)
            hit = best is not None and any(best.text in sentences[i] for i in marked)
            rows.append((best.match if best else 0.0, hit))
            by_chance += chance.randrange(len(sentences)) in marked

    print(f"{len(rows)} claims with expert-marked evidence")
    print(f"a sentence at random:  {by_chance / len(rows):.0%} marked")
    for least in (0.0, 0.25, 0.5, 0.75):
        kept = [hit for match, hit in rows if match >= least]
        share = len(kept) / len(rows)
        print(f"match >= {least:.2f}: {sum(kept) / len(kept):.0%} marked, {share:.0%} of claims")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
