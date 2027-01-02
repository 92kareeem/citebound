"""Check a LangChain RAG chain's answer before it leaves the chain.

    from citebound.langchain import verified

    chain = rag_chain | verified()

Needs ``langchain-core``, which any LangChain project already has. Nothing here
is imported by ``citebound`` itself, which stays free of dependencies.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .grounding import MAX_STRIPPED_RATIO, MIN_LEXICAL_OVERLAP, Check, verify
from .passages import _langchain_passages, _numbered

try:
    from langchain_core.runnables import Runnable, RunnableLambda
except ImportError as exc:
    raise ImportError("citebound.langchain needs: pip install langchain-core") from exc


def verified(
    *,
    question: str = "input",
    context: str = "context",
    answer: str = "answer",
    max_stripped_ratio: float = MAX_STRIPPED_RATIO,
    min_lexical_overlap: float = MIN_LEXICAL_OVERLAP,
    checks: Sequence[Check] = (),
) -> Runnable[dict[str, Any], dict[str, Any]]:
    """A last step for a chain whose output is a dict of question, documents and answer.

    It replaces the answer with ``Verdict.safe_text()`` and adds the ``Verdict``
    under ``"verdict"``. Every other key passes through. ``question``,
    ``context`` and ``answer`` name the keys to read; the defaults are the ones
    LangChain's retrieval chains use.

    The answer must cite documents as ``[1]``, ``[2]``, in the order of
    ``context``, so number them in the prompt. An answer without citations is
    refused. When streaming, the answer arrives in one piece, once checked.
    """

    def check(output: dict[str, Any]) -> dict[str, Any]:
        verdict = verify(
            _text(output[answer]),
            _numbered(_langchain_passages(output[context])),
            output[question],
            citation_style="numeric",
            max_stripped_ratio=max_stripped_ratio,
            min_lexical_overlap=min_lexical_overlap,
            checks=checks,
        )
        return {**output, answer: verdict.safe_text(), "verdict": verdict}

    return RunnableLambda(check, name="citebound")


def _text(answer: Any) -> str:
    """The text of a string or a chat message, whose content may be in blocks."""
    content = getattr(answer, "content", answer)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block if isinstance(block, str) else block["text"]
            for block in content
            if isinstance(block, str) or block.get("type") == "text"
        )
    raise TypeError(f"expected the answer to be text or a message, got {type(answer).__name__}")
