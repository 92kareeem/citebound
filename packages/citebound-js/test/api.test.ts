/**
 * The public API around the gate: passages, adapters, provenance, the
 * Verdict object and the CLI. The gate's verdicts themselves are covered
 * record by record in parity.test.ts.
 */

import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { main } from "../src/cli.js";
import {
  checkProvenance,
  ClaimStatus,
  documentSha256,
  fromLangchain,
  fromLlamaindex,
  HASH_RECIPE,
  isRefusal,
  MAX_STRIPPED_RATIO,
  MIN_LEXICAL_OVERLAP,
  Passage,
  passagesFromTexts,
  provenanceHash,
  REFUSAL_SENTINEL,
  RefusalReason,
  refusalText,
  VERSION,
  verify,
} from "../src/index.js";
import { sha256Text } from "../src/sha256.js";

describe("sha256", () => {
  it.each([
    ["", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"],
    ["abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"],
    [
      "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
      "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1",
    ],
    ["a".repeat(1000), "41edece42d63e8d9bf515a9ba6932e1c20cbc9f5a5d134645adb5db1b9737ea3"],
  ])("matches the FIPS 180-4 vector for %j", (input, digest) => {
    expect(sha256Text(input)).toBe(digest);
  });

  it("hashes every block-boundary length correctly", () => {
    // 55, 56 and 64 bytes are where SHA-256 padding changes shape.
    expect(sha256Text("a".repeat(55))).toBe(
      "9f4390f8d30c2dd92ec9f095b65e2b9ae9b0a925a5258e241c9f1e910f734318",
    );
    expect(sha256Text("a".repeat(56))).toBe(
      "b35439a4ac6f0948b6d6f9e3c6af0f5f590ce20f1bde7090ef7970686ec6738a",
    );
    expect(sha256Text("a".repeat(64))).toBe(
      "ffe054fe7ae0cb6dc65c3af9b61d5209f439851db43d0ba5997337df154668eb",
    );
  });
});

describe("provenance", () => {
  it("matches hashes made by the Python library", () => {
    // Computed with citebound (Python) 0.2.1; a hash made by either verifies in the other.
    expect(documentSha256(new TextEncoder().encode("Refunds take 30 days.\n"))).toBe(
      "41dc11f4fcbab6c0b823505697a80d5d1ce71684ccdf02936aa1bfca05591f25",
    );
    expect(provenanceHash(documentSha256("abc"), 3, 25, "Ünïcødé 😀 text")).toBe(
      "aede82a456c110316edaabc1be72ed53efa6a4cef5a4a7eebcc7d617e44d6cdc",
    );
  });

  it("follows the published recipe", () => {
    expect(provenanceHash("abc", 120, 410, "the quoted text")).toBe(
      sha256Text("abc|120|410|the quoted text"),
    );
    expect(HASH_RECIPE).toContain("sha256");
    expect(HASH_RECIPE).toContain("'|'");
  });

  it("changes when any input changes", () => {
    const base = provenanceHash("abc", 1, 2, "t");
    expect(provenanceHash("abd", 1, 2, "t")).not.toBe(base);
    expect(provenanceHash("abc", 1, 3, "t")).not.toBe(base);
    expect(provenanceHash("abc", 1, 2, "u")).not.toBe(base);
  });

  it("fills the hash only when the span is known, and checks it", () => {
    const data = "# Policy\nRefunds take 30 days.";
    const text = "Refunds take 30 days.";
    const start = data.indexOf(text);
    const p = new Passage({
      text,
      documentSha256: documentSha256(data),
      charStart: start,
      charEnd: start + text.length,
    }).withProvenance();
    expect(p.provenanceHash).toHaveLength(64);
    const args = { documentSha256: p.documentSha256, charStart: start, charEnd: start + text.length, text };
    expect(checkProvenance({ ...args, expected: p.provenanceHash })).toBe(true);
    expect(checkProvenance({ ...args, expected: "0".repeat(64) })).toBe(false);
    expect(new Passage({ text: "no span" }).withProvenance().provenanceHash).toBe("");
  });
});

describe("passages", () => {
  it("numbers passages without ids and rejects duplicates", () => {
    expect(passagesFromTexts(["a", "b"]).map((p) => p.id)).toEqual(["p1", "p2"]);
    expect(() => passagesFromTexts(["a", "b"], ["x", "x"])).toThrow(/duplicate/);
    expect(() => passagesFromTexts(["a"], ["x", "y"])).toThrow(/same length/);
  });

  it("are immutable, and evidence includes the section", () => {
    const p = new Passage({ text: "Refunds take 3 days.", section: "Item 7.2 > Refunds" });
    expect(p.evidence).toBe("Item 7.2 > Refunds\nRefunds take 3 days.");
    expect(Object.isFrozen(p)).toBe(true);
    expect(p.with({ id: "x" }).id).toBe("x");
    expect(p.id).toBe("");
  });

  it("accepts plain objects wherever a Passage is expected", () => {
    const v = verify("Refunds take 3 days [1].", [{ text: "Refunds take 3 days." }], "", {
      citationStyle: "numeric",
    });
    expect(v.passed).toBe(true);
  });

  it("builds from LangChain.js documents", () => {
    const docs = [
      {
        pageContent: "Customers may request a refund within 30 days.",
        metadata: { source: "policy.md", start_index: 120, chunk_id: "pol-1" },
      },
      { pageContent: "Unrelated text about parking.", metadata: { source: "facilities.md", loc: { pageNumber: 4 } } },
    ];
    const passages = fromLangchain(docs);
    expect(passages.map((p) => p.id)).toEqual(["pol-1", "p2"]);
    expect(passages[0]!.source).toBe("policy.md");
    expect([passages[0]!.charStart, passages[0]!.charEnd]).toEqual([120, 120 + docs[0]!.pageContent.length]);
    expect(passages[1]!.page).toBe(4);
    expect(verify("Refunds can be requested within 30 days [1].", passages, "", { citationStyle: "numeric" }).ok).toBe(true);
  });

  it("builds from LlamaIndex nodes and NodeWithScore wrappers", () => {
    const node = {
      id_: "n-7",
      metadata: { file_name: "approvals.pdf", page_label: "3" },
      startCharIdx: 10,
      endCharIdx: 65,
      getContent() {
        return "Refund requests above 500 USD require manager approval.";
      },
    };
    const passages = fromLlamaindex([{ node, score: 0.5 }, { id_: "n-8", text: "Other." }]);
    expect(passages[0]!.id).toBe("n-7");
    expect(passages[0]!.source).toBe("approvals.pdf");
    expect(passages[0]!.page).toBe(3);
    expect([passages[0]!.charStart, passages[0]!.charEnd]).toEqual([10, 65]);
    expect(passages[1]!.id).toBe("n-8");
  });

  it("fails loudly on the wrong types", () => {
    expect(() => fromLangchain(["a plain string"])).toThrow(TypeError);
    expect(() => fromLlamaindex([{}])).toThrow(TypeError);
    expect(() => new Passage({} as never)).toThrow(TypeError);
  });
});

describe("Verdict", () => {
  const passages = passagesFromTexts(["Customers may request a refund within 30 days."]);

  it("never hands back a rejected draft", () => {
    const v = verify("Refunds are available for 60 days [1].", passages, "", { citationStyle: "numeric" });
    expect(v.ok).toBe(false);
    expect(v.passed).toBe(false);
    expect(v.answer).toBe("");
    expect(v.refusal).toBe(RefusalReason.UNVERIFIABLE_ANSWER);
    expect(v.safeText()).toBe(refusalText("UNVERIFIABLE_ANSWER"));
    expect(v.safeText()).not.toContain("60");
    expect(v.stripped.map((c) => c.status)).toEqual([ClaimStatus.STRIPPED]);
    expect(v.claims[0]!.unsupportedNumbers).toEqual(["60"]);
  });

  it("treats the model's refusal as an outcome, not an answer", () => {
    const v = verify(`"${REFUSAL_SENTINEL}."`, passages);
    expect(isRefusal(`"${REFUSAL_SENTINEL}."`)).toBe(true);
    expect([v.ok, v.isRefusal, v.passed]).toEqual([true, true, false]);
    expect(v.refusal).toBe(RefusalReason.INSUFFICIENT_EVIDENCE);
  });

  it("serialises to the Python shape through JSON.stringify", () => {
    const v = verify("Customers may request a refund within 30 days [1].", passages, "", {
      citationStyle: "numeric",
    });
    const json = JSON.parse(JSON.stringify(v));
    expect(Object.keys(json)).toEqual([
      "ok", "answer", "claims", "stripped_ratio", "cited_ids", "repaired_citations",
      "refusal", "is_refusal", "passed", "safe_text",
    ]);
    expect(json.answer).toBe("Customers may request a refund within 30 days [1].");
    expect(Object.isFrozen(v)).toBe(true);
    expect(Object.isFrozen(v.claims[0])).toBe(true);
  });

  it("validates options before doing any work", () => {
    expect(() => verify("x [1].", passages, "", { citationStyle: "numbers" as never })).toThrow(RangeError);
    expect(() => verify("x [1].", passages, "", { maxStrippedRatio: Number.NaN })).toThrow(RangeError);
    expect(() => verify("x [1].", passages, "", { minLexicalOverlap: 2 })).toThrow(RangeError);
    expect(MAX_STRIPPED_RATIO).toBe(0.5);
    expect(MIN_LEXICAL_OVERLAP).toBe(0.25);
  });
});

describe("cli", () => {
  const out: string[] = [];
  const err: string[] = [];
  afterEach(() => {
    vi.restoreAllMocks();
    out.length = 0;
    err.length = 0;
  });
  function run(args: string[]): number {
    vi.spyOn(console, "log").mockImplementation((s: string) => void out.push(s));
    vi.spyOn(console, "error").mockImplementation((s: string) => void err.push(s));
    return main(args);
  }
  function files(answer: string, passages: unknown): string[] {
    const dir = mkdtempSync(join(tmpdir(), "citebound-"));
    writeFileSync(join(dir, "answer.txt"), answer);
    writeFileSync(join(dir, "passages.json"), JSON.stringify(passages));
    return ["--answer", join(dir, "answer.txt"), "--passages", join(dir, "passages.json")];
  }

  it("exits 0 on a verified answer and prints the Python JSON shape", () => {
    const code = run(["check", ...files("Refunds take 30 days [1].", ["Refunds take 30 days."]), "--numeric", "--json"]);
    expect(code).toBe(0);
    expect(JSON.parse(out.join("\n")).passed).toBe(true);
  });

  it("exits 1 on an unverified answer and explains why", () => {
    const code = run(["check", ...files("Refunds take 60 days [1].", [{ text: "Refunds take 30 days.", source: "policy.md" }]), "--numeric"]);
    expect(code).toBe(1);
    expect(out[0]).toMatch(/^NOT VERIFIED: 0\/1 claims supported, 0 citation\(s\) repaired, 100% stripped \(limit 50%\)$/);
    expect(out.join("\n")).toContain("figures not in cited evidence: 60");
  });

  it("exits 2 on a usage error", () => {
    expect(run(["check"])).toBe(2);
    expect(err.join("\n")).toContain("--passages is required");
    expect(run(["check", ...files("x", []), "--numeric"])).toBe(2);
  });

  it("prints its version", () => {
    expect(run(["--version"])).toBe(0);
    expect(out).toEqual([VERSION]);
  });
});
