"""The optional detector, with a stand-in for the model.

The real one is a 1.5 GB download. What can go wrong here is which tokens are
read, which way the threshold points, and what gets loaded.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from citebound import detector, passages_from_texts, verify

EVIDENCE = "The permit was renewed by the council in March."


class _Row(list):
    """Just enough of a tensor for ``logits[0].softmax(-1)[:, 1].tolist()``."""

    def softmax(self, _axis):
        return self

    def __getitem__(self, key):
        return self if isinstance(key, tuple) else super().__getitem__(key)

    def tolist(self):
        return list(self)


class _Batch(dict):
    def sequence_ids(self, _i):
        return [None, 0, 0, None, 1, 1, None]


@pytest.fixture
def loaded(monkeypatch):
    """Install stand-ins; return the scores to give and a record of the calls."""
    seen = SimpleNamespace(scores=[0.0] * 7, loads=[], texts=[])

    class Tokenizer:
        def __call__(self, prompt, claim, **_options):
            seen.texts.append((prompt, claim))
            tensor = SimpleNamespace(to=lambda _device: None)
            return _Batch(input_ids=tensor, attention_mask=tensor)

    class Model:
        def eval(self):
            return self

        def to(self, _device):
            return self

        def __call__(self, **_inputs):
            return SimpleNamespace(logits=[_Row(seen.scores)])

    def load(result):
        def from_pretrained(name, **options):
            seen.loads.append((name, options["revision"]))
            return result

        return SimpleNamespace(from_pretrained=from_pretrained)

    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: False), inference_mode=contextlib.nullcontext
    )
    transformers = SimpleNamespace(
        AutoTokenizer=load(Tokenizer()), AutoModelForTokenClassification=load(Model())
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    return seen


def test_one_unsupported_token_rejects_the_claim(loaded) -> None:
    check = detector.lettucedetect()
    assert check("The permit was renewed", EVIDENCE) is True
    loaded.scores = [0, 0, 0, 0, 0.1, 0.9, 0]
    assert check("The permit was not renewed", EVIDENCE) is False


def test_scores_outside_the_claim_are_ignored(loaded) -> None:
    loaded.scores = [0.9, 0.9, 0.9, 0.9, 0.1, 0.1, 0.9]
    assert detector.lettucedetect()("The permit was renewed", EVIDENCE) is True


def test_a_higher_threshold_accepts_more(loaded) -> None:
    loaded.scores = [0, 0, 0, 0, 0.6, 0.1, 0]
    assert detector.lettucedetect()("claim", EVIDENCE) is False
    assert detector.lettucedetect(threshold=0.7)("claim", EVIDENCE) is True


def test_weights_and_code_are_pinned_to_one_commit(loaded) -> None:
    detector.lettucedetect()
    assert set(loaded.loads) == {(detector.MODEL, detector.REVISION)}
    assert len(detector.REVISION) == 40


def test_it_strips_what_the_rules_accept(loaded) -> None:
    check = detector.lettucedetect()
    answer = "The permit was not renewed by the city council last March [1]."
    passages = passages_from_texts([EVIDENCE])
    assert verify(answer, passages, citation_style="numeric", checks=[check]).passed
    loaded.scores = [0, 0, 0, 0, 0.9, 0.9, 0]
    assert verify(answer, passages, citation_style="numeric", checks=[check]).stripped
    assert EVIDENCE in loaded.texts[0][0]


@pytest.mark.parametrize("threshold", [-0.1, 1.1, float("nan")])
def test_an_impossible_threshold_is_refused(threshold: float) -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        detector.lettucedetect(threshold=threshold)


def test_without_the_extra_the_error_says_what_to_install(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(ImportError, match=r"citebound\[detector\]"):
        detector.lettucedetect()


def test_importing_citebound_loads_neither_library() -> None:
    code = (
        "import sys, citebound, citebound.detector;"
        "sys.exit(any(m in sys.modules for m in ('torch', 'transformers')))"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
