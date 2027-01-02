/**
 * Replays every record in parity/golden.jsonl (the Python library's own
 * outputs) and requires the TypeScript port to produce exactly the same
 * thing: same JSON, same key order, same refusals, same errors.
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  isRefusal,
  namesInEvidence,
  normalizeCitations,
  numericToTags,
  Passage,
  quotes,
  stripCitations,
  tagsToNumeric,
  unseenNames,
  VerifiedStream,
  verify,
  type VerifyOptions,
} from "../src/index.js";
import { scan, stated } from "../src/numbers.js";
import { compareCodePoints, pyLen } from "../src/py.js";
import { ENGLISH, OTHER_LANGUAGES } from "../src/stopwords.js";

type Json = Record<string, unknown>;
interface GoldenRecord {
  kind: "verify" | "text" | "stopwords" | "names" | "figures";
  source: string;
  input: Json;
  output?: Json | string[];
  /** For each claim of the verdict. Offsets count code points, as Python does. */
  quotes?: Json[][];
  error?: string;
}

const records: GoldenRecord[] = readFileSync(
  fileURLToPath(new URL("../parity/golden.jsonl", import.meta.url)),
  "utf8",
)
  .split("\n")
  .filter(Boolean)
  .map((line) => JSON.parse(line) as GoldenRecord);

function value(v: unknown): unknown {
  if (v && typeof v === "object" && "float" in v) return Number((v as { float: string }).float);
  return v;
}

function options(o: Json): VerifyOptions {
  const out: Record<string, unknown> = {};
  if ("citation_style" in o) out.citationStyle = value(o.citation_style);
  if ("max_stripped_ratio" in o) out.maxStrippedRatio = value(o.max_stripped_ratio);
  if ("min_lexical_overlap" in o) out.minLexicalOverlap = value(o.min_lexical_overlap);
  if ("checks" in o) out.checks = [namesInEvidence]; // the only check both sides have
  return out as VerifyOptions;
}

function passage(p: Json): Passage {
  return new Passage({
    text: p.text as string,
    id: p.id as string,
    section: p.section as string,
    source: p.source as string,
    page: p.page as number | null,
    charStart: p.char_start as number | null,
    charEnd: p.char_end as number | null,
    documentSha256: p.document_sha256 as string,
    provenanceHash: p.provenance_hash as string,
  });
}

/** Byte-for-byte JSON, so key order and every value must match. */
const canonical = (x: unknown) => JSON.stringify(x);

describe("parity with the Python library", () => {
  it("has a golden file covering every source", () => {
    const sources = new Set(records.map((r) => r.source.split(":")[0]));
    expect([...sources].sort()).toEqual(["benchmark", "constants", "figures", "generated", "multilingual", "names", "pleasantry", "tests", "text", "units"]);
    expect(records.length).toBeGreaterThan(2000);
  });

  it.each(records.filter((r) => r.kind === "verify").map((r) => [r.source, r] as const))(
    "verify %s",
    (_source, record) => {
      const i = record.input;
      const run = () =>
        verify(
          i.answer as string,
          (i.passages as Json[]).map(passage),
          i.question as string,
          options(i.options as Json),
        ).toDict();
      if (record.error !== undefined) {
        expect(run).toThrow(RangeError);
        return;
      }
      const actual = run();
      expect(actual).toEqual(record.output); // readable diff on failure
      expect(canonical(actual)).toBe(canonical(record.output)); // and key order
    },
  );

  it("quotes the same sentences", () => {
    for (const record of records.filter((r) => r.quotes !== undefined)) {
      const i = record.input;
      const passages = (i.passages as Json[]).map(passage);
      const byId = new Map(passages.map((p, n) => [p.id || `p${n + 1}`, p.text]));
      const verdict = verify(i.answer as string, passages, i.question as string, options(i.options as Json));
      const shown = verdict.claims.map((claim) =>
        quotes(claim, passages).map((q) => {
          const text = byId.get(q.passageId)!;
          expect(text.slice(q.start, q.end)).toBe(q.text);
          const [start, end] = [q.start, q.end].map((at) => pyLen(text.slice(0, at)));
          return { passage_id: q.passageId, text: q.text, start, end, match: q.match, url: q.url };
        }),
      );
      expect(shown, record.source).toEqual(record.quotes);
    }
  });

  it("reaches every verdict when the answer arrives in pieces", () => {
    const sizes = [1, 2, 4, 7, 25, 90];
    records
      .filter((r) => r.kind === "verify" && r.error === undefined)
      .forEach((record, n) => {
        const i = record.input;
        const answer = i.answer as string;
        const passages = (i.passages as Json[]).map(passage);
        const stream = new VerifiedStream(passages, i.question as string, options(i.options as Json));
        const size = sizes[n % sizes.length]!;
        let shown = "";
        for (let at = 0; at < answer.length; at += size) {
          shown += stream.feed(answer.slice(at, at + size));
        }
        const last = stream.finish();
        const verdict = stream.verdict.toDict();
        expect(canonical(verdict), record.source).toBe(canonical(record.output));
        const expected = verdict.passed
          ? verdict.answer
          : shown + (shown && "\n\n") + verdict.safe_text;
        expect(shown + last, record.source).toBe(expected);
      });
  });

  it.each(records.filter((r) => r.kind === "text").map((r) => [r.source, r] as const))(
    "citation helpers %s",
    (_source, record) => {
      const text = record.input.text as string;
      const ids = record.input.ids as string[];
      const tagged = numericToTags(text, ids);
      expect({
        normalize_citations: normalizeCitations(text),
        strip_citations: stripCitations(text),
        is_refusal: isRefusal(text),
        numeric_to_tags: tagged,
        tags_to_numeric: tagsToNumeric(tagged, ids),
      }).toEqual(record.output);
    },
  );

  it.each(records.filter((r) => r.kind === "names").map((r) => [r.source, r] as const))(
    "unseen names %s",
    (_source, record) => {
      const { claim, evidence } = record.input as { claim: string; evidence: string };
      expect(unseenNames(claim, evidence)).toEqual(record.output);
    },
  );

  it.each(records.filter((r) => r.kind === "figures").map((r) => [r.source, r] as const))(
    "reads %s",
    (_source, record) => {
      const text = record.input.text as string;
      expect({
        figures: scan(text).map((f) => [f.value, text.slice(f.start, f.end), f.spelled]),
        stated: [...stated(text)].sort(compareCodePoints),
      }).toEqual(record.output);
    },
  );

  it("uses the same function-word lists", () => {
    const record = records.find((r) => r.kind === "stopwords");
    const sorted = (s: ReadonlySet<string>) => [...s].sort(compareCodePoints); // as Python sorts
    expect(record?.output).toEqual({
      english: sorted(ENGLISH),
      other_languages: sorted(OTHER_LANGUAGES),
    });
  });
});
