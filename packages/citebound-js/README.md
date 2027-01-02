# citebound (JavaScript / TypeScript)

**Verify every citation and every number in an LLM answer before your users see it.**

citebound checks each sentence of a RAG or agent answer against the passage that
sentence cites. Claims the evidence supports are kept, citations that point at the
wrong passage are **re-pointed**, unsupported sentences are **stripped**, and an
answer that is mostly unsupported is **refused** with a reason code. No model call,
no API key, no network, zero dependencies, and the same verdict on every run.

This is the TypeScript port of the [Python library](https://github.com/92kareeem/citebound/tree/main/packages/citebound).
**Its verdicts are identical**: CI replays more than 5,500 recorded Python verdicts
(every benchmark case, every input from the Python test suite, and generated
cases aimed at Unicode digits, whitespace and case) and fails on any difference.

```bash
npm install citebound
```

Node 18+, browsers and edge runtimes (Vercel, Cloudflare Workers, Deno, Bun). ESM
and CommonJS, with types.

## Quickstart

```ts
import { verify, passagesFromTexts } from "citebound";

const passages = passagesFromTexts([
  "Customers may request a refund within 30 days of purchase.",
  "Refunds are paid to the original payment method within 5 business days.",
]);

const v = verify(
  "You can ask for a refund within 60 days [1]. The money arrives within 5 business days [1].",
  passages,
  "",
  { citationStyle: "numeric" },
);

v.ok;                 // true: half the claims survived, within the default limit
v.claims;             // "60 days": stripped, the figure is in no passage
                      // "5 business days": repaired, it cited [1] but only [2] says it
v.repairedCitations;  // 1
v.safeText();         // "The money arrives within 5 business days [2]."
```

The invented refund window never reaches the user, and the surviving sentence
now cites the passage that actually supports it. `safeText()` is the one string
to show a user: the verified answer when it passed, otherwise a refusal
generated from the reason code. A draft the gate rejected is never returned.

## With the Vercel AI SDK

As middleware, for AI SDK 5, 6 and 7 (citebound 0.2.0 and later):

```ts
import { generateText, wrapLanguageModel } from "ai";
import { REFUSAL_SENTINEL } from "citebound";
import { verified } from "citebound/ai-sdk";

const passages = chunks.map((c) => c.text);

const { text, providerMetadata } = await generateText({
  model: wrapLanguageModel({ model, middleware: verified(passages, { question }) }),
  system:
    "Answer only from the numbered passages. Cite each sentence as [1], [2]. " +
    `If they do not answer the question, reply exactly ${REFUSAL_SENTINEL}.`,
  prompt: `${passages.map((p, i) => `[${i + 1}] ${p}`).join("\n")}\n\nQuestion: ${question}`,
});

text;                        // the checked answer, or a refusal
providerMetadata?.citebound; // what was kept, repaired or removed
```

With `streamText`, the answer arrives in one piece, after the check. To show each
sentence as soon as it has passed, use `verified(passages, { question, bySentence: true })`
(citebound 0.3.0 and later). If most of the answer turns out to be unsupported, a
refusal then follows the sentences already shown: see [Streaming](#streaming).

Text the model writes alongside a call to one of your tools is dropped, and
structured output is rejected, since neither can be checked as an answer.
Reasoning passes through unchecked, so do not show it as verified.

Or check the text yourself:

```ts
import { generateText } from "ai";
import { verify, passagesFromTexts, REFUSAL_SENTINEL } from "citebound";

const passages = passagesFromTexts(chunks.map((c) => c.text));
const context = passages.map((p, i) => `[${i + 1}] ${p.text}`).join("\n");

const { text } = await generateText({
  model, // any AI SDK model
  system:
    "Answer only from the numbered passages. Cite each sentence as [1], [2]. " +
    `If they do not answer the question, reply exactly ${REFUSAL_SENTINEL}.`,
  prompt: `${context}\n\nQuestion: ${question}`,
});

const verdict = verify(text, passages, question, { citationStyle: "numeric" });
return verdict.safeText(); // the verified answer, or a safe refusal
```

Pass the `question`: a number the user asked about ("is 20 days within the
window?") may be echoed in the answer without being in the evidence.

## With LangChain.js or LlamaIndex.TS

```ts
import { fromLangchain, fromLlamaindex, verify } from "citebound";

const docs = await retriever.invoke(question);   // LangChain.js Document[]
const passages = fromLangchain(docs);            // ids, source, page, offsets from metadata

const nodes = await llamaRetriever.retrieve(question); // NodeWithScore[]
const fromNodes = fromLlamaindex(nodes);

const verdict = verify(answer, passages, question, { citationStyle: "numeric" });
```

The adapters are duck-typed, so citebound depends on neither framework.

## What it checks

| The sentence... | Outcome |
|---|---|
| is supported by the passages it cites | **supported**: kept as written |
| fails its cited passages, but another retrieved passage supports it | **repaired**: kept, citation re-pointed |
| is supported by nothing retrieved | **stripped**: removed |

Support means: enough of the sentence's content words appear in the cited
evidence, **every figure** in the sentence appears there ("thirty" matches 30 and
"5:00 pm" matches 17:00; a bare "two" or "three" in words is let through), the
evidence does not state the opposite polarity ("not permitted" vs "permitted", "must" vs "may",
"before" vs "after"), and it does not quote the same figure with a different
unit ("3 days" vs "3 months"). If more than `maxStrippedRatio` (default 0.5) of
the sentences are stripped, the verdict is `ok: false`.

Citations may be numeric (`[1]`, `[2, 3]`, `【1】`) with
`citationStyle: "numeric"`, or tags (`[chunk:<id>]`, the default).

## How accurate is it

Because the verdicts are identical, the Python library's published
[benchmarks](https://github.com/92kareeem/citebound/tree/main/packages/citebound/benchmark)
apply unchanged, and every benchmark case is part of this package's parity suite.

| Metric | Hand-written, 52 pairs | **Derived from RAGTruth, 134 pairs** |
|---|---|---|
| Pair accuracy | 63% (33 of 52) | **24% (32 of 134)** |
| Wrong claims caught | 34 of 51 | 38 of 134 |
| Right claims dropped | 3 of 53 | 16 of 134 |

**Read 24% as the share of real, human-labelled hallucinations a deterministic
layer catches on its own, never as a detection rate.** It checks evidence, not
meaning: strong on fabricated figures, swapped units and wrong citations;
weak on negation, names and paraphrase. Use it as a floor under an LLM judge or an NLI model,
not as a replacement for one.

It suits prose sources. On raw JSON records it strips far too many correct
sentences, so compare the fields directly there:
[measured by source](../citebound/README.md#how-accurate-is-it).

## Streaming

Check an answer while the model is still writing it (citebound 0.2.0 and later):

```ts
import { VerifiedStream } from "citebound";

const stream = new VerifiedStream(passages, question, { citationStyle: "numeric" });
for await (const token of llmTokens) show(stream.feed(token)); // "" until a sentence has passed
show(stream.finish());

stream.verdict; // the same verdict verify() gives
```

A sentence is held back until its citation arrives, checked, and only then
released, so a sentence that fails is never shown. It takes the same options as
`verify`. For a check that is asynchronous, such as an LLM judge, use
`VerifiedStreamAsync` and await each call (citebound 0.3.0 and later).

Whether most of an answer is unsupported is known only at its end. If it is
then refused, the sentences already shown did each pass, and `finish()` returns
the refusal to show after them. If a partial answer must never be seen,
use `verify` on the whole answer, or replace the shown text with
`stream.verdict.safeText()`.

## Show the source sentence

`quotes` finds the sentence behind each claim, with its offsets, so you can
highlight it (citebound 0.3.0 and later):

```ts
import { quotes } from "citebound";

for (const claim of verdict.claims) {
  for (const quote of quotes(claim, passages)) {
    quote.text;             // exactly passage.text.slice(quote.start, quote.end)
    quote.match;            // 0 to 1: share of the claim's words found in it
    quote.url;              // opens the source page at this sentence, highlighted
  }
}
```

`url` is set when the passage's `source` is a web address. How often it is the
sentence an expert would pick is [measured here](../citebound/README.md#show-the-source-sentence).

## Add your own judge

The built-in checks compare words and figures, not meaning. To cover meaning
too, pass any function that takes a claim and its evidence and returns a
boolean. `verify` takes synchronous checks; `verifyAsync` also takes
asynchronous ones and asks about all claims at once:

```ts
import { namesInEvidence, verifyAsync } from "citebound";

const v = await verifyAsync(answer, passages, question, {
  citationStyle: "numeric",
  checks: [namesInEvidence, async (claim, evidence) => (await judge(claim, evidence)) > 0.5],
});
```

A check runs only on claims that already passed the built-in ones, so a lenient
judge can never approve an invented figure. `namesInEvidence` is included and
strict: see [how precise it is](../citebound/README.md#add-your-own-judge)
before turning it on.

## API

- `verify(answer, passages, question?, { citationStyle?, maxStrippedRatio?, minLexicalOverlap?, checks? })` returns a `Verdict`;
  `verifyAsync` takes the same arguments with checks that may be asynchronous
- `new VerifiedStream(passages, question?, options?)`: `feed(text)`, `finish()`, `verdict`;
  `VerifiedStreamAsync` is the same with checks that may be asynchronous
- `quotes(claim, passages)`: the source sentences behind a claim
- `namesInEvidence`, `unseenNames`: the included opt-in check
- `Verdict`: `ok`, `passed`, `answer`, `claims`, `stripped`, `strippedRatio`, `citedIds`,
  `repairedCitations`, `refusal`, `isRefusal`, `safeText()`, `toDict()`
  (`JSON.stringify(verdict)` gives the same JSON as the Python library's `to_dict()`)
- `Passage`, `passagesFromTexts`, `fromLangchain`, `fromLlamaindex`
- `isRefusal`, `REFUSAL_SENTINEL`, `RefusalReason`, `refusalText`
- `normalizeCitations`, `stripCitations`, `numericToTags`, `tagsToNumeric`
- `provenanceHash`, `documentSha256`, `checkProvenance`, `HASH_RECIPE`: a
  citation hash anyone can recompute, the same in both languages

A CLI with the same flags as the Python one:

```bash
echo "Refunds take 30 days [1]." | npx citebound check --passages passages.json --numeric --json
```

## Parity with Python

`parity/generate.py` runs the Python library over every benchmark case, every
`verify()` call its test suite makes, and seeded generated cases, writing the
outputs to `parity/golden.jsonl`. The test suite replays each record and
requires byte-identical JSON. CI regenerates the file and fails if it changed,
so the two implementations cannot drift apart.

Python and JavaScript regexes disagree on `\w`, `\d`, `\s`, `\b`, `$` and
case-insensitive `i`; `src/py.ts` spells out Python's meaning for each, and the
suite fails if any of them is replaced by the JavaScript default.

## License

Apache-2.0.
