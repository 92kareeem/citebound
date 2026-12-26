/**
 * Conservative English operator checks, not a semantic entailment model.
 *
 * Operators are compared only between sentences with identical normalized
 * content anchors, so an unrelated prohibition elsewhere in a passage cannot
 * invalidate a faithful claim. Missing modal or ordering words can be a
 * harmless summary; explicit opposing operators cannot. Quantifier weakening
 * is deliberately allowed: completeness is a separate task.
 */

import { B, D, S, setEquals, strip, W } from "./py.js";
import type { Passage } from "./passages.js";

const SENTENCES = new RegExp(`(?<=[.!?])[${S}]+|[\\n;]+`, "u");
const WORDS = new RegExp(`[a-z]{2,}|[${D}][${D},]*(?:\\.[${D}]+)?`, "gu");
const FILLER = new Set([
  "the", "an", "and", "are", "is", "was", "were", "be", "been", "being", "do", "does", "did",
  "has", "have", "had", "to", "of", "for", "in", "on", "at", "by", "with", "it", "its", "that",
  "this", "they", "their", "can",
]);
// Long phrases first so 'no more than' is a ceiling, not a negation.
const OPERATORS: ReadonlyArray<readonly [string, string, string]> = [
  ["comparison", "upper", "no more than|at most|less than|below|lower than"],
  ["comparison", "lower", "no fewer than|at least|more than|above|higher than"],
  ["negation", "negative", "not|never|no|neither|nor"],
  ["modality", "required", "must|shall|required to|requires?|mandatory"],
  ["modality", "optional", "may|can|optional"],
  ["modality", "recommended", "should|recommended"],
  ["quantifier", "universal", "all|every|each|always"],
  ["quantifier", "partial", "some|sometimes"],
  ["time", "before", "prior to|before"],
  ["time", "after", "following|after"],
];
const PATTERNS = OPERATORS.map(
  ([kind, value, pattern]) => [kind, value, new RegExp(`${B}(?:${pattern})${B}`, "gu")] as const,
);
const CONTRACTIONS = new RegExp(
  `${B}(?:cannot|can't|won't|shan't)${B}|${B}([${W}]+)n't${B}`,
  "gu",
);
// Discourse 'No.' and additive 'not only' do not negate the proposition.
const DISCOURSE = new RegExp(`^[${S}]*no[.,!][${S}]*|${B}not only${B}`, "gu");

export interface Statement {
  readonly anchors: ReadonlySet<string>;
  readonly operators: ReadonlyMap<string, ReadonlySet<string>>;
}

export function statement(input: string): Statement {
  let text = input.toLowerCase().replaceAll("\u2019", "'");
  text = text.replace(CONTRACTIONS, "not");
  text = text.replace(DISCOURSE, "");
  const operators = new Map<string, Set<string>>();
  for (const [kind, value, pattern] of PATTERNS) {
    pattern.lastIndex = 0;
    if (pattern.test(text)) {
      const set = operators.get(kind) ?? new Set<string>();
      set.add(value);
      operators.set(kind, set);
      text = text.replace(pattern, " ");
    }
  }
  // Only the common plural/third-person suffix is folded. This is an
  // alignment aid, not stemming or a claim of language understanding.
  const anchors = new Set<string>();
  for (const [w] of text.matchAll(WORDS)) {
    if (FILLER.has(w)) continue;
    anchors.add(w.endsWith("s") && Array.from(w).length > 3 ? w.slice(0, -1) : w.replaceAll(",", ""));
  }
  return { anchors, operators };
}

function opposes(claim: Statement, evidence: Statement): boolean {
  const c = claim.operators;
  const e = evidence.operators;
  if (!setEquals(c.get("negation"), e.get("negation"))) return true;
  for (const kind of ["modality", "comparison", "time"]) {
    const left = c.get(kind) ?? new Set<string>();
    const right = e.get(kind) ?? new Set<string>();
    // Multiple operators need clause scope, which this guard cannot infer.
    if (left.size === 1 && right.size === 1 && !setEquals(left, right)) return true;
  }
  return (
    setEquals(c.get("quantifier"), new Set(["universal"])) &&
    setEquals(e.get("quantifier"), new Set(["partial"]))
  );
}

/**
 * Whether matching evidence sentences all oppose the claim. Ties with both
 * polarities are left alone. Numbers remain anchors, so another threshold or
 * year cannot supply the polarity.
 */
export function conflicts(claim: Statement, evidence: readonly Statement[]): boolean {
  if (!claim.anchors.size) return false;
  let opposing = false;
  for (const candidate of evidence) {
    if (!setEquals(candidate.anchors, claim.anchors)) continue;
    if (!opposes(claim, candidate)) return false;
    opposing = true;
  }
  return opposing;
}

/** Request-local evidence parsing; no retained document data across calls. */
export class PolarityGuard {
  private readonly evidence = new Map<string, readonly Statement[]>();

  allows(claim: Statement, passage: Passage): boolean {
    let parsed = this.evidence.get(passage.id);
    if (parsed === undefined) {
      // Headings still supply lexical/numeric evidence in the grounding
      // gate, but must not supply a body's sentence polarity here.
      parsed = passage.text
        .split(SENTENCES)
        .filter((t) => strip(t) !== "")
        .map(statement);
      this.evidence.set(passage.id, parsed);
    }
    return !conflicts(claim, parsed);
  }
}
