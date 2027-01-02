/** What a reader sees while an answer arrives. Agreement with `verify` is in parity.test.ts. */

import { describe, expect, it } from "vitest";

import { passagesFromTexts, VerifiedStream, type VerifyOptions } from "../src/index.js";

const PASSAGES = passagesFromTexts([
  "Customers may request a refund within 30 days of purchase.",
  "Refund requests above 500 USD require manager approval.",
  "Refunds are paid to the original payment method within 5 business days.",
]);

function run(pieces: Iterable<string>, question = "", options: VerifyOptions = {}) {
  const stream = new VerifiedStream(PASSAGES, question, { citationStyle: "numeric", ...options });
  const shown = [...pieces].map((piece) => stream.feed(piece));
  return { shown: [...shown, stream.finish()], verdict: stream.verdict };
}

describe("VerifiedStream", () => {
  it("shows each sentence as soon as it passed", () => {
    const { shown, verdict } = run([
      "Refunds are open for 30 days", " [1", "].", " Requests", " take 90 days [2]. ", "They ",
    ]);
    // The group could still go on after "]" and "]." ("[1]. [2]"), and no longer after "R".
    expect(shown).toEqual(["", "", "", "Refunds are open for 30 days [1].", "", "", ""]);
    expect(verdict.claims.map((c) => c.status)).toEqual(["supported", "stripped"]);
  });

  it("never shows an invented figure", () => {
    const { shown, verdict } = run(
      "Refunds are open for 30 days [1]. Payment takes 2 days [3]. Large ones need approval [2].",
    );
    expect(shown.join("")).toBe(
      "Refunds are open for 30 days [1]. Large ones need approval [2].",
    );
    expect(shown.join("")).toBe(verdict.answer);
  });

  it("reads a group of citations whole", () => {
    const { shown } = run([
      "Refund within 30 days, paid in 5 business days [1]", " [", "3", "] ok",
    ]);
    expect(shown.join("")).toBe("Refund within 30 days, paid in 5 business days [1][3].");
  });

  it("is not held back by a bracket that is no citation", () => {
    const { shown } = run(["Refunds are open for 30 days [1]", " [", "sic", "]", " and"]);
    expect(shown).toEqual(["", "", "", "Refunds are open for 30 days [1].", "", ""]);
  });

  it("says so after what was shown when the answer fails at the end", () => {
    const { shown, verdict } = run(
      "Refunds are open for 30 days [1]. They cost 9 EUR [1]. They need 4 forms [2]. Bye",
    );
    expect(verdict.ok).toBe(false);
    expect(shown.join("")).toBe(`Refunds are open for 30 days [1].\n\n${verdict.safeText()}`);
  });

  it.each(["Refunds take 90 days [1].", "No citation here.", "", "[1]", "INSUFFICIENT_CONTEXT [1]!"])(
    "refuses an answer with nothing to show: %j",
    (draft) => {
      const { shown, verdict } = run(draft);
      expect(verdict.passed).toBe(false);
      expect(shown.join("")).toBe(verdict.safeText());
    },
  );

  it("passes the question and the options on", () => {
    const draft = ["The 90 day request is outside the 30 days allowed for a refund [1]."];
    expect(run(draft).verdict.ok).toBe(false);
    expect(run(draft, "After 90 days?").verdict.ok).toBe(true);
    expect(run(["Refund within 30 days [1]."], "", { checks: [() => false] }).verdict.ok).toBe(false);
    expect(() => new VerifiedStream(PASSAGES, "", { maxStrippedRatio: 2 })).toThrow(RangeError);
  });

  it("rejects calls out of order", () => {
    const stream = new VerifiedStream(PASSAGES);
    expect(() => stream.verdict).toThrow("after finish");
    stream.finish();
    expect(() => stream.feed("x")).toThrow("after finish");
    expect(() => stream.finish()).toThrow("twice");
  });
});
