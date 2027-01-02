"""``citebound.langchain`` inside real LangChain chains.

Not part of the default suite, which runs with nothing installed:

    pip install -e . pytest langchain-core && pytest compat/test_langchain.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

pytest.importorskip("langchain_core")

from langchain_core.documents import Document
from langchain_core.language_models import FakeListChatModel
from langchain_core.messages import AIMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda, RunnablePassthrough

from citebound.langchain import verified

DOCS = [
    Document("Customers may request a refund within 30 days of purchase.", metadata={"id": "p"}),
    Document("Refund requests above 500 USD require manager approval.", metadata={"id": "p"}),
]
DRAFT = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [1]."
FIXED = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [2]."
INVENTED = "Refunds are open for 90 days [1]."


def rag_chain(draft: str, *, parse: bool = True):
    prompt = ChatPromptTemplate.from_template("{context}\n\nQuestion: {input}")
    answer = prompt | FakeListChatModel(responses=[draft])
    return (
        {"input": RunnablePassthrough()}
        | RunnablePassthrough.assign(context=RunnableLambda(lambda _: DOCS))
        | RunnablePassthrough.assign(answer=answer | StrOutputParser() if parse else answer)
    )


@pytest.mark.parametrize("parse", [True, False], ids=["text", "message"])
def test_the_answer_is_checked_and_the_rest_passes_through(parse):
    out = (rag_chain(DRAFT, parse=parse) | verified()).invoke("How do refunds work?")
    assert out["answer"] == FIXED
    assert out["verdict"].repaired_citations == 1
    assert out["context"] == DOCS
    assert out["input"] == "How do refunds work?"


def test_a_rejected_draft_is_not_in_the_answer():
    out = (rag_chain(INVENTED) | verified()).invoke("How long?")
    assert not out["verdict"].ok
    assert "90" not in out["answer"]


def test_a_figure_from_the_question_may_be_repeated():
    draft = "The 90 day request is outside the 30 days allowed for a refund [1]."
    chain = rag_chain(draft) | verified()
    assert chain.invoke("Can I get a refund after 90 days?")["verdict"].ok
    assert not chain.invoke("Can I get a refund?")["verdict"].ok


def test_async_batch_and_stream_give_the_same_answer():
    chain = rag_chain(DRAFT) | verified()
    assert asyncio.run(chain.ainvoke("q"))["answer"] == FIXED
    assert [o["answer"] for o in chain.batch(["a", "b"])] == [FIXED, FIXED]
    assert [c["answer"] for c in chain.stream("q") if "answer" in c] == [FIXED]


def test_streaming_never_shows_a_rejected_draft():
    chain = rag_chain(INVENTED) | verified()
    assert all("90" not in str(c.get("answer", "")) for c in chain.stream("q"))


def test_keys_and_options():
    step = verified(question="q", context="docs", answer="out", checks=[lambda *_: False])
    out = step.invoke({"q": "?", "docs": DOCS, "out": DRAFT})
    assert not out["verdict"].ok
    assert out["out"] != DRAFT


def test_message_content_in_blocks():
    blocks = [{"type": "reasoning", "reasoning": "hm"}, {"type": "text", "text": DRAFT}]
    out = verified().invoke({"input": "", "context": DOCS, "answer": AIMessage(content=blocks)})
    assert out["answer"] == FIXED


def test_the_readme_example():
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    code = next(b for b in readme.split("```python\n") if "citebound.langchain import" in b)
    scope = {
        "prompt": ChatPromptTemplate.from_template("{context}\n\nQuestion: {input}"),
        "llm": FakeListChatModel(responses=[DRAFT]),
        "retriever": RunnableLambda(lambda _: DOCS),
        "question": "How do refunds work?",
    }
    exec(code.split("```")[0], scope)
    shown = scope["numbered"]({"context": DOCS})
    assert shown.startswith("[1] Customers") and "\n\n[2] Refund" in shown
    assert scope["rag"].invoke(scope["question"])["answer"] == FIXED


def test_something_that_is_not_an_answer_is_an_error():
    with pytest.raises(TypeError, match="text or a message"):
        verified().invoke({"input": "", "context": DOCS, "answer": {"a": 1}})
