# Changelog

## 0.3.0

Verdicts match the Python library `citebound` 0.6.0.

- `quotes(claim, passages)`: the sentence of the source behind a claim, with its
  offsets, a match score, and a link that opens a web source at that sentence.
- `bySentence: true` in the AI SDK middleware: `streamText` then delivers each
  sentence as soon as it has passed. Without it, the answer still arrives in
  one piece.
- `VerifiedStreamAsync`: `VerifiedStream` with checks that may be asynchronous,
  such as an LLM judge.
- `VerifiedStream` no longer rereads what it has already checked, so its cost
  grows in step with the answer's length.

## 0.2.0

Verdicts match the Python library `citebound` 0.5.0.

- `citebound/ai-sdk`: `verified(passages)`, middleware for the Vercel AI SDK 5,
  6 and 7. `generateText` and `streamText` then return the checked answer.
- `VerifiedStream`: check an answer while the model is still writing it. Each
  sentence is released once its citation has arrived and it passed, and the
  verdict is the one `verify` gives for the whole answer.

## 0.1.1

Verdicts match the Python library `citebound` 0.4.0.

- The 19 in "COVID-19" is no longer read as a figure. A source that says only
  "COVID" now supports a sentence that says "COVID-19", and a source that
  mentions COVID-19 no longer supports "19 cases".

## 0.1.0

First release: a TypeScript port of the Python library `citebound` 0.3.0.

- `verify()` with tag and numeric citation styles, words matched in any script, function-word lists for ten languages, citation repair, number,
  polarity and unit checks, and refusal handling. Verdicts are identical to
  the Python library's; `toDict()` and `JSON.stringify(verdict)` produce the
  same JSON as its `to_dict()`.
- `Passage`, `passagesFromTexts`, and adapters for LangChain.js documents and
  LlamaIndex.TS nodes.
- `checks`: your own tests of a claim, with `verifyAsync` for asynchronous ones
  such as an LLM judge, and `namesInEvidence`, an opt-in check for names.
- Citation helpers, refusal helpers and provenance hashes that verify across
  both languages.
- `citebound check`, a CLI with the same flags and exit codes as the Python one.
- Zero runtime dependencies; ESM and CommonJS builds with types; Node 18+,
  browsers and edge runtimes.
- A parity suite that replays the Python library's verdicts on every
  benchmark case, every input from its test suite and generated Unicode and
  formatting edge cases.
