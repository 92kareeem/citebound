// The verification runs in a module Web Worker so the page stays responsive
// while a verdict is computed on a long paste. It imports the citebound
// TypeScript build that build.py placed in lib/ next to this file: built from
// this checkout, with verdicts identical to the Python package's (CI replays
// the Python verdicts against it, and test_playground.py compares the two in
// a real browser).

import { passagesFromTexts, quotes, verify, VERSION } from "./lib/index.js";

const CONTEXT = 70; // characters of the passage shown on each side of a quote

function run(p) {
  const passages = passagesFromTexts(p.passages);
  const verdict = verify(p.answer, passages, p.question || "", {
    citationStyle: p.style || "numeric",
    maxStrippedRatio: Number(p.max_stripped ?? 0.5),
  });
  const textOf = new Map(passages.map((passage) => [passage.id, passage.text]));
  const shown = verdict.claims.map((claim) =>
    quotes(claim, passages).map((quote) => ({
      passageId: quote.passageId,
      text: quote.text,
      match: quote.match,
      ...around(textOf.get(quote.passageId), quote),
    })),
  );
  return { verdict: verdict.toDict(), quotes: shown };
}

/** The passage on each side of a quote, cut at a space. */
function around(text, { start, end }) {
  const from = start > CONTEXT ? text.indexOf(" ", start - CONTEXT) : 0;
  const to = end + CONTEXT < text.length ? text.lastIndexOf(" ", end + CONTEXT) : text.length;
  return {
    before: from < 0 || from >= start ? "" : (from ? "…" : "") + text.slice(from, start),
    after: to <= end ? "" : text.slice(end, to) + (to < text.length ? " …" : ""),
  };
}

self.onmessage = (event) => {
  const msg = event.data || {};
  try {
    if (msg.type === "init") {
      self.postMessage({ type: "ready", packageVersion: VERSION });
    } else if (msg.type === "verify") {
      self.postMessage({ type: "result", id: msg.id, ...run(msg.payload) });
    }
  } catch (err) {
    const message = err && err.message ? err.message : String(err);
    self.postMessage({ type: "error", id: msg.id, phase: msg.type, message });
  }
};
