# Changelog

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
