/** What a reader sees while an answer arrives. Agreement with `verify` is in parity.test.ts. */

import { describe, expect, it } from "vitest";

import {
  passagesFromTexts,
  VerifiedStream,
  VerifiedStreamAsync,
  verify,
  verifyAsync,
  type VerifyOptions,
} from "../src/index.js";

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

describe("VerifiedStreamAsync", () => {
  const numeric = { citationStyle: "numeric" } as const;
  const DRAFT = "Refunds are open for 30 days [1]. Requests above 500 USD need approval [1]. Bye";

  it("asks an async judge once per claim and agrees with verifyAsync", async () => {
    const asked: string[] = [];
    const judge = async (claim: string) => {
      asked.push(claim);
      return !claim.includes("30");
    };
    const options = { ...numeric, checks: [judge] };
    const stream = new VerifiedStreamAsync(PASSAGES, "", options);
    let shown = "";
    for (const piece of DRAFT) shown += await stream.feed(piece);
    shown += await stream.finish();
    expect(shown).toBe("Requests above 500 USD need approval [2].");
    expect(asked).toHaveLength(2);
    expect(stream.verdict).toEqual(await verifyAsync(DRAFT, PASSAGES, "", options));
  });

  it("rejects a check that returns a score", async () => {
    const checks = [async () => 0.9 as unknown as boolean];
    const stream = new VerifiedStreamAsync(PASSAGES, "", { ...numeric, checks });
    await expect(stream.feed(DRAFT)).rejects.toThrow("true or false");
  });

  it("handles the model's own refusal and calls out of order", async () => {
    const stream = new VerifiedStreamAsync(PASSAGES);
    expect(await stream.feed("INSUFFICIENT_CONTEXT [1] ")).toBe("");
    expect(await stream.finish()).toBe(stream.verdict.safeText());
    expect(stream.verdict.isRefusal).toBe(true);
    await expect(stream.feed("x")).rejects.toThrow("after finish");
    await expect(stream.finish()).rejects.toThrow("twice");
  });
});

it("agrees with verify on any text, however it is cut", () => {
  // Fragments picked to break a parser that forgets what it has already read.
  const parts = [
    "[1]", "[2]", "[1, 3]", "[9]", "【2】", "［3］", "[", "]", "[1", "2]", "[sic]", "[[1]]", "(", ")",
    "[chunk:", "[chunk:c2]", "【chunk: c1】", " ", " ", " ", ". ", ".", ", ", "; ", ": ", "\n", "1. ", "- ",
    "INSUFFICIENT_CONTEXT", "INSUFF", "ICIENT_CONTEXT", "Yes", "(Passage 1)", "See passages 1, 2",
    "Refunds are open for 30 days", "The refund takes 90 days", "approval above 500 USD",
    "paid within 5 business days", "I cannot answer from the given passages", "Sure, I can help with that!",
  ];
  let seed = 7;
  const random = (n: number) => (seed = (seed * 16807) % 2147483647) % n;
  const styles = ["numeric", "tag"] as const;
  for (let n = 0; n < 20_000; n++) {
    const draft = Array.from({ length: 1 + random(14) }, () => parts[random(parts.length)]).join("");
    const options = { citationStyle: styles[n % 2]! };
    const whole = verify(draft, PASSAGES, "", options);
    const stream = new VerifiedStream(PASSAGES, "", options);
    let shown = "";
    for (let at = 0; at < draft.length; ) {
      const end = at + 1 + random(9);
      shown += stream.feed(draft.slice(at, end));
      at = end;
    }
    const all = shown + stream.finish();
    const expected = whole.passed ? whole.answer : shown + (shown && "\n\n") + whole.safeText();
    if (all !== expected) expect({ draft, all }).toEqual({ draft, all: expected });
    if (JSON.stringify(stream.verdict) !== JSON.stringify(whole)) {
      expect({ draft, verdict: stream.verdict }).toEqual({ draft, verdict: whole });
    }
  }
});
