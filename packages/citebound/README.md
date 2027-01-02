# citebound: catch RAG hallucinations before your users do

[![PyPI](https://img.shields.io/pypi/v/citebound.svg)](https://pypi.org/project/citebound/)
[![Python](https://img.shields.io/pypi/pyversions/citebound.svg)](https://pypi.org/project/citebound/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/92kareeem/citebound/blob/main/packages/citebound/LICENSE)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](https://github.com/92kareeem/citebound/blob/main/packages/citebound/pyproject.toml)

> **Renamed in 0.2.0.** This package was `sentinel-proof`. "Sentinel" collides
> with Microsoft Sentinel and HashiCorp Sentinel, so the library could not be
> found by the people who needed it. Change `sentinel_proof` to `citebound` in
> your imports; every other name is unchanged. The old package has a final shim
> release that forwards here, so pinned installs keep working.

**Check every sentence of an LLM answer against the retrieved context, before
it ships.** `citebound` is a hallucination guardrail for
retrieval-augmented generation (RAG). It checks that every number in the answer
appears in the evidence and that every citation points at a passage that
supports its sentence. Wrong citations are re-pointed, unsupported sentences
are removed, and an answer that is mostly unsupported is refused with a reason
code instead of being shown.

Pure Python. No dependencies, no model calls, no API key, no GPU. It runs in
process; runtime depends on answer and evidence size.
It works with LangChain, LlamaIndex, the OpenAI or Anthropic SDKs, or your own
retriever.

```bash
pip install citebound
```

Or **[try it in your browser](https://92kareeem.github.io/citebound/)** first:
the page runs citebound's TypeScript port, whose verdicts CI checks are
identical to this package's, and nothing you paste is uploaded.

**Use it when:**

- your RAG chatbot or document assistant **makes up numbers**: prices, dates,
  limits, percentages that are not in your documents;
- the model **cites the wrong source**, so a user who clicks `[2]` reads a
  passage that says nothing of the kind;
- you need an answer that is **grounded or refused**, not a faithfulness score
  you then have to put a threshold on;
- you want a **fast, deterministic check in CI** over a golden set of answers,
  with no judge model to pay for or keep stable;
- you work in a regulated domain (legal, finance, healthcare, HR policy) and
  have to show **which passage each sentence came from**.

```python
from citebound import verify, passages_from_texts

passages = passages_from_texts([
    "Customers may request a refund within 30 days of purchase.",
    "Refund requests above 500 USD require manager approval.",
])

answer = (
    "Customers can get a refund within 30 days [1]. "
    "Requests above 500 USD need manager approval [1]. "
    "Refunds are processed in 2 business days [2]."
)

v = verify(answer, passages, citation_style="numeric")

v.ok                  # True: 2 of 3 claims survive, under the 50% strip limit
v.answer              # "Customers can get a refund within 30 days [1]. Requests above 500 USD need manager approval [2]."
v.repaired_citations  # 1: the second claim cited [1] but only [2] supports it
v.stripped            # the "2 business days" claim: no passage contains a 2
v.safe_text()         # the verified answer, or refusal prose if v.ok is False
```

Three things happened there, and all of them are things an LLM judge would
have scored rather than fixed:

1. A fabricated figure was **stripped**, and the rest of the answer still shipped.
2. A citation that pointed at the wrong passage was **repaired** to the right
   one, so a reader who clicks it lands on the text that supports the sentence.
3. The result is a **verdict with per-claim detail**, not a float.

## Why a deterministic gate

LLM-judge metrics (faithfulness, groundedness) are the right tool for *measuring*
a pipeline offline. They are the wrong *last line* in production: a judge can be
wrong in exactly the way the model was, it costs a model call per answer, and it
returns a score, which leaves you to pick a threshold and still ship the whole
answer or none of it.

This gate uses deterministic string rules to remove claims that fail its checks.
Those rules can still accept unsupported claims. It is deliberately **limited**:
it checks lexical overlap and numbers, not semantic entailment, because a
deterministic checker that tried to be clever about paraphrase produces false
refusals on good answers. Use it *under* your judge, not instead of it. The two
catch different things.

The design and its measured trade-offs come from running it in production inside
[Citebound](https://github.com/92kareeem/citebound), where it is the
last node before the user. The relevant decision record is
[ADR 0003: grounding is deterministic, and deliberately weak](https://github.com/92kareeem/citebound/blob/main/docs/adr/0003-grounding-is-deterministic-not-only-an-llm-judge.md).

## What it checks, per sentence

An English polarity guard also rejects explicit negation, modality, comparison
and time-order changes, and partial-to-universal quantifier changes, but only
when the claim repeats an evidence sentence almost word for word. In real
answers that is rare. The guard also applies to replacement citations. It does
not infer operator scope in arbitrary paraphrases, resolve conflicting sources, or verify
entity/amount relationships. Universal-to-partial weakening remains allowed.

| Check | Outcome |
|---|---|
| Content words overlap the cited passages (≥ 25% by default) and every number in the sentence appears in one of them | **supported**: kept as written |
| The cited passages fail, but another retrieved passage passes | **repaired**: kept, citation re-pointed |
| No retrieved passage passes | **stripped**: removed from the answer |

Then: if more than `max_stripped_ratio` (default 50%) of the claims were
stripped, `ok` is `False`, `answer` is empty and `refusal` is
`UNVERIFIABLE_ANSWER`. An answer with no parseable citations at all fails
closed. The model's own refusal token (`INSUFFICIENT_CONTEXT`) passes through
as `is_refusal=True` with reason `INSUFFICIENT_EVIDENCE`.

An answer with no surviving claims also refuses at
`max_stripped_ratio=1`; raising the limit permits a smaller supported subset,
never an empty successful answer. Both thresholds must be finite numbers in
`[0, 1]`, and `citation_style` must be `"tag"` or `"numeric"`. Invalid options
raise `ValueError` (CLI usage errors exit with status 2).

Details that came from real failures, each with a test:

- Numbers echoed from the **question** are not fabrications ("is 20 days inside
  the window?" may restate 20 when the evidence says 30).
- A sentence citing **several passages at once** (`[1][2][3]` after a summary)
  is supported by their union, but each sentence keeps only the passages it
  actually rests on.
- **List markers** (`1.`), **lead-ins** ("The main ones are:"),
  **pleasantries** ("I hope this helps!") and passage ids
  the model wrote into the prose are not claims and are not counted.
- `【1】`, `[ chunk: id ]` and full-width brackets are read as citations;
  `[sic]` is not.
- `1,200` and `1200` are the same number, and so are `4.0` and `4`, "thirty"
  and `30`, "5:00 pm" and `17:00`. `3.10` and `3.1` are not. Zero to three
  written as words need a unit to be checked: "two days" is, "the two women"
  is not, because the passage may simply name them.

## Citation styles

| `citation_style` | What the model writes | Mapped to |
|---|---|---|
| `"numeric"` | `[1]`, `[2, 3]`, `[1][2]` | 1-based position in `passages` |
| `"tag"` (default) | `[chunk:<id>]` | `Passage.id` |

Numeric is what most RAG prompts already use, so for most stacks nothing in the
prompt changes. The verified answer is written back in the same style.

## Bring your own retriever

```python
from citebound import from_langchain, from_llamaindex, Passage

passages = from_langchain(retriever.invoke(question))        # LangChain Documents
passages = from_llamaindex(retriever.retrieve(question))     # LlamaIndex nodes / NodeWithScore
passages = [Passage(text=row.text, id=row.id, source=row.url) for row in my_rows]
```

The adapters are duck-typed: this package imports neither library. A `Passage`
needs only `text`; `section` (a heading path such as `Item 7.2 > Refunds`) is
counted as evidence, and `source`/`page` ride along into the verdict for display.

## Inside LangChain and LlamaIndex

One step at the end of a chain, or one call around a query engine, and only
checked answers come out (citebound 0.5.0 and later):

```python
from langchain_core.runnables import RunnablePassthrough
from citebound.langchain import verified

def numbered(inputs):
    return "\n\n".join(f"[{i}] {d.page_content}" for i, d in enumerate(inputs["context"], 1))

answer = RunnablePassthrough.assign(context=numbered) | prompt | llm
rag = (
    {"input": RunnablePassthrough(), "context": retriever}
    | RunnablePassthrough.assign(answer=answer)
    | verified()
)

rag.invoke(question)["answer"]   # the checked answer, or a refusal
rag.invoke(question)["verdict"]  # what was kept, repaired or removed
```

```python
from llama_index.core.query_engine import CitationQueryEngine
from citebound.llamaindex import verified

engine = verified(CitationQueryEngine.from_args(index))
response = engine.query(question)  # the checked answer, or a refusal
response.metadata["citebound"]     # what was kept, repaired or removed
```

The model must cite passages by number, which LlamaIndex's `CitationQueryEngine`
asks for and your LangChain prompt has to. An answer without citations is
refused. A chain's own event stream (`astream_events`) still shows the unchecked
draft.

When streaming, the answer arrives in one piece, after the check. To show each
sentence as soon as it has passed (citebound 0.6.0 and later):

```python
rag = ... | verified(by_sentence=True)            # then rag.stream(question)

engine = verified(CitationQueryEngine.from_args(index, streaming=True), by_sentence=True)
```

The verdict comes with the last piece. If most of the answer turns out to be
unsupported, a refusal follows the sentences already shown: see
[Streaming](#streaming).

Neither library is installed for you. Both add-ons are tested nightly against
the latest release, and against `langchain-core` 0.3.0 and `llama-index-core`
0.12.0.

## Streaming

Check an answer while the model is still writing it (citebound 0.5.0 and later):

```python
from citebound import VerifiedStream

stream = VerifiedStream(passages, question, citation_style="numeric")
for token in llm_tokens:
    show(stream.feed(token))  # "" until a sentence has passed
show(stream.finish())

stream.verdict                # the same verdict verify() gives
```

A sentence is held back until its citation arrives, checked, and only then
released, so a sentence that fails is never shown. It takes the same options as
`verify`, and both run the same code.

Whether most of an answer is unsupported is known only at its end. If it is
then refused, the sentences already shown did each pass, and `finish()` returns
the refusal to show after them. If a partial answer must never be seen,
use `verify` on the whole answer, or replace the shown text with
`stream.verdict.safe_text()`.

## Show the source sentence

"Source: document 3" leaves the reader to search it. `quotes` finds the sentence
behind each claim, with its offsets, so you can highlight it (citebound 0.6.0
and later):

```python
from citebound import quotes

for claim in verdict.claims:
    for quote in quotes(claim, passages):
        quote.text                 # "Customers may request a refund within 30 days of purchase."
        quote.start, quote.end     # where it is in the passage's text
        quote.match                # 0.0 to 1.0
        quote.url                  # opens the source page at this sentence, highlighted
```

`url` is set when the passage's `source` is a web address. It is an ordinary
link that current browsers scroll to and highlight.

`match` is the share of the claim's words found in the quote. Use it to tell a
close quote from a loose one. On [SciFact](benchmark/quotes/run.py), 773 reworded scientific claims whose
evidence experts marked by hand, the quote is a marked sentence 54% of the time,
70% where `match` is at least 0.5, and 21% for a sentence picked at random. An
answer that follows its source closely is an easier case.

## Provenance a reader can check

Give a passage its span and the source file's checksum, and it gets a hash
anyone can recompute in any language:

```python
p = Passage(text=quote, document_sha256=sha, char_start=120, char_end=410).with_provenance()
p.provenance_hash   # sha256(f"{sha}|120|410|{quote}")
```

Publish the hash with the citation. A client that holds the file can prove the
quote is that exact span of that exact file, without trusting the server.
Citebound's web UI does this in the browser with WebCrypto on every citation.

## CLI

```bash
citebound check --answer answer.txt --passages passages.json --numeric
echo "Refunds take 30 days [1]." | citebound check --passages passages.json --numeric --json
```

Exit code 0 when verified, 1 when not. `--json` gives the full verdict, claims
included. `passages.json` is a list of strings or of objects with a `text`
field. Useful as a CI step over a golden set of answers.

## API

```python
verify(answer, passages, question="", *, citation_style="tag",
       max_stripped_ratio=0.5, min_lexical_overlap=0.25, checks=()) -> Verdict
```

`Verdict`: `ok`, `answer`, `claims` (each with `text`, `status`, `cited`,
`supported_by`, `unsupported_numbers`), `stripped_ratio`, `cited_ids`,
`repaired_citations`, `refusal`, `is_refusal`, `passed`, `stripped`, `safe_text()`.

Also exported: `VerifiedStream`, `quotes`, `Quote`, `Passage`, `passages_from_texts`, `from_langchain`,
`from_llamaindex`, `provenance_hash`, `check_provenance`, `document_sha256`,
`normalize_citations`, `strip_citations`, `RefusalReason`, `refusal_text`,
`is_refusal`, `names_in_evidence`, `unseen_names`.

## Add your own judge

The built-in checks compare words and figures, not meaning. To cover meaning
too, pass any function that takes a claim and its evidence and returns `True`
or `False`: an NLI model, an LLM judge, a business rule.

```python
def entailed(claim: str, evidence: str) -> bool:
    return my_model.score(premise=evidence, hypothesis=claim) > 0.5

verify(answer, passages, citation_style="numeric", checks=[entailed])
```

A check runs only on claims that already passed the built-in ones, so you pay
for a model call only where one can matter, and a lenient judge can never
approve an invented figure. A rejected claim is tried against the other
retrieved passages, then stripped. Return a boolean, not a score: anything
else raises `TypeError`, because `0.2` would otherwise count as a yes.

One check is included. `names_in_evidence` rejects a claim holding a name its
evidence never mentions ("Dr Rao signed off" against "Dr Mehta signed off"):

```python
from citebound import names_in_evidence, verify

verify(answer, passages, citation_style="numeric", checks=[names_in_evidence])
```

It is off by default because it is strict. On prose in RAGTruth's held-out
split, 41 to 44% of the sentences it flags are hallucinated, against 5 to 6% of
all sentences. The rest are correct sentences that add common knowledge, and it
finds only 8 to 9% of all hallucinated sentences. It does no better than chance
on structured data such as JSON, and it does not suit German, which capitalises
every noun. `unseen_names(claim, evidence)` lists the names instead, for sending
those sentences to a reviewer.

### Add a trained detector

For flipped negations and misplaced names or figures, add
[LettuceDetect UltraBERT](https://huggingface.co/KRLabsOrg/lettucedect-ultrabert-380m)
(citebound 0.4.0 and later):

```bash
pip install "citebound[detector]"
```

```python
from citebound.detector import lettucedetect

check = lettucedetect()  # load once and reuse; the first call downloads 1.5 GB
verify(answer, passages, citation_style="numeric", checks=[check])
```

| Known error added to a real answer | Rules alone | With the detector |
|---|---:|---:|
| Figure the source never mentions | 96% | 96% |
| Unit swapped | 90% | 94% |
| Figure from elsewhere in the source | 8% | 79% |
| Negation flipped | 2% | 60% |
| Name from elsewhere in the source | 0% | 62% |

It is stricter on correct answers too. On 400 of RAGTruth's held-out answers,
hallucinated ones with a sentence flagged rose from 68% to 89%, and clean ones
from 24% to 39%. Use it where a missed error costs more than a dropped sentence.
It took about 0.3 seconds per claim on a small laptop GPU.

Loading it runs the Python code published with the model, pinned to one
reviewed commit. A plain `pip install citebound` includes none of this.

## How it fits with other tools

Most hallucination tooling *measures*: it returns a score from a judge model or
a trained classifier. `citebound` *enforces*: it edits the answer and
decides whether it ships. They are complementary, and the strongest setup uses
both.

| | Typical use | Needs a model | Output | Changes the answer |
|---|---|---|---|---|
| LLM-as-judge metrics (Ragas faithfulness, DeepEval) | Offline evaluation of a pipeline | Yes, a call per answer | A score | No |
| Hallucination classifiers (HHEM, Lynx, LettuceDetect) | Detection, monitoring | Yes, local or hosted | A score or labelled spans | No |
| Guardrail frameworks (NeMo Guardrails, Guardrails AI) | Policy rails around the model | Usually, for fact checks | Pass, fail or reask | Sometimes, by reasking |
| **citebound** | The last step before an answer is shown | **No** | Per-sentence verdict | **Yes**: re-points citations, strips claims, refuses |

Use a judge or classifier to catch paraphrase that misstates its source, which
this gate cannot see (see below); it plugs in as a [check](#add-your-own-judge). Use this gate so that a fabricated number or a
wrong citation never reaches a user, whatever the judge said.

## FAQ

### How do I detect hallucinations in a RAG answer without an LLM judge?

Ask the model to cite passages (`[1]`, `[2]`), then pass the answer and the
retrieved passages to `verify()`. Each sentence is checked against the
passages it cites: its numbers must appear there and its content words must
overlap. The verdict lists every claim as supported, repaired or stripped.

### How do I check that an LLM's citations are correct?

The same call. A citation is valid only if the passage it points at supports
the sentence. If another retrieved passage supports it instead, the citation is
rewritten to point there (`v.repaired_citations` counts them). A citation to a
passage that was never retrieved (`[9]` when there are three) is never
trusted: the sentence is re-pointed to a retrieved passage that supports it,
or removed.

### How do I stop my LLM from making up numbers?

Prompts reduce it; they do not prevent it. `verify()` removes any sentence
containing a figure (`30 days`, `$1,200`, `4.5%`) that is not in the retrieved
text, and refuses the answer if too much has to go. Numbers the user typed in
the question are allowed, because restating them is not fabrication.

### Does it work with LangChain, LlamaIndex or the OpenAI SDK?

Yes. `from_langchain(docs)` and `from_llamaindex(nodes)` turn retriever output
into passages, without importing either library. To check every answer a chain or
query engine gives, see [Inside LangChain and LlamaIndex](#inside-langchain-and-llamaindex). With a raw SDK, pass the
passage strings to `passages_from_texts` and the completion text to `verify`.
Nothing changes in your prompt if it already asks for `[1]`-style citations.

### Does it need a GPU, an API key or network access?

No. It is string processing in the standard library, with no dependencies, so
it runs anywhere Python 3.10+ runs, including AWS Lambda and air-gapped hosts.

### Is it a replacement for Ragas, DeepEval or an NLI model?

No. Those judge meaning; this gate checks evidence. Run them for evaluation and
for paraphrase, and run this on every answer as the deterministic floor.

### What happens when the answer can't be verified?

`v.ok` is `False`, `v.answer` is empty, and `v.refusal` says why
(`UNVERIFIABLE_ANSWER`, `INSUFFICIENT_EVIDENCE`). `v.safe_text()` returns
refusal prose that never leaks the unverified draft.

## How accurate is it

Measured on two [benchmarks](https://github.com/92kareeem/citebound/tree/main/packages/citebound/benchmark),
both in CI, and published whether or not the numbers flatter us. Very few
verification tools publish either figure; the second one is the one that matters.

| Metric | Hand-written, 52 pairs | **Derived from RAGTruth, 134 pairs** |
|---|---|---|
| Pair accuracy | 63% (33 of 52) | **24% (32 of 134)** |
| Wrong claims caught | 34 of 51 | 38 of 134 |
| Right claims dropped | 3 of 53 | 16 of 134 |

The hand-written set mutates one operator or one unit at a time, so it says
which specific failures the gate can see. The derived set is built from
[RAGTruth](https://arxiv.org/abs/2401.00396)'s human-labelled hallucination
spans: every sentence was written by a production model and judged by somebody
other than us, so it says how much of the real problem that reaches. **Read 24%
as the share of real hallucinations a deterministic layer catches on its own,
never as a detection rate.**

Both numbers come from pair accuracy, which is deliberately hard to game: you
score only when the wrong claim is rejected *and* its near-identical right
twin is kept. Refusing everything scores zero. Accepting everything scores zero.

Where it is strong: fabricated figures, a figure quoted with the wrong unit,
citation repair and number formatting. Where it is weak: a flipped negation,
modality or comparison, which it sees only when the claim repeats the passage
almost word for word; a real name or figure used in the wrong place;
paraphrase below the lexical overlap floor; and information simply absent from
the passages phrased in the source's own vocabulary. That is the gap an
optional semantic tier is for, and it is why this gate is a floor under a
judge rather than a replacement for one.

On 827 real answers with one known error added, it catches 96% of invented
figures and 90% of swapped units, and almost no flipped negations or misplaced
names. [Results next to five trained detectors](https://github.com/92kareeem/citebound/tree/main/packages/citebound/benchmark/edits).

**Use it on prose, not raw records.** False alarms depend on the source. On
RAGTruth's held-out answers, these are the correct ones that had at least one
sentence stripped:

| Source | Correct answers with a sentence stripped |
|---|---:|
| News articles, summarised | 5% (34 of 696) |
| Web passages, for question answering | 16% (115 of 740) |
| JSON business records, described in prose | 78% (249 of 321) |

A record says `"OutdoorSeating": true` and the answer says "offers outdoor
seating", which share no whole word. Writing each record out as sentences first
brought 78% down to 55%, but hallucinated answers flagged also fell, from 85% to
63%. For data like this, compare the fields directly instead.

Run both yourself, and score your own tool on identical inputs — `cases.jsonl`
is plain JSONL for exactly that:

```bash
python benchmark/run.py                           # hand-written
python benchmark/run.py --dir benchmark/derived   # derived from RAGTruth
```

## What it is not

- Not an entailment model. "The policy allows returns for a month" against a
  passage saying "30 days" is **stripped**, because no overlap carries the
  claim. Pair the gate with an NLI model or an LLM judge for paraphrase.
- Not a retriever quality metric. If the right passage was never retrieved, the
  gate refuses correctly and tells you nothing about why. That is what the
  casebook and gap report in Citebound are for.
- English-only polarity guard. Words are matched in any script (Chinese,
  Japanese and Thai on character pairs), with function-word lists for ten
  languages; elsewhere function words count as overlap. Contributions
  welcome, with a test.

## License

Apache-2.0. The Citebound platform this was extracted from is AGPL-3.0; this
package is licensed separately so it can be used anywhere.
