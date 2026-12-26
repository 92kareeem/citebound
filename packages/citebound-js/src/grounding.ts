/**
 * The deterministic grounding gate: the last check before a reader.
 *
 * One question per sentence: is there a retrieved passage that actually
 * supports this, and is the sentence pointing at it?
 *
 *   supported by the passages it cites          -> kept as written
 *   supported by a DIFFERENT retrieved passage  -> citation repaired to that one
 *   supported by nothing retrieved              -> stripped
 *
 * If more than `maxStrippedRatio` of the sentences are stripped the verdict is
 * `ok: false`. Every number in a claim must appear in a passage that claim
 * cites. An English operator guard rejects explicit polarity changes, and a
 * unit guard rejects "3 days" as support for "3 months".
 *
 * It does NOT judge semantic entailment: it checks evidence, not meaning.
 * This is a port of the Python library; verdicts are identical, and the
 * parity suite checks that on every benchmark case. See grounding.py for the
 * reasoning behind each rule.
 */

import {
  CITATION_RE,
  type CitationStyle,
  normalizeCitations,
  numericToTags,
  tagsToNumeric,
} from "./citations.js";
import { type Passage, type PassageInit, withIds } from "./passages.js";
import { PolarityGuard, statement } from "./polarity.js";
import {
  B,
  compareCodePoints,
  D,
  END,
  findAll,
  ignoreCase,
  rstrip,
  S,
  strip,
  W,
} from "./py.js";
import { isRefusal, RefusalReason, refusalText } from "./refusal.js";
import { figures, UnitGuard } from "./units.js";
import { ENGLISH, OTHER_LANGUAGES, STOPWORDS } from "./stopwords.js";
import { words } from "./words.js";

/** Refuse only if MOST of the answer is ungrounded. */
export const MAX_STRIPPED_RATIO = 0.5;
/** Fraction of a claim's content words that must appear in its evidence. */
export const MIN_LEXICAL_OVERLAP = 0.25;
/** A sentence needs at least this many real words to count as a claim. */
export const MIN_WORDS_PER_SENTENCE = 2;

const NUMBER_RE = new RegExp(`[${D}][${D},]*\\.?[${D}]*`, "gu");
// Markdown list markers, stripped before numbers are extracted, so "1. The
// window is 30 days" is not read as a claim about the number one.
const LIST_MARKER_RE = new RegExp(`^[${S}]*(?:[-*+]|[${D}]+[.)])[${S}]+`, "u");
// What may sit between two tags for them to be one group.
const BETWEEN_TAGS_RE = new RegExp(`^[${S}.,;:]*${END}`, "u");
// A sentence ends at terminal punctuation followed by whitespace, or at a
// line break (list items and table rows are claims in their own right).
const SENTENCE_SPLIT_RE = new RegExp(`(?<=[.!?])[${S}]+|\\n+`, "u");
// A passage id written INTO the prose: "the table in chunk a63a..._p0_s27_c0".
const CHUNK_REF_RE = new RegExp(
  `(?:${B}chunks?[${S}]*)?[${W}-]*_(?:p[${D}]+_)?s[${D}]+_c[${D}]+${B}|(?<![${W}])_c[${D}]+${B}`,
  "gu",
);
const EMPTY_PARENS_RE = new RegExp(`\\([${S}]*[,;${S}]*\\)`, "gu");
const SPACE_BEFORE_PUNCT_RE = new RegExp(`[${S}]+([,.;:])`, "gu");
const RUNS_OF_SPACE_RE = new RegExp(`[${S}]{2,}`, "gu");

// A blanket statement that no answer is available, naming no specific topic.
// See grounding.py for why "the passages do not mention X" is excluded.
const SP = `[${S}]`;
const EVIDENCE_COMMENTARY_RE = ignoreCase(
  `${B}(?:` +
    `(?:unable|not${SP}+able|cannot|can${SP}+not|can'?t)${SP}+(?:to${SP}+)?answer${B}[^\\n]*?${B}` +
    `(?:passages?|context|documents?|information)` +
    `|(?:may${SP}+not|do(?:es)?${SP}+not|don'?t|doesn'?t)${SP}+have${SP}+` +
    `(?:all${SP}+the${SP}+|sufficient${SP}+|enough${SP}+|complete${SP}+)?(?:necessary${SP}+)?information` +
    `${SP}+to${SP}+answer${SP}+the${SP}+question${B}` +
    `)`,
);
// A sentence that is nothing but a pointer to its own citations.
const BARE_CITATION_RE = ignoreCase(
  `^\\(?(?:see${SP}+)?passages?${SP}+[${D}]+` +
    `(?:${SP}*(?:,${SP}*and|,|and|-|to)${SP}*[${D}]+)*\\)?\\.?${END}`,
);
const HAS_DIGIT_RE = new RegExp(`[${D}]`, "u");


export const ClaimStatus = {
  /** Kept: the cited passages support it. */
  SUPPORTED: "supported",
  /** Kept: citation re-pointed to the passage that supports it. */
  REPAIRED: "repaired",
  /** Removed: nothing retrieved supports it. */
  STRIPPED: "stripped",
} as const;
export type ClaimStatus = (typeof ClaimStatus)[keyof typeof ClaimStatus];

/** One sentence of the answer and what happened to it. */
export interface Claim {
  readonly text: string;
  readonly status: ClaimStatus;
  /** Passage ids the model cited for it. */
  readonly cited: readonly string[];
  /** Passage ids that actually support it (empty if stripped). */
  readonly supportedBy: readonly string[];
  /** Figures no cited passage contained. */
  readonly unsupportedNumbers: readonly string[];
}

function claim(
  text: string,
  status: ClaimStatus,
  cited: readonly string[],
  supportedBy: readonly string[],
  unsupportedNumbers: readonly string[] = [],
): Claim {
  return Object.freeze({
    text,
    status,
    cited: Object.freeze([...cited]),
    supportedBy: Object.freeze([...supportedBy]),
    unsupportedNumbers: Object.freeze([...unsupportedNumbers]),
  });
}

/** The JSON shape of a verdict: the same keys, in the same order, as Python's. */
export interface VerdictDict {
  ok: boolean;
  answer: string;
  claims: Array<{
    text: string;
    status: ClaimStatus;
    cited: string[];
    supported_by: string[];
    unsupported_numbers: string[];
  }>;
  stripped_ratio: number;
  cited_ids: string[];
  repaired_citations: number;
  refusal: RefusalReason | null;
  is_refusal: boolean;
  passed: boolean;
  safe_text: string;
}

/** What the gate decided. `ok` is the one bit that matters; the rest explains it. */
export class Verdict {
  constructor(
    readonly ok: boolean,
    /** The supported subset, re-cited; empty when nothing survived. */
    readonly answer: string,
    readonly claims: readonly Claim[],
    readonly strippedRatio: number,
    /** Passages the surviving answer rests on, first-seen order. */
    readonly citedIds: readonly string[],
    readonly repairedCitations: number,
    /** Set when ok is false, or when the model refused. */
    readonly refusal: RefusalReason | null,
    /** The model itself said the evidence was insufficient. */
    readonly isRefusal: boolean = false,
  ) {
    Object.freeze(this);
  }

  get stripped(): readonly Claim[] {
    return this.claims.filter((c) => c.status === ClaimStatus.STRIPPED);
  }

  /** True when a verified answer exists. False for refusals of any kind. */
  get passed(): boolean {
    return this.ok && !this.isRefusal && strip(this.answer) !== "";
  }

  /**
   * The verified answer, or refusal prose generated from the reason code.
   * Never the rejected draft.
   */
  safeText(): string {
    if (this.passed) return this.answer;
    return refusalText(this.refusal ?? RefusalReason.UNVERIFIABLE_ANSWER);
  }

  /** A JSON-ready view, identical to the Python library's `to_dict()`. */
  toDict(): VerdictDict {
    return {
      ok: this.ok,
      answer: this.answer,
      claims: this.claims.map((c) => ({
        text: c.text,
        status: c.status,
        cited: [...c.cited],
        supported_by: [...c.supportedBy],
        unsupported_numbers: [...c.unsupportedNumbers],
      })),
      stripped_ratio: this.strippedRatio,
      cited_ids: [...this.citedIds],
      repaired_citations: this.repairedCitations,
      refusal: this.refusal,
      is_refusal: this.isRefusal,
      passed: this.passed,
      safe_text: this.safeText(),
    };
  }

  toJSON(): VerdictDict {
    return this.toDict();
  }
}

/**
 * Your own test of a claim against the evidence it rests on. `false` rejects
 * the claim; it must return a boolean, not a score.
 */
export type Check = (claim: string, evidence: string) => boolean;
/** A check that may be asynchronous, for `verifyAsync`: an NLI model, an LLM judge. */
export type AsyncCheck = (claim: string, evidence: string) => boolean | Promise<boolean>;

export interface VerifyOptions {
  /** `"numeric"` reads `[1]`, `[2, 3]` as 1-based positions in `passages`. */
  citationStyle?: CitationStyle;
  maxStrippedRatio?: number;
  minLexicalOverlap?: number;
  /**
   * Run on claims that already passed the built-in checks, so they can reject
   * a claim but never rescue one. A rejected claim is tried against the other
   * retrieved passages, then stripped.
   */
  checks?: readonly Check[];
}

export interface VerifyAsyncOptions extends Omit<VerifyOptions, "checks"> {
  checks?: readonly AsyncCheck[];
}

interface Options {
  maxStrippedRatio: number;
  minLexicalOverlap: number;
  questionNumbers: Set<string>;
}

// ------------------------------------------------------------------- helpers

function numbersIn(text: string): Set<string> {
  // Comma separators removed so "1,200" matches "1200".
  return new Set(findAll(NUMBER_RE, text).map((n) => n.replaceAll(",", "").replace(/\.+$/, "")));
}

function contentTerms(text: string): Set<string> {
  const out = new Set<string>();
  for (const w of words(text)) {
    const lower = w.toLowerCase();
    if (!ENGLISH.has(lower)) out.add(lower);
  }
  return out;
}

/**
 * A claim's content words, without the function words of its language. A
 * claim with more of another language's function words than English ones
 * loses those too; English claims lose only the English list.
 */
function claimTerms(text: string): Set<string> {
  const found = words(text).map((w) => w.toLowerCase());
  let english = 0;
  let other = 0;
  for (const w of found) {
    if (ENGLISH.has(w)) english++;
    if (OTHER_LANGUAGES.has(w)) other++;
  }
  const drop = english >= other ? ENGLISH : STOPWORDS;
  return new Set(found.filter((w) => !drop.has(w)));
}

function intersectionSize(a: ReadonlySet<string>, b: ReadonlySet<string>): number {
  let n = 0;
  for (const x of a) if (b.has(x)) n++;
  return n;
}

function minus(a: ReadonlySet<string>, ...others: ReadonlySet<string>[]): Set<string> {
  return new Set([...a].filter((x) => !others.some((o) => o.has(x))));
}

function overlap(claimTerms: ReadonlySet<string>, passage: Passage): number {
  const terms = contentTerms(passage.evidence);
  if (!terms.size || !claimTerms.size) return 0;
  return intersectionSize(claimTerms, terms) / claimTerms.size;
}

function withoutChunkRefs(sentence: string): string {
  let text = sentence.replace(CHUNK_REF_RE, " ");
  text = text.replace(EMPTY_PARENS_RE, "");
  text = text.replace(SPACE_BEFORE_PUNCT_RE, "$1");
  return strip(text.replace(RUNS_OF_SPACE_RE, " "));
}

/** "The main ones are:" introduces the claims that follow and asserts nothing. */
function isLeadIn(sentence: string): boolean {
  return rstrip(sentence).endsWith(":");
}

/** A blanket admission of no answer, naming no specific topic. */
function isEvidenceCommentary(sentence: string): boolean {
  if (BARE_CITATION_RE.test(strip(sentence))) return true;
  if (HAS_DIGIT_RE.test(sentence)) return false;
  return EVIDENCE_COMMENTARY_RE.test(sentence);
}

/** Pair each GROUP of consecutive citation tags with the text before it. */
function citedUnits(answer: string): Array<[string, string[]]> {
  const units: Array<[string, string[]]> = [];
  let pos = 0;
  for (const m of answer.matchAll(CITATION_RE)) {
    const between = answer.slice(pos, m.index);
    const id = m[1] as string;
    const last = units[units.length - 1];
    if (last && BETWEEN_TAGS_RE.test(between)) {
      if (!last[1].includes(id)) last[1].push(id);
    } else {
      units.push([between, [id]]);
    }
    pos = m.index + m[0].length;
  }
  return units;
}

/** The individual claims before a citation group, each checked on its own. */
function sentences(prose: string): string[] {
  const text = strip(strip(prose).replace(/^[.!?]+/, ""));
  const out: string[] = [];
  let carry = "";
  for (const raw of text.split(SENTENCE_SPLIT_RE)) {
    let piece = strip(raw);
    if (!piece) continue;
    if (carry) piece = `${carry} ${piece}`;
    if (words(piece).length < MIN_WORDS_PER_SENTENCE) {
      carry = piece;
      continue;
    }
    carry = "";
    out.push(piece);
  }
  if (carry && out.length) out[out.length - 1] = `${out[out.length - 1]} ${carry}`;
  return out;
}

/** Do the passages this claim cites, taken together, support it? */
function supportedByGroup(
  claimTerms: ReadonlySet<string>,
  claimNumbers: ReadonlySet<string>,
  passages: readonly Passage[],
  opt: Options,
): boolean {
  if (!passages.length || !claimTerms.size) return false;
  const evidenceTerms = new Set<string>();
  const evidenceNumbers = new Set<string>();
  for (const p of passages) {
    for (const t of contentTerms(p.evidence)) evidenceTerms.add(t);
    for (const n of numbersIn(p.evidence)) evidenceNumbers.add(n);
  }
  if (intersectionSize(claimTerms, evidenceTerms) / claimTerms.size < opt.minLexicalOverlap) {
    return false;
  }
  return minus(claimNumbers, evidenceNumbers, opt.questionNumbers).size === 0;
}

/** The first element with the largest key, as Python's `max()` returns. */
function maxBy<T>(items: readonly T[], key: (item: T) => readonly number[]): T {
  let best = items[0] as T;
  let bestKey = key(best);
  for (const item of items.slice(1)) {
    const k = key(item);
    const i = k.findIndex((v, j) => v !== bestKey[j]);
    if (i !== -1 && (k[i] as number) > (bestKey[i] as number)) {
      best = item;
      bestKey = k;
    }
  }
  return best;
}

/** The smallest set of these passages that together support the claim (greedy). */
function minimalSupport(
  claimTerms: ReadonlySet<string>,
  claimNumbers: ReadonlySet<string>,
  passages: readonly Passage[],
  opt: Options,
): Passage[] | null {
  if (!supportedByGroup(claimTerms, claimNumbers, passages, opt)) return null;
  const neededNumbers = minus(claimNumbers, opt.questionNumbers);
  const evidence = new Map(
    passages.map((p) => [p.id, [contentTerms(p.evidence), numbersIn(p.evidence)] as const]),
  );
  const chosen: Passage[] = [];
  const coveredTerms = new Set<string>();
  const coveredNumbers = new Set<string>();
  const remaining = [...passages];
  while (!supportedByGroup(claimTerms, claimNumbers, chosen, opt)) {
    const best = maxBy(remaining, (p) => {
      const [terms, numbers] = evidence.get(p.id)!;
      return [
        intersectionSize(minus(neededNumbers, coveredNumbers), numbers),
        intersectionSize(minus(claimTerms, coveredTerms), terms),
      ];
    });
    chosen.push(best);
    remaining.splice(remaining.indexOf(best), 1);
    const [terms, numbers] = evidence.get(best.id)!;
    for (const t of terms) if (claimTerms.has(t)) coveredTerms.add(t);
    for (const n of numbers) if (neededNumbers.has(n)) coveredNumbers.add(n);
  }
  return chosen;
}

/** The retrieved passage that best supports this claim, or null. */
function bestSupporting(
  claimTerms: ReadonlySet<string>,
  claimNumbers: ReadonlySet<string>,
  candidates: readonly Passage[],
  opt: Options,
  sentence: string,
  checks: readonly Check[],
): Passage | null {
  const supporting = candidates.filter((p) =>
    supportedByGroup(claimTerms, claimNumbers, [p], opt),
  );
  // Highest overlap first; the sort is stable, so the earlier passage wins a tie.
  const ranked = supporting
    .map((p) => [overlap(claimTerms, p), p] as const)
    .sort((a, b) => b[0] - a[0]);
  return ranked.find(([, p]) => passes(sentence, [p], checks))?.[1] ?? null;
}

function passes(
  sentence: string,
  support: readonly Passage[],
  checks: readonly Check[],
): boolean {
  const evidence = support.map((p) => p.evidence).join("\n\n");
  for (const check of checks) {
    const result: unknown = check(sentence, evidence);
    // A score or a promise is truthy, and would approve every claim silently.
    if (typeof result !== "boolean") {
      throw new TypeError("a check must return true or false (use verifyAsync for async checks)");
    }
    if (!result) return false;
  }
  return true;
}

function allNumbers(passages: readonly Passage[]): Set<string> {
  const out = new Set<string>();
  for (const p of passages) for (const n of numbersIn(p.evidence)) out.add(n);
  return out;
}

function failed(claims: readonly Claim[], ratio: number): Verdict {
  return new Verdict(false, "", claims, ratio, [], 0, RefusalReason.UNVERIFIABLE_ANSWER);
}

function checkThreshold(name: string, value: unknown): number {
  // Rejects NaN and infinities as well as out-of-range values, without
  // coercing strings, booleans or other caller mistakes.
  if (typeof value !== "number" || !(value >= 0 && value <= 1)) {
    throw new RangeError(`${name} must be a finite number between 0 and 1`);
  }
  return value;
}

// ---------------------------------------------------------------------- gate

/**
 * Check an answer against the passages it was generated from.
 *
 * `question` matters: numbers echoed from it are not fabrications. "Is 20 days
 * within the window?" invites an answer that restates 20 while the evidence
 * contains only 30.
 *
 * Thresholds must be numbers in [0, 1]; invalid options throw before
 * verification. Even at `maxStrippedRatio: 1`, at least one claim must
 * survive for the answer to pass.
 */
export function verify(
  answer: string,
  passages: ReadonlyArray<Passage | PassageInit>,
  question = "",
  options: VerifyOptions = {},
): Verdict {
  // Only an omitted option takes the default. An explicit null is a caller
  // mistake and is rejected like any other invalid value, as in Python.
  const citationStyle = options.citationStyle === undefined ? "tag" : options.citationStyle;
  if (citationStyle !== "tag" && citationStyle !== "numeric") {
    throw new RangeError("citation_style must be 'tag' or 'numeric'");
  }
  const opt: Options = {
    maxStrippedRatio: checkThreshold(
      "max_stripped_ratio",
      options.maxStrippedRatio === undefined ? MAX_STRIPPED_RATIO : options.maxStrippedRatio,
    ),
    minLexicalOverlap: checkThreshold(
      "min_lexical_overlap",
      options.minLexicalOverlap === undefined ? MIN_LEXICAL_OVERLAP : options.minLexicalOverlap,
    ),
    questionNumbers: numbersIn(question),
  };
  const checks = options.checks ?? [];
  const retrieved = withIds(passages);
  const ids = retrieved.map((p) => p.id);
  const position = new Map(ids.map((id, i) => [id, i] as const));

  let text = normalizeCitations(answer);
  if (citationStyle === "numeric") text = numericToTags(text, ids);

  if (isRefusal(text)) {
    return new Verdict(true, "", [], 0, [], 0, RefusalReason.INSUFFICIENT_EVIDENCE, true);
  }

  const byId = new Map(retrieved.map((p) => [p.id, p] as const));
  const units = citedUnits(text);
  if (!units.length) return failed([], 1); // no parseable citations: fail closed

  const claims: Claim[] = [];
  const kept: string[] = [];
  const citedIds: string[] = [];
  let stripped = 0;
  let repaired = 0;
  let total = 0;
  const polarityGuard = new PolarityGuard();
  const unitGuard = new UnitGuard();

  const remember = (pid: string) => {
    if (!citedIds.includes(pid)) citedIds.push(pid);
  };
  const acceptAsCommentary = (sentence: string, tagIds: string[], cited: Passage[]) => {
    // Kept with whatever it was cited with, never verified against content.
    total += 1;
    const tags = cited.map((p) => `[chunk:${p.id}]`).join(" ");
    kept.push(rstrip(`${sentence} ${tags}`));
    claims.push(claim(sentence, ClaimStatus.SUPPORTED, tagIds, cited.map((p) => p.id)));
    cited.forEach((p) => remember(p.id));
  };

  for (const [prose, tagIds] of units) {
    // Tags naming passages that were never retrieved cannot support anything.
    const cited = tagIds.flatMap((i) => (byId.has(i) ? [byId.get(i)!] : []));
    const found = sentences(prose);
    if (!found.length) {
      const candidate = strip(prose, " .,;:\n\t");
      if (isEvidenceCommentary(candidate)) {
        acceptAsCommentary(candidate, tagIds, cited);
        continue;
      }
      total += 1;
      stripped += 1; // degenerate: tags with nothing to stand behind
      claims.push(claim(candidate, ClaimStatus.STRIPPED, tagIds, []));
      continue;
    }

    for (const raw of found) {
      const sentence = withoutChunkRefs(raw);
      if (isEvidenceCommentary(sentence)) {
        acceptAsCommentary(strip(rstrip(sentence, ".")), tagIds, cited);
        continue;
      }
      if (isLeadIn(sentence) || words(sentence).length < MIN_WORDS_PER_SENTENCE) {
        continue; // not a claim; counts neither for nor against
      }
      total += 1;
      const plain = sentence.replace(LIST_MARKER_RE, "");
      const terms = claimTerms(sentence);
      const numbers = numbersIn(plain);
      const polarity = statement(plain);
      const quoted = figures(plain);
      const allowed = (p: Passage) => polarityGuard.allows(polarity, p) && unitGuard.allows(quoted, p);
      const eligible = cited.filter(allowed);
      let support = minimalSupport(terms, numbers, eligible, opt);
      if (support !== null && !passes(sentence, support, checks)) {
        // The smallest support may leave out a cited passage that holds what
        // the check looks for, so ask about all of them.
        const whole = eligible.length > support.length && passes(sentence, eligible, checks);
        support = whole ? eligible : null;
      }
      let status: ClaimStatus = ClaimStatus.SUPPORTED;
      if (support === null) {
        // Before stripping, look for a retrieved passage that does support
        // it, and re-point the citation so clicking it lands on the claim.
        const best = bestSupporting(
          terms,
          numbers,
          retrieved.filter(allowed),
          opt,
          sentence,
          checks,
        );
        if (best === null) {
          stripped += 1;
          const missing = [...minus(numbers, opt.questionNumbers, allNumbers(cited))].sort(
            compareCodePoints,
          );
          claims.push(claim(sentence, ClaimStatus.STRIPPED, tagIds, [], missing));
          continue;
        }
        support = [best];
        status = ClaimStatus.REPAIRED;
        repaired += 1;
      }

      // Retrieval order, so "[1][2]" never comes out as "[2][1]".
      support.sort((a, b) => position.get(a.id)! - position.get(b.id)!);
      const tags = support.map((p) => `[chunk:${p.id}]`).join(" ");
      kept.push(`${strip(rstrip(sentence, "."))} ${tags}`);
      claims.push(claim(sentence, status, tagIds, support.map((p) => p.id)));
      support.forEach((p) => remember(p.id));
    }
  }

  if (total === 0) return failed(claims, 1); // nothing but lead-ins: fail closed

  const ratio = stripped / total;
  let clean = kept.join(". ") + (kept.length ? "." : "");
  if (citationStyle === "numeric") clean = tagsToNumeric(clean, ids);
  const ok = kept.length > 0 && ratio <= opt.maxStrippedRatio;
  return new Verdict(
    ok,
    // A failed verdict carries no text: handing back a partial answer the
    // gate just judged untrustworthy invites a caller to ship it.
    ok ? clean : "",
    claims,
    ratio,
    citedIds,
    repaired,
    ok ? null : RefusalReason.UNVERIFIABLE_ANSWER,
  );
}

/**
 * `verify` with checks that may be asynchronous. Claims are checked
 * concurrently, and each claim and evidence pair is asked about once per check.
 */
export async function verifyAsync(
  answer: string,
  passages: ReadonlyArray<Passage | PassageInit>,
  question = "",
  options: VerifyAsyncOptions = {},
): Promise<Verdict> {
  // Run the synchronous gate treating unanswered questions as passed, ask
  // them all at once, and repeat until the gate has nothing new to ask. A
  // rejection can raise a new question (is there another passage?), and there
  // are finitely many, so this ends.
  const answers = new Map<string, boolean>();
  for (;;) {
    const open = new Map<string, () => boolean | Promise<boolean>>();
    const checks = (options.checks ?? []).map((check, i): Check => (claim, evidence) => {
      const key = JSON.stringify([i, claim, evidence]);
      if (answers.has(key)) return answers.get(key)!;
      open.set(key, () => check(claim, evidence));
      return true;
    });
    const verdict = verify(answer, passages, question, { ...options, checks });
    if (!open.size) return verdict;
    await Promise.all([...open].map(async ([key, ask]) => answers.set(key, await ask())));
  }
}
