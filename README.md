<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/citebound-mark-dark.svg">
  <img src="docs/assets/citebound-mark-light.svg" width="112" height="112" alt="Citebound logo: a citation bracket that folds into a tick">
</picture>

# Citebound

### Stop RAG hallucinations. Verify every citation and every number in an LLM answer before your users see it.

**Citebound is a deterministic hallucination guardrail for retrieval-augmented generation (RAG) and AI agents.** It checks each sentence an LLM writes against the passage that sentence cites, **re-points citations** that point at the wrong source, **strips claims** the evidence doesn't support, and **refuses answers** it can't ground. It needs no model call, no API key, no GPU, and no network, and it gives the same verdict on every run.

**Python library** (`pip install citebound`) · **JavaScript / TypeScript** (`npm install citebound`, [same verdicts](packages/citebound-js)) · **MCP server** (`uvx citebound-mcp`) · **Works with** LangChain · LlamaIndex · LangGraph · OpenAI · Anthropic · Claude · Cursor · VS Code

[![PyPI](https://img.shields.io/pypi/v/citebound?label=PyPI&color=0f766e)](https://pypi.org/project/citebound/)
[![npm](https://img.shields.io/npm/v/citebound?label=npm&color=cb3837)](https://www.npmjs.com/package/citebound)
[![MCP server](https://img.shields.io/pypi/v/citebound-mcp?label=citebound-mcp&color=6f42c1)](https://pypi.org/project/citebound-mcp/)
[![Downloads](https://img.shields.io/pypi/dm/citebound?label=downloads&color=10b981)](https://pypi.org/project/citebound/)
[![Python](https://img.shields.io/pypi/pyversions/citebound)](https://pypi.org/project/citebound/)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-io.github.92kareeem%2Fcitebound-6f42c1)](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.92kareeem/citebound)
[![Framework compatibility](https://github.com/92kareeem/citebound/actions/workflows/mcp-compat.yml/badge.svg)](https://github.com/92kareeem/citebound/actions/workflows/mcp-compat.yml)
[![Zero dependencies](https://img.shields.io/badge/dependencies-zero-success)](packages/citebound/pyproject.toml)
[![No API key](https://img.shields.io/badge/API%20key-not%20required-success)](#quickstart)
[![License: Apache-2.0](https://img.shields.io/badge/library-Apache--2.0-blue.svg)](packages/citebound/LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/92kareeem/citebound?style=social)](https://github.com/92kareeem/citebound)

### **[🧪 Try it in your browser →](https://92kareeem.github.io/citebound/)**
<sub>Runs locally in your browser, with the same verdicts as the Python package. Nothing you paste is uploaded.</sub>

<a href="https://92kareeem.github.io/citebound/"><img src="docs/assets/playground-demo.gif" width="800" alt="The citebound playground checking an answer as it is typed, with the source sentence highlighted under each claim it keeps: a citation pointing at the wrong passage is re-pointed, a sentence with an invented figure is stripped, and changing 30 days to 90 days gets the whole answer refused"></a>

[Quickstart](#quickstart) · [How it works](#how-it-works) · [Integrations](#integrations) · [MCP server](#mcp-server-for-claude-cursor-vs-code-and-any-agent) · [Accuracy](#how-accurate-is-it-really) · [Comparison](#citebound-vs-llm-judges-classifiers-and-guardrail-frameworks) · [FAQ](#faq) · [Reference platform](#the-reference-platform)

</div>

---

## What it does, in one diff

Your retriever returned two passages:

> **[1]** Customers may request a refund within 30 days of purchase.
> **[2]** Refund requests above 500 USD require manager approval.

Your LLM wrote an answer. Citebound fixed it before it shipped:

```diff
- Customers can get a refund within 30 days [1]. Requests above 500 USD need manager approval [1]. Refunds are processed in 2 business days [2].
+ Customers can get a refund within 30 days [1]. Requests above 500 USD need manager approval [2].
```

- ✅ **Kept** the first sentence: "30 days" is in passage 1.
- 🔁 **Repaired** the second sentence: it cited `[1]`, but only `[2]` supports it, so a reader who clicks the citation now lands on the right text.
- ✂️ **Stripped** the third sentence: "2 business days" appears in no passage. The model made it up.

An LLM judge would have *scored* this answer. Citebound **fixed it**, with no model call, in about a millisecond.

---

## Use Citebound when

- your **RAG chatbot or document assistant makes up numbers**: prices, dates, limits, or percentages that aren't in your documents;
- your model **cites the wrong source**, so a user who clicks `[2]` reads a passage that says nothing of the kind;
- you need answers that are **grounded or refused**, not a faithfulness score you then have to put a threshold on;
- you want a **fast, deterministic check in CI** over a golden set of answers, with no judge model to pay for or keep stable;
- you work in a **regulated domain** (legal, finance, healthcare, insurance, HR policy) and have to show **which passage each sentence came from**;
- your **AI agent** answers from files, a vector store, or search results, and should check its own answer before replying.

---

## Quickstart

```bash
pip install citebound
```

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
v.repaired_citations  # 1
v.stripped            # the "2 business days" claim
v.claims              # per sentence: supported | repaired | stripped, and why
v.safe_text()         # the verified answer, or refusal prose if v.ok is False
```

**Requirements:** Python 3.10+. **Zero dependencies.** The library uses only the standard library, so it installs anywhere Python runs: AWS Lambda, Docker, air-gapped servers, even the browser.

Most RAG prompts need **no changes**, because Citebound reads the `[1]`, `[2]` citations they already emit. Tag-style citations (`[chunk:a1b2]`) work too.

**JavaScript or TypeScript?** Run `npm install citebound`. It is the same gate ([source and docs](packages/citebound-js)): zero dependencies, Node 18+, browsers and edge runtimes, with adapters for LangChain.js and LlamaIndex.TS and an example for the Vercel AI SDK. Its verdicts are byte-identical to the Python library's, checked in CI against more than 5,500 recorded Python verdicts.

---

## How it works

```mermaid
flowchart LR
  A["LLM answer with [n] citations"] --> B["1. Resolve citations"]
  B --> C["2. Check each claim<br/>figures · word overlap · polarity · units"]
  C -->|cited passage supports it| D["Keep"]
  C -->|a different passage supports it| E["3. Re-point citation"]
  C -->|no passage supports it| F["Strip sentence"]
  D --> G{"4. Too much stripped?"}
  E --> G
  F --> G
  G -->|no| H["✅ Verified answer"]
  G -->|yes| I["⛔ Refusal with reason code"]
```

Four steps run on every answer:

1. **Resolve citations.** `[1]` must point at a passage that was actually retrieved. A citation to a passage that doesn't exist becomes `missing-1` instead of being silently dropped.
2. **Check each claim against the passage it cites.**
   - Content-word overlap must clear a floor (25% by default).
   - Every figure in the claim must appear in the cited evidence.
   - Polarity must agree when the claim repeats a passage almost word for word: negation, modality (`must` vs `may`), comparison direction (`above` vs `below`), time order (`before` vs `after`), and quantifier strength. In freer wording a flipped meaning gets through.
   - Figures are bound to their units, so "30 days" can't support "30 months".
3. **Repair what can be repaired.** If a *different* retrieved passage supports the claim, the citation is re-pointed there instead of the claim being deleted. A wrong pointer is a formatting failure, not a lie.
4. **Strip, then refuse.** Unsupported sentences are removed. If more than half the claims are removed (configurable), the whole answer is refused with a reason code. The refusal **never includes the rejected draft**, because that draft is exactly the text the system just decided it couldn't stand behind.

**Details from real production failures, each one covered by a test:**

| Situation | What Citebound does |
|---|---|
| The user's question contains a number ("is 20 days inside the window?") | Restating it isn't treated as fabrication |
| One sentence cites `[1][2][3]` after a summary | It's checked against all three passages together, but keeps only the citations it actually relies on |
| List markers (`1.`), lead-ins ("The main ones are:"), pleasantries ("I hope this helps!") | These aren't treated as claims |
| `【1】`, `[ chunk: id ]`, full-width brackets | Read as citations. `[sic]` isn't |
| `1,200` vs `1200`, `4.0` vs `4`, "thirty" vs `30`, "5:00 pm" vs `17:00` | Treated as the same number |
| "The two women argued" (zero to three in words, with no unit) | Not held to the passage, which may simply name them. "Two days" is |
| The model replies `INSUFFICIENT_CONTEXT` | Passed through as a proper refusal (`INSUFFICIENT_EVIDENCE`) |
| The answer contains no parseable citations | Fails closed |

---

## Integrations

### LangChain

```python
from citebound import verify, from_langchain

docs = retriever.invoke(question)                 # list[Document]
answer = chain.invoke({"question": question, "context": docs})

v = verify(answer, from_langchain(docs), question, citation_style="numeric")
print(v.safe_text())
```

Or as the last step of a chain that returns `input`, `context` and `answer` (0.5.0 and later), so nothing unchecked comes out:

```python
from citebound.langchain import verified

rag = rag_chain | verified()                      # replaces "answer", adds "verdict"
```

### LlamaIndex

```python
from citebound import verify, from_llamaindex

nodes = retriever.retrieve(question)              # list[NodeWithScore]
v = verify(llm_answer, from_llamaindex(nodes), question, citation_style="numeric")
```

Or around a whole query engine (0.5.0 and later):

```python
from citebound.llamaindex import verified

engine = verified(CitationQueryEngine.from_args(index))
```

### Vercel AI SDK

```ts
import { verified } from "citebound/ai-sdk";      // npm, 0.2.0 and later

const model = wrapLanguageModel({ model: anyModel, middleware: verified(passages, { question }) });
```

Full examples: [Python](packages/citebound#inside-langchain-and-llamaindex), [JavaScript](packages/citebound-js#with-the-vercel-ai-sdk).

The adapters are duck-typed: Citebound imports **neither** library, so it never pins your LangChain or LlamaIndex version.

### OpenAI SDK

```python
from openai import OpenAI
from citebound import verify, passages_from_texts

client = OpenAI()
docs = my_retriever(question)                     # list[str]
context = "\n\n".join(f"[{i}] {d}" for i, d in enumerate(docs, 1))

resp = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": CITE_PROMPT},   # see "The prompt" below
        {"role": "user", "content": f"{context}\n\nQuestion: {question}"},
    ],
)

v = verify(resp.choices[0].message.content, passages_from_texts(docs), question, citation_style="numeric")
print(v.safe_text())
```

### Anthropic SDK (Claude)

```python
import anthropic
from citebound import verify, passages_from_texts

client = anthropic.Anthropic()
docs = my_retriever(question)
context = "\n\n".join(f"[{i}] {d}" for i, d in enumerate(docs, 1))

msg = client.messages.create(
    model=MODEL,
    max_tokens=1024,
    system=CITE_PROMPT,
    messages=[{"role": "user", "content": f"{context}\n\nQuestion: {question}"}],
)

v = verify(msg.content[0].text, passages_from_texts(docs), question, citation_style="numeric")
```

### LangGraph: as the last node before the user

```python
from citebound import verify

def grounding_gate(state):
    v = verify(state["draft"], state["passages"], state["question"], citation_style="numeric")
    return {"answer": v.safe_text(), "grounded": v.ok, "verdict": v}

graph.add_node("grounding_gate", grounding_gate)
graph.add_edge("synthesizer", "grounding_gate")
```

### Your own retriever

```python
from citebound import Passage

passages = [
    Passage(text=row.text, id=row.id, source=row.url, section="Policy > Refunds", page=4)
    for row in rows
]
```

A `Passage` needs only `text`. `section` (a heading path) is counted as evidence, and `source` and `page` are carried into the verdict for display.

### Streaming: show sentences as they pass

With 0.5.0 and later you can check an answer while the model is still writing it:

```python
from citebound import VerifiedStream

stream = VerifiedStream(passages, question, citation_style="numeric")
for token in llm_tokens:
    show(stream.feed(token))                      # "" until a sentence has passed
show(stream.finish())
stream.verdict                                    # the same verdict verify() gives
```

Each sentence is held back until its citation arrives and it passes, so a sentence that fails is never shown. [What happens if the answer is refused at the end](packages/citebound#streaming), and [the same in JavaScript](packages/citebound-js#streaming).

### Show the exact source sentence

With 0.6.0 and later, `quotes` finds the sentence behind each claim. Highlight it, or link to it: `quote.url` opens the source web page scrolled to that sentence.

```python
from citebound import quotes

for claim in v.claims:
    for quote in quotes(claim, passages):
        print(claim.text, "->", quote.text, quote.url)
```

[How often it is the sentence an expert would pick](packages/citebound#show-the-source-sentence), and [the same in JavaScript](packages/citebound-js#show-the-source-sentence).

### The prompt: make answers checkable

Citebound can only verify what's cited. Add this to any answer-from-documents step:

```text
Answer only from the numbered passages.
Cite every sentence with the passage it comes from, as [n].
Copy numbers, dates and amounts exactly as they appear in the passages.
If the passages do not answer the question, reply exactly: INSUFFICIENT_CONTEXT
```

### CI: a hallucination regression test

**CLI** (exit code `0` = verified, `1` = not verified):

```bash
citebound check --answer answer.txt --passages passages.json --numeric
echo "Refunds take 90 days [1]." | citebound check --passages passages.json --numeric --json
```

**GitHub Actions:**

```yaml
- run: pip install citebound
- run: citebound check --answer evals/answer.txt --passages evals/passages.json --numeric
```

**pytest over a golden set:**

```python
import json, pathlib, pytest
from citebound import verify, passages_from_texts

CASES = [json.loads(line) for line in pathlib.Path("golden.jsonl").read_text().splitlines()]

@pytest.mark.parametrize("case", CASES)
def test_answer_is_grounded(case):
    v = verify(case["answer"], passages_from_texts(case["passages"]),
               case.get("question", ""), citation_style="numeric")
    assert v.ok, v.stripped
```

---

## MCP server for Claude, Cursor, VS Code and any agent

`citebound-mcp` puts the same check behind one MCP tool, `verify_answer`, so **an agent can fact-check its own answer against its sources before replying.** It runs locally over stdio, with no model, no network, and no API key. Nothing you verify leaves your machine.

[![Install in Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=citebound&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJjaXRlYm91bmQtbWNwIl19)
[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_citebound-0098FF?style=flat-square&logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=citebound&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22citebound-mcp%22%5D%7D)

**One command** (requires [`uv`](https://docs.astral.sh/uv/)):

```bash
claude mcp add --scope user citebound -- uvx citebound-mcp   # Claude Code
codex mcp add citebound -- uvx citebound-mcp                 # OpenAI Codex CLI
gemini mcp add citebound uvx citebound-mcp                   # Gemini CLI
```

**One JSON block** for config-file clients:

```json
{
  "mcpServers": {
    "citebound": { "command": "uvx", "args": ["citebound-mcp"] }
  }
}
```

| Client | Where the block goes |
|---|---|
| Claude Desktop | `claude_desktop_config.json` (Settings → Developer → Edit Config) |
| Cursor | `.cursor/mcp.json` or `~/.cursor/mcp.json` |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` |
| VS Code (Copilot agent mode) | `.vscode/mcp.json`, using the key `servers` instead of `mcpServers` |
| Cline, Roo Code, LM Studio, Zed, Goose, Continue, JetBrains AI | Same `command` and `args` in each client's MCP settings |

**With Docker** (no Python needed), as the client's command:

```bash
docker run -i --rm --network none ghcr.io/92kareeem/citebound-mcp
```

**Over HTTP** (shared dev boxes, remote agents):

```bash
uvx citebound-mcp --transport streamable-http --host 0.0.0.0 --port 8765   # → http://<host>:8765/mcp
```

**From agent frameworks:** the OpenAI Agents SDK, LangChain/LangGraph (`langchain-mcp-adapters`), and Pydantic AI are **tested nightly in CI** against their latest releases, along with the official MCP Inspector. Google ADK, LlamaIndex, CrewAI, AutoGen, Semantic Kernel, Mastra, Vercel AI SDK, and n8n all have MCP clients that accept the same `command` and `args`. Examples are in the [server README](packages/citebound-mcp/README.md).

**What the agent gets:**

- the `verify_answer` tool, which returns `ok`, `safe_text`, a one-line `summary`, and per-claim verdicts;
- the `cite_for_verification` prompt, which tells the model how to draft checkable answers;
- the `citebound://about` resource.

Listed in the **[official MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.92kareeem/citebound)** as `io.github.92kareeem/citebound`, and on **[Glama](https://glama.ai/mcp/servers/92kareeem/citebound)**.

---

## How accurate is it, really

Two benchmarks run in CI, and a third compares Citebound with trained detectors. Of the first two, the one derived from human labels matters more, and it's the kind most verification tools don't publish.

| Metric | Hand-written, 52 pairs | **Derived from RAGTruth, 134 pairs** |
|---|---|---|
| **Pair accuracy** | 63% (33 of 52) | **24% (32 of 134)** |
| Wrong claims caught | 34 of 51 | 38 of 134 |
| Right claims dropped | 3 of 53 | 16 of 134 |

- **The hand-written set** changes one operator or one unit at a time. It shows exactly which kinds of failure the gate can see.
- **The derived set** is built from [RAGTruth](https://arxiv.org/abs/2401.00396)'s human-labelled hallucination spans. Every sentence was written by a production model and judged by someone other than us, so it shows how much of the real-world problem the gate reaches.

**Read 24% as the share of real hallucinations a deterministic layer catches on its own, not as a detection rate.** The gap between the two columns is the honest limit of this approach. A lexical gate sees an invented figure and a swapped unit. It rarely sees a flipped meaning, and never a paraphrase, or a fabrication phrased in the source's own words. That's what a judge or NLI model is for, and Citebound is the **floor underneath one**, not a replacement. [Plug yours in](packages/citebound#add-your-own-judge) with `checks=[...]`: it runs only on claims that already passed, so it can reject one but never approve an invented figure.

**Why pair accuracy?** One-sided metrics are easy to game: a verifier that refuses everything never wrongly accepts anything, and it's useless. With pair accuracy, you score only by rejecting the bad claim **and** keeping its near-identical good twin. Refusing everything scores zero, and so does accepting everything.

**Where it's strong:**
- fabricated figures
- figures quoted with the wrong unit
- citation repair
- number formatting

**Where it's weak:**
- negation, modality and reversed comparisons, unless the claim repeats the passage almost word for word
- a real name or figure from the passage, used in the wrong place
- paraphrase below the word-overlap floor
- missing information phrased in the source's own vocabulary

```bash
cd packages/citebound
python benchmark/run.py                          # hand-written: 52 pairs, 16 failure classes
python benchmark/run.py --dir benchmark/derived  # 134 pairs from RAGTruth's human labels
python benchmark/run.py --check                  # fail if any class or pinned case regressed
```

Both run in under a second, with no model and no network. In CI, each individual case is pinned by content hash against a reviewed baseline, so an improvement in one class can never hide a regression in a single case. `cases.jsonl` is plain JSONL, so **you can score any other verifier on identical inputs.** If yours beats these numbers, we'd like to see it.

**Next to trained detectors.** We took 827 real model answers that annotators had marked clean and added one known error to each. A tool scores only if it flags the changed sentence and not the original:

| Error added | Cases | **Citebound** (no model) | HHEM 2.1 | LettuceDetect large (2025) | LettuceDetect v2 (Jun 2026) | LettuceDetect UltraBERT (Oct 2026) |
|---|---:|---:|---:|---:|---:|---:|
| **Figure the source never mentions** | 200 | **96%** | 44% | 25% | 82% | 88% |
| **Unit swapped** | 68 | **90%** | 44% | 21% | 34% | 82% |
| Figure from elsewhere in the source | 159 | 8% | 6% | 29% | 65% | **77%** |
| Negation flipped | 200 | 2% | 48% | 11% | 16% | **56%** |
| Name from elsewhere in the source | 200 | 0% | 3% | 11% | 20% | **51%** |

On figures and units Citebound matches or beats every detector here without a model (its lead over UltraBERT on units is within chance). It misses flipped negations and misplaced names, which a good detector catches, so run both: [`pip install "citebound[detector]"`](packages/citebound#add-a-trained-detector) adds one. We chose the kinds of error, and on natural hallucinations as a whole LettuceDetect is the better detector. [All tools, intervals and limits →](packages/citebound/benchmark/edits/README.md)

[Benchmark method, limits and label disagreements →](packages/citebound/benchmark/README.md)

---

## Citebound vs LLM judges, classifiers and guardrail frameworks

Most hallucination tooling **measures**: it returns a score. Citebound **enforces**: it edits the answer and decides whether it ships. They complement each other, and the strongest setup uses both.

| | LLM-as-judge (Ragas, DeepEval) | Hallucination classifiers (HHEM, Lynx, LettuceDetect) | Guardrail frameworks (NeMo Guardrails, Guardrails AI) | **Citebound** |
|---|---|---|---|---|
| **Typical use** | Offline pipeline evaluation | Detection and monitoring | Policy rails around the model | **Last step before the user sees an answer** |
| **Needs a model** | Yes, one call per answer | Yes, local or hosted | Usually, for fact checks | **No** |
| **Output** | A score | A score or labelled spans | Pass, fail, or reask | **Per-sentence verdict + fixed answer** |
| **Changes the answer** | No | No | Sometimes, by reasking | **Yes: re-cites, strips, refuses** |
| **Same answer twice** | Not guaranteed | Yes | Depends | **Yes, always** |
| **Latency** | Hundreds of ms to seconds | Tens to hundreds of ms | Varies | **About a millisecond per sentence** |
| **Offline / air-gapped** | Rarely | With a local model | Varies | **Always** |
| **Catches paraphrase** | Yes | Yes | Varies | **No.** This is its real limit |
| **Catches an invented number** | Not measured | 25% to 88% [in our test](packages/citebound/benchmark/edits/README.md) | Not measured | **96%** in the same test |

A judge tells you how you did, after the fact, on a sample. Citebound decides **what the user is allowed to see, on every answer**, and tells you exactly why.

---

## API reference

```python
verify(answer, passages, question="", *, citation_style="tag",
       max_stripped_ratio=0.5, min_lexical_overlap=0.25, checks=()) -> Verdict
```

| `Verdict` field | Meaning |
|---|---|
| `ok` | `True` if the answer may be shown |
| `answer` | Verified text: supported sentences, re-cited. Empty if refused |
| `claims` | Each with `text`, `status`, `cited`, `supported_by`, `unsupported_numbers` |
| `passed` | `True` when there is a verified answer to show; `False` for any refusal |
| `stripped` | The claims that were removed |
| `repaired_citations` | Number of citations re-pointed |
| `stripped_ratio` | Fraction of claims removed |
| `refusal`, `is_refusal` | Reason code (`UNVERIFIABLE_ANSWER`, `INSUFFICIENT_EVIDENCE`) |
| `safe_text()` | The verified answer, or refusal prose that never leaks the draft |

**Citation styles:**

| `citation_style` | The model writes | Maps to |
|---|---|---|
| `"numeric"` | `[1]`, `[2, 3]`, `[1][2]` | 1-based position in `passages` |
| `"tag"` (default) | `[chunk:<id>]` | `Passage.id` |

**Other exports:** `VerifiedStream`, `quotes`, `names_in_evidence`, `unseen_names`, `Passage`, `passages_from_texts`, `from_langchain`, `from_llamaindex`, `provenance_hash`, `check_provenance`, `document_sha256`, `normalize_citations`, `strip_citations`, `RefusalReason`, `refusal_text`, `is_refusal`.

### Provenance a reader can verify

Give a passage its span and the source file's checksum, and it gets a hash anyone can recompute, in any language:

```python
p = Passage(text=quote, document_sha256=sha, char_start=120, char_end=410).with_provenance()
p.provenance_hash   # sha256(f"{sha}|120|410|{quote}")
```

Publish the hash with the citation. Anyone who holds the file can prove the quote is that exact span of that exact file, **without trusting your server**.

---

## FAQ

### How do I detect hallucinations in a RAG answer without an LLM judge?
Ask the model to cite passages as `[1]`, `[2]`, then pass the answer and the retrieved passages to `verify()`. Each sentence is checked against the passages it cites: its numbers must appear there, its content words must overlap, and its polarity must agree. The verdict marks every claim as supported, repaired, or stripped.

### How do I check that an LLM's citations are correct?
Use the same call. A citation is valid only if the passage it points at supports the sentence. If another retrieved passage supports it instead, the citation is rewritten (`v.repaired_citations` counts these). A citation to a passage that was never retrieved (`[9]` when there are three) is never trusted.

### How do I highlight the sentence in the source that supports an answer?
Call `quotes(claim, passages)` on each claim of the verdict. It returns the supporting sentence with its character offsets, a match score, and a link that opens the source web page at that sentence.

### How do I stop my LLM from making up numbers?
Prompts reduce invented numbers but don't prevent them. `verify()` removes any sentence containing a figure (`30 days`, `$1,200`, `4.5%`) that isn't in the retrieved text, and refuses the whole answer if too much has to go. Numbers the user typed in the question are allowed.

### Does it work with LangChain, LlamaIndex, LangGraph, or the OpenAI and Anthropic SDKs?
Yes. `from_langchain()` and `from_llamaindex()` convert retriever output without importing either library. With a raw SDK, pass the passage strings to `passages_from_texts()`. See [Integrations](#integrations).

### Does it need a GPU, an API key, or network access?
No. It's pure-Python string processing with zero dependencies. It runs on AWS Lambda, in air-gapped environments, and in the browser.

### Is it fast enough to run on every request?
Yes. It takes about a millisecond per sentence, with no model call, so you can run it on **every** answer rather than a sample.

### Does it replace Ragas, DeepEval, or an NLI model?
No. Those judge *meaning*. Citebound checks *evidence*. Run them for evaluation and for catching paraphrase, and run Citebound on every answer as the deterministic floor.

### What happens when an answer can't be verified?
`v.ok` is `False`, `v.answer` is empty, and `v.refusal` gives the reason (`UNVERIFIABLE_ANSWER` or `INSUFFICIENT_EVIDENCE`). `v.safe_text()` returns refusal prose that never leaks the unverified draft.

### My model doesn't cite. Will it work?
Not yet. With nothing cited there's nothing to check, and Citebound fails closed. Add [the prompt above](#the-prompt-make-answers-checkable), or the MCP server's `cite_for_verification` prompt.

### Does it work in languages other than English?
Yes, for the number, citation, unit and word-overlap checks. Words are matched in any script: accented Latin, Cyrillic, Greek, Arabic, Hebrew, Devanagari and other Indic scripts, and Chinese, Japanese and Thai (which have no spaces between words, so they are matched on character pairs). Function words ("the", "los", "und", "и") don't count as overlap in English, Spanish, Portuguese, French, German, Italian, Dutch, Russian, Hindi and Arabic. The polarity guard (negation, modality, comparison, time order) is still English-only. Contributions are welcome.

### Can I use it in a commercial product?
Yes. The `citebound` library and the `citebound-mcp` server are **Apache-2.0**. Only the optional reference platform is AGPL-3.0.

### Was this called `sentinel-proof`?
Yes. It was renamed in 0.2.0 because "Sentinel" collides with Microsoft Sentinel and HashiCorp Sentinel. The old packages have a final shim release, so pinned installs keep working. To migrate, change `from sentinel_proof import verify` to `from citebound import verify`. Nothing else changes.

---

## The reference platform

The gate didn't come from a whiteboard. It was extracted from a working **self-healing agentic RAG system**, which still lives in this repo. Every guard is exercised there against real documents before it ships.

```bash
git clone https://github.com/92kareeem/citebound.git
cd citebound
cp .env.example .env          # optional: a free Groq key from console.groq.com
docker compose up --build     # then open http://localhost:5173
```

- **Chaos demo:** run five attacks (prompt injection, PII leak, planted hallucination, out-of-scope question, budget exhaustion) and see which layer stops each one.
- **Self-healing:** ask something it can't answer and it refuses. Then open **Control plane → Corpus gaps**, upload the missing document, and the same question is re-asked and answered.
- **Verifiable citations:** click any citation and your browser recomputes its SHA-256 against the indexed file.

<details>
<summary><b>Platform details: layers, evals, load test, providers, access control</b></summary>

### What each layer guarantees

| Layer | Module | Guarantee |
|---|---|---|
| Ingress | `guardrails/` | Injection patterns blocked, PII scrubbed before logs or any provider, per-user quota, request budget allocated |
| Router | `agents/router.py` | Deterministic model choice; the trace records who decided |
| Retriever | `agents/retriever.py`, `rag/` | One immutable index snapshot per request; unauthorized rows never scored |
| Synthesizer | `agents/synthesizer.py` | Document text is fenced and labelled untrusted data, never instructions |
| Critic | `agents/critic.py` | Verdicts are schema-validated; a malformed verdict fails closed and its tokens still count |
| Grounding | `guardrails/grounding.py` | An adapter over the `citebound` package |
| Refusal | `agents/graph.py` | One funnel, three reason codes, prose generated from the code |
| Providers | `llm/` | One retry core for Groq, OpenAI, Azure, Anthropic and local models; the deadline bounds every attempt and backoff |
| Publication | `rag/index_store.py` | Immutable versioned index with an atomic pointer swap |
| Lifecycle | `documents/registry.py` | Explicit state machine with compare-and-set writes |

Retrieval is hybrid: **FAISS + BM25 with reciprocal rank fusion**. Only verified answers are cached, keyed by index version. A **casebook** turns refusals into a ranked work list for document owners, and a **regression ratchet** turns every fixed mistake into a test that CI enforces forever.

### Evals

There are two suites in [`evals/`](evals): a golden set judged on averages, and a regression suite where every enforced item must pass individually. The last full run used `openai/gpt-oss-20b` as the judge:

- mean faithfulness **1.000**
- retrieval hit-rate **100%**
- **3/3** unanswerable questions refused
- **0/17** false refusals
- 1,417 mean tokens per query

```bash
make eval            # golden set + ratchet, live model
make regressions     # just the ratchet, after a fix
```

### Load test

JMeter against one API process capped at 2 CPUs, with a stand-in model answering in 300 ms, so the numbers measure the system's own cost ([method](benchmarks/README.md)).

| Scenario | Sustained | p95 |
|---|---:|---:|
| Health check | 989/s | 114 ms |
| Prompt injection blocked before any model call | 989/s | 56 ms |
| Repeated question from the verified-answer cache | 248/s | 13 ms |
| New question, full verified answer | 49/s | 1.6 s |

The first run capped full answers at 10/s. Every model call was building a new HTTP client, and the embedding engine started eight threads in a two-CPU container. Fixing both cut CPU per answer from ~140 ms to ~23 ms.

### Providers

Set `LLM_PROVIDER` in `.env` to `groq` (the default, free tier), `openai`, `azure`, `anthropic`, or `local` (Ollama / vLLM). Every adapter shares one retry, deadline, and circuit-breaker core, so failure behaviour is the same across vendors. To run fully air-gapped, use `docker compose --profile ollama up` with `LLM_PROVIDER=local`.

### Access control

Every document has a tenant, the roles it's shared with, and a classification (`PUBLIC < INTERNAL < CONFIDENTIAL < RESTRICTED`). Access is enforced **before scoring**: FAISS receives an ID selector, so forbidden rows are never ranked. Anything a user can't see returns 404, never 403.

The API ships five demo identities with public keys. Before anyone else can reach the API, set `API_KEYS_FILE` to a file of hashed keys. You can create one with `python -m app.guardrails.auth new-key --user-id alice --tenant-id acme`. The demo keys then stop working.

Full documentation is in the [system guide](docs/CITEBOUND_SYSTEM_GUIDE.md). The [learning path](docs/LEARNING_PATH.md) walks through the codebase from scratch in ten checkpoints, each with an offline exercise.

</details>

---

## Architecture decisions

Every non-obvious choice is written down with the measurement behind it and the alternatives it rules out.

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-refusal-is-not-a-repairable-failure.md) | A refusal is an outcome, not a failure to repair |
| [0002](docs/adr/0002-router-uses-a-heuristic-not-an-llm.md) | The router uses a heuristic, not an LLM call |
| [0003](docs/adr/0003-grounding-is-deterministic-not-only-an-llm-judge.md) | Grounding is deterministic, and deliberately weak |
| [0004](docs/adr/0004-faithfulness-is-judged-against-context-not-the-reference.md) | Faithfulness is judged against retrieved context |
| [0005](docs/adr/0005-a-refusal-must-never-carry-the-draft-it-rejected.md) | A refusal never carries the draft it rejected |
| [0006](docs/adr/0006-the-search-query-is-not-the-users-question.md) | The search query is not the user's question |
| [0007](docs/adr/0007-failures-are-recorded-as-a-corpus-work-list.md) | Failures become a work list for the document owner |
| [0008](docs/adr/0008-a-fixed-mistake-becomes-a-permanent-test.md) | A fixed mistake becomes a permanent test |
| [0009](docs/adr/0009-access-is-enforced-before-scoring.md) | Access is enforced before scoring |
| [0010](docs/adr/0010-streaming-carries-stages-not-drafts.md) | Streaming carries stages, never drafts |
| [0011](docs/adr/0011-only-verified-answers-are-cached-keyed-by-index-version.md) | Only verified answers are cached |

---

## Known limitations

These are stated plainly, because a system whose guarantees are precisely scoped is more trustworthy than one whose guarantees are overstated.

- **The gate is lexical, not semantic.** It catches invented figures, fabricated citations, flipped operators, and claims unrelated to their evidence. It doesn't catch a faithful-looking paraphrase. The derived benchmark measures exactly what that costs.
- **The polarity guard is English-only.** The overlap, number, unit and citation checks work in any script, with function-word lists for ten languages; in other languages function words count as overlap.
- **One claim per sentence.** Claim decomposition isn't implemented, so a sentence that's only half supported is judged as a whole.
- **Supersession isn't modelled.** If two documents give different refund windows, both are treated as evidence.
- **Platform gaps:**
  - No OCR. Scanned PDFs are rejected rather than indexed empty.
  - Follow-up questions are searched literally, not resolved against the conversation history.
  - Whole-document questions use top-k, so "list every exception" gets the most similar passages rather than all of them.
  - Identity is an API key mapped to a user record. There's no SSO yet.

---

## Repository layout

```text
packages/citebound/            the verification library (Apache-2.0, pip install citebound)
packages/citebound/benchmark/  both benchmark sets, the scorer and the pinned baselines
packages/citebound-js/         the TypeScript port, verdict-for-verdict identical (Apache-2.0)
packages/citebound-mcp/        the same check as an MCP server (pip install citebound-mcp)
packages/deprecated/           final shims for the old sentinel-proof names
playground/                    browser playground (runs citebound-js, nothing uploaded)
backend/app/agents/            LangGraph nodes and routing (graph.py is the state machine)
backend/app/guardrails/        auth, access, injection, PII, quota, cost, grounding adapter
backend/app/rag/               chunking, PDF, embeddings, FAISS/BM25, snapshots, cache
backend/app/learning/          casebook (failures → work list) and ratchet (fixes → tests)
frontend/                      React + TypeScript UI and control plane
evals/                         golden set, regression suite, judge prompts, promotion CLI
docs/                          system guide, ADRs, learning path
```

---

## Contributing

**The most valuable contribution is a case the gate gets wrong.** Reduce it to a minimal pair: one claim that must be rejected, and one near-identical claim that must be kept. Then add it to `benchmark/cases.jsonl`. That's how every guard in this repo started.

Good places to help:
- 🌍 **Multilingual support**: polarity operators for languages other than English, and more stop-word lists
- ✂️ **Claim decomposition**: splitting compound sentences into separately checkable claims
- 🔌 **Adapters**: more retriever and framework integrations
- 📊 **Benchmarks**: more real-world minimal pairs from your own domain

[CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [Report a wrong verdict](https://github.com/92kareeem/citebound/issues/new?template=gate_wrong_verdict.yml) · [Discussions](https://github.com/92kareeem/citebound/discussions)

---

## Citing Citebound

If you use Citebound in research or a publication, use GitHub's **"Cite this repository"** button (from [`CITATION.cff`](CITATION.cff)) for APA or BibTeX.

---

## License

- The **[`citebound`](packages/citebound)** library and the **[`citebound-mcp`](packages/citebound-mcp)** server are **[Apache-2.0](packages/citebound/LICENSE)**. You can use them in any project, commercial or not.
- The **reference platform** is **[AGPL-3.0-only](LICENSE)**. You may use, modify, and self-host it, including commercially. If you run a modified version as a network service, you must offer its users the source of your changes under the same license. The platform uses AGPL because its PDF parser, PyMuPDF, is itself AGPL-3.0.

---

<div align="center">

### If Citebound stops you shipping a confident wrong answer, a ⭐ helps other developers find it.

[![Star History Chart](https://api.star-history.com/svg?repos=92kareeem/citebound&type=Date)](https://star-history.com/#92kareeem/citebound&Date)

Built by **[Syed Abdul Kareem Ahmed](https://linkedin.com/in/92kareem)** · [GitHub](https://github.com/92kareeem) · [PyPI](https://pypi.org/user/92kareeem/)

<sub>Keywords: RAG hallucination detection · LLM citation verification · grounding · faithfulness · fact-checking · LLM guardrails · AI safety · answer verification · MCP server · LangChain · LlamaIndex · LangGraph · OpenAI · Anthropic Claude · Cursor · retrieval-augmented generation</sub>

</div>
