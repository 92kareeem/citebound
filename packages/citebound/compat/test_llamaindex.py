"""``citebound.llamaindex`` around a real ``CitationQueryEngine``.

Not part of the default suite, which runs with nothing installed:

    pip install -e . pytest llama-index-core && pytest compat/test_llamaindex.py
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("llama_index.core")

from llama_index.core.base.base_query_engine import BaseQueryEngine
from llama_index.core.base.response.schema import PydanticResponse, Response
from llama_index.core.llms import CompletionResponse, CustomLLM, LLMMetadata
from llama_index.core.query_engine import CitationQueryEngine
from llama_index.core.retrievers import BaseRetriever
from llama_index.core.schema import NodeWithScore, TextNode
from pydantic import BaseModel

from citebound.llamaindex import verified

TEXTS = [
    "Customers may request a refund within 30 days of purchase.",
    "Refund requests above 500 USD require manager approval.",
]
DRAFT = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [1]."
FIXED = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [2]."


class Scripted(CustomLLM):
    """A model that always gives the same answer, a word at a time if streamed."""

    draft: str

    @property
    def metadata(self) -> LLMMetadata:
        return LLMMetadata()

    def complete(self, prompt, formatted=False, **_):
        return CompletionResponse(text=self.draft)

    def stream_complete(self, prompt, formatted=False, **_):
        said = ""
        for word in self.draft.split(" "):
            delta = word if not said else f" {word}"
            said += delta
            yield CompletionResponse(text=said, delta=delta)


class Fixed(BaseRetriever):
    def _retrieve(self, query_bundle):
        return [NodeWithScore(node=TextNode(text=t), score=1.0) for t in TEXTS]


def engine(draft: str, **kwargs) -> BaseQueryEngine:
    return CitationQueryEngine.from_args(
        index=None, llm=Scripted(draft=draft), retriever=Fixed(), **kwargs
    )


@pytest.mark.parametrize("streaming", [False, True])
def test_the_answer_is_checked_and_sources_are_kept(streaming):
    response = verified(engine(DRAFT, streaming=streaming)).query("How do refunds work?")
    assert str(response) == FIXED
    assert response.metadata["citebound"]["repaired_citations"] == 1
    assert len(response.source_nodes) == 2


@pytest.mark.parametrize("streaming", [False, True])
def test_async(streaming):
    response = asyncio.run(verified(engine(DRAFT, streaming=streaming)).aquery("How?"))
    assert str(response) == FIXED


def test_by_sentence_shows_each_sentence_once_it_passed():
    checking = verified(engine(DRAFT, streaming=True), by_sentence=True)
    first, second = FIXED.split("1]. ")
    response = checking.query("How?")
    assert [t for t in response.response_gen if t] == [first + "1].", " " + second]
    assert response.metadata["citebound"]["answer"] == FIXED
    assert len(response.source_nodes) == 2
    assert str(checking.query("How?").get_response()) == FIXED


def test_by_sentence_async():
    async def ask():
        response = await verified(engine(DRAFT, streaming=True), by_sentence=True).aquery("How?")
        pieces = [t async for t in response.async_response_gen() if t]
        return pieces, response.metadata["citebound"]

    pieces, verdict = asyncio.run(ask())
    assert len(pieces) == 2
    assert "".join(pieces) == verdict["answer"] == FIXED


def test_by_sentence_a_refusal_follows_what_was_shown():
    draft = "Refunds are open for 30 days [1]. They cost 9 EUR [1]. They need 4 forms [2]."
    response = verified(engine(draft, streaming=True), by_sentence=True).query("q")
    text = str(response)
    verdict = response.metadata["citebound"]
    assert text == f"Refunds are open for 30 days [1].\n\n{verdict['safe_text']}"
    assert not verdict["ok"]


def test_by_sentence_leaves_an_engine_that_does_not_stream_as_it_was():
    response = verified(engine(DRAFT), by_sentence=True).query("q")
    assert isinstance(response, Response)
    assert str(response) == FIXED


def test_a_rejected_draft_is_not_returned():
    response = verified(engine("Refunds are open for 90 days [1].")).query("How long?")
    assert "90" not in str(response)
    assert response.metadata["citebound"]["refusal"] == "UNVERIFIABLE_ANSWER"


def test_the_source_number_is_not_evidence():
    # The engine shows the model "Source 2:\n" before the second passage.
    draft = "Refund requests above 500 USD require approval from 2 managers [2]."
    inner = engine(draft)
    assert inner.query("q").source_nodes[1].node.get_content().startswith("Source 2:\n")
    verdict = verified(inner).query("q").metadata["citebound"]
    assert verdict["claims"][0]["unsupported_numbers"] == ["2"]


def test_options_reach_the_gate():
    response = verified(engine(DRAFT), checks=[lambda *_: False]).query("q")
    assert not response.metadata["citebound"]["ok"]


class Canned(BaseQueryEngine):
    def __init__(self, response):
        super().__init__(None)
        self._response = response

    def _get_prompt_modules(self):
        return {}

    def _query(self, query_bundle):
        return self._response

    async def _aquery(self, query_bundle):
        return self._response


def test_chunks_that_share_their_documents_id():
    nodes = [NodeWithScore(node=TextNode(text=t, id_="doc")) for t in TEXTS]
    assert str(verified(Canned(Response(DRAFT, source_nodes=nodes))).query("q")) == FIXED


def test_no_answer_is_refused():
    assert not verified(Canned(Response(None))).query("q").metadata["citebound"]["ok"]


def test_a_structured_answer_is_an_error():
    class Out(BaseModel):
        days: int

    with pytest.raises(TypeError, match="text Response"):
        verified(Canned(PydanticResponse(Out(days=3)))).query("q")


def test_the_wrapped_engines_prompts_can_still_be_reached():
    inner = engine(DRAFT)
    assert inner.get_prompts()
    assert len(verified(inner).get_prompts()) == len(inner.get_prompts())
