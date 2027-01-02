"""Check a LangChain RAG chain's answer before it leaves the chain.

    from citebound.langchain import verified

    chain = rag_chain | verified()

Needs ``langchain-core``, which any LangChain project already has. Nothing here
is imported by ``citebound`` itself, which stays free of dependencies.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from .grounding import MAX_STRIPPED_RATIO, MIN_LEXICAL_OVERLAP, Check, verify
from .passages import _langchain_passages, _numbered
from .streaming import VerifiedStream

try:
    from langchain_core.runnables import Runnable, RunnableGenerator, RunnableLambda
    from langchain_core.runnables.utils import AddableDict
except ImportError as exc:
    raise ImportError("citebound.langchain needs: pip install langchain-core") from exc


def verified(
    *,
    question: str = "input",
    context: str = "context",
    answer: str = "answer",
    by_sentence: bool = False,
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
    refused.

    When streaming, the answer arrives in one piece, once checked. With
    ``by_sentence=True`` each sentence arrives as soon as it has passed, and
    the verdict at the end. An answer that turns out to be mostly unsupported
    is then refused after the sentences already shown.
    """
    settings: dict[str, Any] = {
        "citation_style": "numeric",
        "max_stripped_ratio": max_stripped_ratio,
        "min_lexical_overlap": min_lexical_overlap,
        "checks": checks,
    }

    def check(output: dict[str, Any]) -> dict[str, Any]:
        verdict = verify(
            _text(output[answer]),
            _numbered(_langchain_passages(output[context])),
            output[question],
            **settings,
        )
        return {**output, answer: verdict.safe_text(), "verdict": verdict}

    if not by_sentence:
        return RunnableLambda(check, name="citebound")

    def sentences(chunks: Iterator[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        checking = _ChunkChecker(question, context, answer, settings)
        for chunk in chunks:
            yield from checking.add(chunk)
        yield checking.finish()

    async def asentences(chunks: AsyncIterator[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
        checking = _ChunkChecker(question, context, answer, settings)
        async for chunk in chunks:
            # A check may be a slow model, so it must not hold up the event loop.
            for out in await asyncio.to_thread(checking.add, chunk):
                yield out
        yield await asyncio.to_thread(checking.finish)

    return _BySentence(check, RunnableGenerator(sentences, asentences, name="citebound"))


class _BySentence(RunnableLambda[dict[str, Any], dict[str, Any]]):
    """Checks a whole answer when invoked, and one sentence at a time when streamed."""

    def __init__(self, check: Any, sentences: RunnableGenerator[Any, Any]) -> None:
        super().__init__(check, name="citebound")
        self._sentences = sentences

    def transform(self, input: Iterator[Any], config: Any = None, **kwargs: Any) -> Iterator[Any]:
        yield from self._sentences.transform(input, config, **kwargs)

    async def atransform(
        self, input: AsyncIterator[Any], config: Any = None, **kwargs: Any
    ) -> AsyncIterator[Any]:
        async for chunk in self._sentences.atransform(input, config, **kwargs):
            yield chunk


class _ChunkChecker:
    """Checks a chain's output while it arrives as partial dicts."""

    def __init__(self, question: str, context: str, answer: str, settings: dict[str, Any]) -> None:
        self._question, self._context, self._answer = question, context, answer
        self._settings = settings
        self._seen = AddableDict()
        self._waiting: str | None = None  # an answer that came before its documents
        self._stream: VerifiedStream | None = None

    def add(self, chunk: dict[str, Any]) -> list[dict[str, Any]]:
        """Take the next partial output. Returns what may be passed on."""
        out: list[dict[str, Any]] = []
        rest = AddableDict({k: v for k, v in chunk.items() if k != self._answer})
        if rest:
            needed = {k: v for k, v in rest.items() if k in (self._question, self._context)}
            if needed and self._stream is not None:
                raise ValueError(
                    f"{' and '.join(map(repr, needed))} changed after the answer had begun; "
                    "use verified() without by_sentence"
                )
            self._seen += AddableDict(needed)
            out.append(rest)
        if self._answer in chunk:
            self._waiting = (self._waiting or "") + _text(chunk[self._answer])
        if self._waiting is not None and {self._question, self._context} <= self._seen.keys():
            text = self._begin().feed(self._waiting)
            self._waiting = ""
            if text:
                out.append(AddableDict({self._answer: text}))
        return out

    def finish(self) -> dict[str, Any]:
        if self._waiting is None:
            raise KeyError(self._answer)
        stream = self._begin()  # a KeyError here names the key that never came
        last: dict[str, Any] = AddableDict({self._answer: stream.finish()})
        last["verdict"] = stream.verdict
        return last

    def _begin(self) -> VerifiedStream:
        if self._stream is None:
            passages = _numbered(_langchain_passages(self._seen[self._context]))
            self._stream = VerifiedStream(passages, self._seen[self._question], **self._settings)
        return self._stream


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
