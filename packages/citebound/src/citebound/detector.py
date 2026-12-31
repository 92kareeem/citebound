"""A trained hallucination detector as a check, for what string rules cannot see.

    pip install "citebound[detector]"

    from citebound import verify
    from citebound.detector import lettucedetect

    verify(answer, passages, checks=[lettucedetect()])

``citebound`` compares figures, units and words. It is close to blind to a
flipped negation, or a real name in the wrong place. LettuceDetect UltraBERT is
a 380M-parameter token classifier trained to find those. As a check it runs
only on claims the rules accepted, and can reject one but never approve one.

Nothing here is imported by ``citebound`` itself, which stays free of
dependencies.
"""

from __future__ import annotations

from typing import Any

from .grounding import Check

MODEL = "KRLabsOrg/lettucedect-ultrabert-380m"
# The model needs Python code published with its weights, so both are pinned to
# a commit: an update to that repository never runs here unreviewed.
REVISION = "3bf27bcee9703016cb1e086ba647664e66fdf3b9"
MAX_TOKENS = 32768

# LettuceDetect's own prompt for a text with no question.
_PROMPT = "Summarize the following text:\npassage 1: {evidence}\noutput:"


def lettucedetect(*, threshold: float = 0.5, device: str | None = None) -> Check:
    """Load LettuceDetect UltraBERT and return it as a check for ``verify``.

    The first call downloads 1.5 GB from Hugging Face and runs the model code
    published there, at a pinned revision. Load it once and reuse the check.

    A claim is rejected when any token in it is more likely than ``threshold``
    to be unsupported. ``device`` defaults to a GPU when there is one.
    """
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    try:
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer
    except ImportError as exc:
        raise ImportError('the detector needs: pip install "citebound[detector]"') from exc

    where = device or ("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer: Any = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    model: Any = AutoModelForTokenClassification.from_pretrained(
        MODEL, revision=REVISION, trust_remote_code=True
    )
    model.eval().to(where)

    def supported(claim: str, evidence: str) -> bool:
        batch = tokenizer(
            _PROMPT.format(evidence=evidence),
            claim,
            truncation="only_first",
            max_length=MAX_TOKENS,
            return_tensors="pt",
        )
        inputs = {name: batch[name].to(where) for name in ("input_ids", "attention_mask")}
        with torch.inference_mode():
            unsupported = model(**inputs).logits[0].softmax(-1)[:, 1].tolist()
        parts = batch.sequence_ids(0)  # 0 for the prompt, 1 for the claim
        in_claim = [p for p, part in zip(unsupported, parts, strict=True) if part == 1]
        return bool(max(in_claim, default=0.0) <= threshold)

    return supported
