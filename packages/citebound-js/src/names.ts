/**
 * Names in a claim that its evidence never mentions: an opt-in check.
 * Port of names.py; see it for the rules and for how precise this is.
 *
 *     verify(answer, passages, "", { checks: [namesInEvidence] });
 */

import { pyLen, rstrip } from "./py.js";

const WORD_RE = /[\p{L}\p{Nl}\p{No}]+/gu;
const UPPER = /^\p{Lu}/u;
const ALL_UPPER = /^\p{Lu}+$/u;
const MIN_NAME_LENGTH = 3;
// After these a capital may open a quotation, a list item or a sentence.
const OPENERS = new Set(":\"“‘'’.!?*•-(");
const NOT_NAMES = new Set(
  (
    "january february march april may june july august september october november december " +
    "monday tuesday wednesday thursday friday saturday sunday " +
    "mondays tuesdays wednesdays thursdays fridays saturdays sundays " +
    "united states america american british english fahrenheit celsius passage passages step " +
    "the and for but not are was his her its our they this that these those"
  ).split(" "),
);

/** The names in `claim` that `evidence` never mentions, in order. */
export function unseenNames(claim: string, evidence: string): string[] {
  const text = claim.normalize("NFKC");
  const found = Array.from(text.matchAll(WORD_RE));
  // A heading or a title capitalises most words, so capitals say nothing.
  if (2 * found.filter((m) => UPPER.test(m[0])).length > found.length) return [];
  const seen = evidence.normalize("NFKC").toLowerCase();
  const out: string[] = [];
  for (const m of found.slice(1)) {
    const word = m[0];
    if (pyLen(word) < MIN_NAME_LENGTH || !UPPER.test(word) || ALL_UPPER.test(word)) continue;
    const lower = word.toLowerCase();
    const before = rstrip(text.slice(0, m.index));
    if (NOT_NAMES.has(lower) || OPENERS.has(before.slice(-1))) continue;
    // The stem, so that an inflected or derived form counts as the name.
    const letters = Array.from(lower);
    const stem = letters.slice(0, Math.max(4, letters.length - 3)).join("");
    if (!seen.includes(stem) && !out.includes(word)) out.push(word);
  }
  return out;
}

/** A check for `verify`: does the evidence mention every name? */
export function namesInEvidence(claim: string, evidence: string): boolean {
  return unseenNames(claim, evidence).length === 0;
}
