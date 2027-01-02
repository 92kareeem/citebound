"""Check a LlamaIndex query engine's answer before it is returned.

    from citebound.llamaindex import verified

    engine = verified(CitationQueryEngine.from_args(index))

Needs ``llama-index-core``, which any LlamaIndex project already has. Nothing
here is imported by ``citebound`` itself, which stays free of dependencies.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from .grounding import MAX_STRIPPED_RATIO, MIN_LEXICAL_OVERLAP, Check, verify
from .passages import Passage, _llamaindex_passages, _numbered

try:
    from llama_index.core.base.base_query_engine import BaseQueryEngine
    from llama_index.core.base.response.schema import (
        AsyncStreamingResponse,
        Response,
        StreamingResponse,
    )
except ImportError as exc:
    raise ImportError("citebound.llamaindex needs: pip install llama-index-core") from exc


def verified(
    engine: BaseQueryEngine,
    *,
    max_stripped_ratio: float = MAX_STRIPPED_RATIO,
    min_lexical_overlap: float = MIN_LEXICAL_OVERLAP,
    checks: Sequence[Check] = (),
) -> BaseQueryEngine:
    """Wrap a query engine so that every answer it returns has been checked.

    The response holds ``Verdict.safe_text()``, the same ``source_nodes``, and
    ``Verdict.to_dict()`` under ``metadata["citebound"]``.

    The engine must cite its sources as ``[1]``, ``[2]``, as LlamaIndex's
    ``CitationQueryEngine`` does. An answer without citations is refused. A
    streaming engine is read to the end first, and returns a plain ``Response``.
    """
    return _VerifiedQueryEngine(
        engine,
        {
            "max_stripped_ratio": max_stripped_ratio,
            "min_lexical_overlap": min_lexical_overlap,
            "checks": checks,
        },
    )


class _VerifiedQueryEngine(BaseQueryEngine):
    def __init__(self, engine: BaseQueryEngine, options: dict[str, Any]) -> None:
        super().__init__(engine.callback_manager)
        self._engine = engine
        self._options = options

    def _get_prompt_modules(self) -> dict[str, Any]:
        return {"query_engine": self._engine}

    def _query(self, query_bundle: Any) -> Any:
        response = self._engine.query(query_bundle)
        if isinstance(response, StreamingResponse):
            response = response.get_response()
        return self._check(response, query_bundle.query_str)

    async def _aquery(self, query_bundle: Any) -> Any:
        response = await self._engine.aquery(query_bundle)
        if isinstance(response, AsyncStreamingResponse):
            response = await response.get_response()
        elif isinstance(response, StreamingResponse):
            response = response.get_response()
        # A check may be a slow model, so it must not hold up the event loop.
        return await asyncio.to_thread(self._check, response, query_bundle.query_str)

    def _check(self, response: Any, question: str) -> Any:
        if not isinstance(response, Response):
            raise TypeError(f"expected a text Response to check, got {type(response).__name__}")
        verdict = verify(
            response.response or "",
            _numbered(_sources(response.source_nodes)),
            question,
            citation_style="numeric",
            **self._options,
        )
        return Response(
            response=verdict.safe_text(),
            source_nodes=response.source_nodes,
            metadata={**(response.metadata or {}), "citebound": verdict.to_dict()},
        )


def _sources(nodes: Sequence[Any]) -> list[Passage]:
    """Passages without the "Source 2:" line CitationQueryEngine puts first.

    That number is a label. Left in, it would be evidence for any claim of 2.
    """
    return [
        replace(p, text=p.text.removeprefix(f"Source {i}:\n"))
        for i, p in enumerate(_llamaindex_passages(nodes), start=1)
    ]
