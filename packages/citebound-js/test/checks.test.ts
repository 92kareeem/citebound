/** The checks hook: what parity cannot replay, because a check is a function. */

import { describe, expect, it } from "vitest";

import { type AsyncCheck, namesInEvidence, passagesFromTexts, verify, verifyAsync } from "../src/index.js";

const PASSAGES = passagesFromTexts([
  "Dr Mehta signed off on the revised protocol.",
  "Dr Rao signed off on the revised budget and protocol.",
]);
const NUMERIC = { citationStyle: "numeric" } as const;
const statuses = (v: { claims: readonly { status: string }[] }) => v.claims.map((c) => c.status);

describe("checks", () => {
  it("rejects a claim the gate accepts, and never rescues one", () => {
    const answer = "Dr Mehta signed off on the revised protocol [1].";
    expect(statuses(verify(answer, PASSAGES, "", NUMERIC))).toEqual(["supported"]);
    expect(statuses(verify(answer, PASSAGES, "", { ...NUMERIC, checks: [() => false] }))).toEqual(["stripped"]);
    let asked = 0;
    const yes = () => (asked++, true);
    const wrong = verify("Mehta signed off within 9 days [1].", PASSAGES, "", { ...NUMERIC, checks: [yes] });
    expect([statuses(wrong), asked]).toEqual([["stripped"], 0]);
  });

  it("refuses a check that returns a score or a promise", () => {
    for (const result of [0.2, 1, null, Promise.resolve(false)]) {
      const check = (() => result) as unknown as () => boolean;
      expect(() =>
        verify("Dr Mehta signed off [1].", PASSAGES, "", { ...NUMERIC, checks: [check] }),
      ).toThrow(TypeError);
    }
  });

  it("gives the same verdict through verifyAsync", async () => {
    const answers = ["Dr Rao signed off [1].", "Dr Mehta signed off [1]. The protocol was revised by Okafor [2]."];
    for (const answer of answers) {
      const sync = verify(answer, PASSAGES, "", { ...NUMERIC, checks: [namesInEvidence] });
      const checks: AsyncCheck[] = [async (c, e) => namesInEvidence(c, e)];
      const viaPromise = await verifyAsync(answer, PASSAGES, "", { ...NUMERIC, checks });
      expect(viaPromise.toDict()).toEqual(sync.toDict());
      expect((await verifyAsync(answer, PASSAGES, "", NUMERIC)).toDict()).toEqual(
        verify(answer, PASSAGES, "", NUMERIC).toDict(),
      );
    }
  });

  it("asks about all claims at once and about each only once", async () => {
    let active = 0;
    let peak = 0;
    const asked: string[] = [];
    const slow: AsyncCheck = async (claim) => {
      asked.push(claim);
      peak = Math.max(peak, ++active);
      await new Promise((r) => setTimeout(r, 5));
      active--;
      return true;
    };
    await verifyAsync("Dr Mehta signed off [1]. Dr Rao signed off [2].", PASSAGES, "", { ...NUMERIC, checks: [slow] });
    expect([asked.length, peak]).toEqual([2, 2]);
  });

  it("rejects when an async check fails or returns a score", async () => {
    const run = (check: AsyncCheck) =>
      verifyAsync("Dr Mehta signed off [1].", PASSAGES, "", { ...NUMERIC, checks: [check] });
    await expect(run(async () => Promise.reject(new Error("judge down")))).rejects.toThrow("judge down");
    await expect(run((async () => 0.2) as unknown as AsyncCheck)).rejects.toThrow(TypeError);
  });
});
