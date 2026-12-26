/**
 * `citebound`: run the gate from a shell or a CI step.
 *
 *     npx citebound check --answer answer.txt --passages passages.json
 *     npx citebound check --answer answer.txt --passages passages.json --numeric --json
 *     echo "Refunds take 30 days [1]." | npx citebound check --passages passages.json --numeric
 *
 * `passages.json` is a list of strings, or a list of objects with `text` and
 * any other Passage field (snake_case or camelCase). Exit code 0 when the
 * answer is verified, 1 when it is not, 2 for a usage error. Same flags and
 * output as the Python CLI.
 */

import { readFileSync } from "node:fs";

import { MAX_STRIPPED_RATIO, type Verdict, verify } from "./grounding.js";
import { Passage, type PassageInit, passagesFromTexts, withIds } from "./passages.js";
import { VERSION } from "./index.js";

const USAGE = `usage: citebound check [--answer FILE] --passages FILE [--question TEXT]
                      [--numeric] [--max-stripped RATIO] [--json]
       citebound --version`;

class UsageError extends Error {}

const FIELDS: Record<string, keyof PassageInit> = {
  text: "text",
  id: "id",
  section: "section",
  source: "source",
  page: "page",
  char_start: "charStart",
  charStart: "charStart",
  char_end: "charEnd",
  charEnd: "charEnd",
  document_sha256: "documentSha256",
  documentSha256: "documentSha256",
  provenance_hash: "provenanceHash",
  provenanceHash: "provenanceHash",
};

function loadPassages(path: string): Passage[] {
  const raw: unknown = JSON.parse(readFileSync(path, "utf8"));
  if (!Array.isArray(raw) || raw.length === 0) {
    throw new UsageError("passages file must be a non-empty JSON list");
  }
  if (raw.every((x) => typeof x === "string")) return passagesFromTexts(raw as string[]);
  return withIds(
    raw.map((item: unknown) => {
      const x = typeof item === "string" ? { text: item } : item;
      if (!x || typeof x !== "object" || !("text" in x)) {
        throw new UsageError("each passage must be a string or an object with a 'text' field");
      }
      const init: Record<string, unknown> = {};
      const metadata: Record<string, unknown> = {
        ...((x as { metadata?: Record<string, unknown> }).metadata ?? {}),
      };
      for (const [k, v] of Object.entries(x)) {
        if (k === "metadata") continue;
        const field = FIELDS[k];
        if (field) init[field] = v;
        else metadata[k] = v;
      }
      return new Passage({ ...(init as unknown as PassageInit), metadata });
    }),
  );
}

/** Python's `f"{x:.0%}"`: rounds half to even, so 12.5% prints as "12%". */
function percent(x: number): string {
  const v = x * 100;
  let r = Math.round(v);
  if (Math.abs(v % 1) === 0.5 && r % 2 !== 0) r -= 1;
  return `${r}%`;
}

function printHuman(v: Verdict, maxStripped: number): void {
  if (v.isRefusal) {
    console.log("REFUSED by the model: the evidence does not answer the question.");
    return;
  }
  const label = v.ok ? "VERIFIED" : "NOT VERIFIED";
  console.log(
    `${label}: ${v.claims.length - v.stripped.length}/${v.claims.length} claims supported, ` +
      `${v.repairedCitations} citation(s) repaired, ` +
      `${percent(v.strippedRatio)} stripped (limit ${percent(maxStripped)})`,
  );
  const marks = { supported: "+", repaired: "~", stripped: "-" } as const;
  for (const c of v.claims) {
    let detail = "";
    if (c.status === "stripped" && c.unsupportedNumbers.length) {
      detail = `  (figures not in cited evidence: ${c.unsupportedNumbers.join(", ")})`;
    } else if (c.status === "repaired") {
      detail = `  (cited ${c.cited.join(", ") || "nothing"}; supported by ${c.supportedBy.join(", ")})`;
    }
    console.log(`  ${marks[c.status]} ${c.text || "<no text>"}${detail}`);
  }
  console.log(`\n${v.ok ? v.answer : v.safeText()}`);
}

function parse(argv: string[]) {
  const args = {
    answer: "",
    passages: "",
    question: "",
    numeric: false,
    json: false,
    maxStripped: MAX_STRIPPED_RATIO,
  };
  const [command, ...rest] = argv;
  if (command !== "check") throw new UsageError("the only command is 'check'");
  for (let i = 0; i < rest.length; i++) {
    const flag = rest[i];
    const value = () => {
      const v = rest[++i];
      if (v === undefined) throw new UsageError(`${flag} needs a value`);
      return v;
    };
    if (flag === "--answer") args.answer = value();
    else if (flag === "--passages") args.passages = value();
    else if (flag === "--question") args.question = value();
    else if (flag === "--numeric") args.numeric = true;
    else if (flag === "--json") args.json = true;
    else if (flag === "--max-stripped") args.maxStripped = Number(value());
    else throw new UsageError(`unknown argument: ${flag}`);
  }
  if (!args.passages) throw new UsageError("--passages is required");
  return args;
}

export function main(argv: string[] = process.argv.slice(2)): number {
  if (argv[0] === "--version") {
    console.log(VERSION);
    return 0;
  }
  try {
    const args = parse(argv);
    const answer = readFileSync(args.answer || 0, "utf8");
    const verdict = verify(answer, loadPassages(args.passages), args.question, {
      citationStyle: args.numeric ? "numeric" : "tag",
      maxStrippedRatio: args.maxStripped,
    });
    if (args.json) console.log(JSON.stringify(verdict.toDict(), null, 2));
    else printHuman(verdict, args.maxStripped);
    return verdict.passed ? 0 : 1;
  } catch (err) {
    if (err instanceof UsageError || err instanceof RangeError) {
      console.error(`${USAGE}\ncitebound: error: ${err.message}`);
      return 2;
    }
    throw err;
  }
}
