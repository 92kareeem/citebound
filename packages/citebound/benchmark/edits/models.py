"""Score the edited sentences with published hallucination detectors.

    pip install torch "transformers>=4.48"
    python benchmark/edits/models.py lettucedetect-large

Needed only to reproduce or extend ``scores/``; ``run.py`` reads the saved
scores and needs no model. A run resumes where it stopped.

Each score is the model's own probability that the sentence is hallucinated.
Each model gets the input it was built for: LettuceDetect reads RAGTruth's
prompt and the whole answer and scores the tokens of the sentence, HHEM reads
the evidence and the sentence.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from functools import cache
from pathlib import Path

import torch
from build import evidence, ragtruth
from run import SCORES, load_cases

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

# (source, whole answer, start and end of the sentence in it) -> probability
Score = Callable[[dict, str, int, int], float]


def lettucedetect(name: str, revision: str, own_code: bool = False) -> Score:
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(f"KRLabsOrg/{name}", revision=revision)
    model = AutoModelForTokenClassification.from_pretrained(
        f"KRLabsOrg/{name}",
        revision=revision,
        attn_implementation="sdpa",
        trust_remote_code=own_code,
    )
    model.eval().to(DEVICE)

    @cache
    def tokens(prompt: str, answer: str) -> list[tuple[int, int, float]]:
        batch = tokenizer(
            prompt,
            answer,
            truncation="only_first",
            max_length=4096,
            return_offsets_mapping=True,
            return_tensors="pt",
        )
        offsets = batch.pop("offset_mapping")[0].tolist()
        part = batch.sequence_ids(0)
        inputs = {k: batch[k].to(DEVICE) for k in ("input_ids", "attention_mask")}
        p = model(**inputs).logits[0].softmax(-1)[:, 1].tolist()
        return [(a, b, q) for (a, b), s, q in zip(offsets, part, p, strict=True) if s == 1]

    def score(source: dict, answer: str, start: int, end: int) -> float:
        found = tokens(source["prompt"], answer)
        return max((q for a, b, q in found if a < end and b > start), default=0.0)

    return score


def hhem(revision: str) -> Score:
    """Vectara's HHEM-2.1-Open, loaded without running code from the model repo."""
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file
    from transformers import AutoConfig, AutoTokenizer, T5ForTokenClassification

    base = "google/flan-t5-base"
    tokenizer = AutoTokenizer.from_pretrained(base)
    model = T5ForTokenClassification(AutoConfig.from_pretrained(base))
    weights = load_file(
        hf_hub_download(
            "vectara/hallucination_evaluation_model", "model.safetensors", revision=revision
        )
    )
    missing, unexpected = model.load_state_dict(
        {k.removeprefix("t5."): v for k, v in weights.items()}, strict=False
    )
    # The embedding table is stored once and tied, so only its alias may be absent.
    if unexpected or set(missing) - {"transformer.encoder.embed_tokens.weight"}:
        raise RuntimeError(f"HHEM weights do not fit: {missing} {unexpected}")
    model.eval().to(DEVICE)

    def consistent(premise: str, hypothesis: str) -> float:
        prompt = (
            "<pad> Determine if the hypothesis is true given the premise?\n\n"
            f"Premise: {premise}\n\nHypothesis: {hypothesis}"
        )
        batch = tokenizer(prompt, return_tensors="pt").to(DEVICE)
        return model(**batch).logits[0, 0].softmax(-1)[1].item()

    # Two examples with known scores from the model card.
    for premise, hypothesis, known in (
        ("The capital of France is Berlin.", "The capital of France is Paris.", 0.0111),
        ("I am in California", "I am in United States.", 0.6474),
    ):
        if abs(consistent(premise, hypothesis) - known) > 0.005:
            raise RuntimeError("HHEM does not reproduce its published examples")

    return lambda source, answer, start, end: 1 - consistent(evidence(source), answer[start:end])


MODELS: dict[str, Callable[[], Score]] = {
    "lettucedetect-base": lambda: lettucedetect("lettucedect-base-modernbert-en-v1", "bbd77832f5"),
    "lettucedetect-large": lambda: lettucedetect(
        "lettucedect-large-modernbert-en-v1", "22296c700ef0ba4ab3e5c9afffa0185caaf61e52"
    ),
    "lettucedetect-v2": lambda: lettucedetect(
        "lettucedect-v2-mmbert-base", "e4b105921ef7e58340279ebd0b4d24af428ca197"
    ),
    # Needs transformers>=5 and runs the model code published with the weights.
    "lettucedetect-ultrabert": lambda: lettucedetect(
        "lettucedect-ultrabert-380m", "3bf27bcee9703016cb1e086ba647664e66fdf3b9", own_code=True
    ),
    "hhem-2.1-open": lambda: hhem("de9a5e6ba9ba49531a022dba17e35ffeb2a6fad8"),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--ragtruth", type=Path, help="folder holding RAGTruth's two jsonl files")
    args = parser.parse_args()

    sources, responses = ragtruth(args.ragtruth)
    answers = {r["id"]: r for r in responses}
    out = SCORES / f"{args.model}.jsonl"
    out.parent.mkdir(exist_ok=True)
    done = set()
    if out.exists():
        done = {json.loads(line)["id"] for line in out.read_text(encoding="utf-8").splitlines()}
    score = MODELS[args.model]()

    with out.open("a", encoding="utf-8", newline="\n") as fh, torch.inference_mode():
        for case in load_cases():
            if case["id"] in done:
                continue
            response = answers[case["response_id"]]
            source, answer = sources[response["source_id"]], response["response"]
            start, end = case["start"], case["start"] + len(case["original"])
            edited = answer[:start] + case["edited"] + answer[end:]
            row = {
                "id": case["id"],
                "original": round(score(source, answer, start, end), 4),
                "edited": round(score(source, edited, start, start + len(case["edited"])), 4),
            }
            fh.write(json.dumps(row) + "\n")
            fh.flush()


if __name__ == "__main__":
    main()
