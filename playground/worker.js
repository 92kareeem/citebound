// The verification runs in a module Web Worker so the page stays responsive
// while a verdict is computed on a long paste. It imports the citebound
// TypeScript build that build.py placed in lib/ next to this file: built from
// this checkout, with verdicts identical to the Python package's (CI replays
// the Python verdicts against it, and test_playground.py compares the two in
// a real browser).

import { passagesFromTexts, verify, VERSION } from "./lib/index.js";

function run(p) {
  return verify(p.answer, passagesFromTexts(p.passages), p.question || "", {
    citationStyle: p.style || "numeric",
    maxStrippedRatio: Number(p.max_stripped ?? 0.5),
  }).toDict();
}

self.onmessage = (event) => {
  const msg = event.data || {};
  try {
    if (msg.type === "init") {
      self.postMessage({ type: "ready", packageVersion: VERSION });
    } else if (msg.type === "verify") {
      self.postMessage({ type: "result", id: msg.id, verdict: run(msg.payload) });
    }
  } catch (err) {
    const message = err && err.message ? err.message : String(err);
    self.postMessage({ type: "error", id: msg.id, phase: msg.type, message });
  }
};
