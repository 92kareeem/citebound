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


def answers(chunks):
    return [c["answer"] for c in chunks if c.get("answer")]


async def collect(stream):
    return [chunk async for chunk in stream]


@pytest.mark.parametrize("parse", [True, False], ids=["text", "message"])
def test_by_sentence_shows_each_sentence_once_it_passed(parse):
    chain = rag_chain(DRAFT, parse=parse) | verified(by_sentence=True)
    first, second = FIXED.split("1]. ")
    for chunks in (list(chain.stream("q")), asyncio.run(collect(chain.astream("q")))):
        assert answers(chunks) == [first + "1].", " " + second]
        assert [c["context"] for c in chunks if "context" in c] == [DOCS]
        assert "verdict" in chunks[-1]
        assert sum(chunks[1:], chunks[0])["verdict"].answer == FIXED
    assert chain.invoke("q")["answer"] == asyncio.run(chain.ainvoke("q"))["answer"] == FIXED


def test_by_sentence_the_first_sentence_is_out_before_the_model_is_done():
    written = []

    def tokens(_):
        for word in DRAFT.split(" "):
            written.append(word)
            yield word + " "

    chain = RunnablePassthrough.assign(answer=RunnableLambda(tokens)) | verified(by_sentence=True)
    stream = chain.stream({"input": "q", "context": DOCS})
    written_by_then = next(len(written) for chunk in stream if "answer" in chunk)
    assert written_by_then == DRAFT.split(" ").index("Requests") + 1


def test_by_sentence_a_refusal_follows_what_was_shown():
    draft = "Refunds are open for 30 days [1]. They cost 9 EUR [1]. They need 4 forms [2]."
    chain = rag_chain(draft) | verified(by_sentence=True)
    whole = chain.invoke("q")
    chunks = list(chain.stream("q"))
    shown = "Refunds are open for 30 days [1]."
    assert "".join(answers(chunks)) == f"{shown}\n\n{whole['answer']}"
    assert shown not in whole["answer"]
    assert not chunks[-1]["verdict"].ok
    assert answers((rag_chain(INVENTED) | verified(by_sentence=True)).stream("q")) == [
        whole["answer"]
    ]


def test_by_sentence_whatever_order_the_keys_arrive_in():
    step = verified(by_sentence=True)
    parts = [{"answer": DRAFT}, {"context": DOCS, "other": 1}, {"input": "q"}]
    chunks = list(step.transform(iter(parts)))
    assert "".join(answers(chunks)) == FIXED
    assert {"other"} <= set().union(*chunks)
    assert "".join(answers(step.stream({"input": "q", "context": DOCS, "answer": DRAFT}))) == FIXED
    for missing in ("answer", "context", "input"):
        with pytest.raises(KeyError, match=missing):
            list(step.transform(iter([p for p in parts if missing not in p])))
    with pytest.raises(ValueError, match="'input' changed"):
        list(step.transform(iter([*parts, {"input": " more"}])))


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
