/** Every claim the README makes about its examples, checked. */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { passagesFromTexts, verify } from "../src/index.js";

const readme = readFileSync(fileURLToPath(new URL("../README.md", import.meta.url)), "utf8");

describe("README", () => {
  it("quickstart does what the comments say", () => {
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
    expect(v.ok).toBe(true);
    expect(v.claims.map((c) => c.status)).toEqual(["stripped", "repaired"]);
    expect(v.claims[0]!.unsupportedNumbers).toEqual(["60"]);
    expect(v.repairedCitations).toBe(1);
    expect(v.safeText()).toBe("The money arrives within 5 business days [2].");
    // The README must still be showing this exact example.
    expect(readme).toContain(
      "You can ask for a refund within 60 days [1]. The money arrives within 5 business days [1].",
    );
    expect(readme).toContain('"The money arrives within 5 business days [2]."');
  });

  it("states the benchmark numbers the Python README publishes", () => {
    const python = readFileSync(
      fileURLToPath(new URL("../../citebound/README.md", import.meta.url)),
      "utf8",
    );
    for (const row of ["| Pair accuracy |", "| Wrong claims caught |", "| Right claims dropped |"]) {
      // \r?\n: a Windows checkout gives either file CRLF line endings.
      const line = (text: string) => text.split(/\r?\n/).find((l) => l.startsWith(row));
      expect(line(readme)).toBe(line(python));
    }
  });
});
