/**
 * Refusing is an outcome, with a code, never a guess.
 *
 * The model is told to emit one exact token, `INSUFFICIENT_CONTEXT`, when the
 * evidence does not answer the question. `isRefusal` recognises it however
 * the model decorates it (quotes, a period, a stray citation tag, wrong
 * case), as long as it is the WHOLE answer. The text shown for a refusal is
 * generated from the reason code, never taken from the model.
 */

import { ignoreCase, S, W } from "./py.js";

export const REFUSAL_SENTINEL = "INSUFFICIENT_CONTEXT";

const WORD_RE = new RegExp(`[${W}]+`, "gu");
const TAG_RE = new RegExp(`\\[(?:chunk:)?[${W}-]+\\]`, "gu");
// [\s\W]: whitespace or anything that is not a word character.
const DECOR = `[${S}]|[^${W}]`;
const SENTINEL_RE = ignoreCase(`^(?:${DECOR})*${REFUSAL_SENTINEL}(?:${DECOR})*$`);

/** Is this answer the refusal sentinel rather than a real answer? */
export function isRefusal(answer: string): boolean {
  // `(?:${DECOR})*` already consumes a final newline, so Python's `$` and
  // JavaScript's agree here.
  return SENTINEL_RE.test(answer.replace(TAG_RE, ""));
}

/** Can an answer that begins like this, up to a citation, still be the sentinel? */
export function mayBeRefusal(beginning: string): boolean {
  return (beginning.replace(TAG_RE, "").match(WORD_RE) ?? []).length < 2;
}

/** Why no answer was delivered, as something a UI or a log can act on. */
export const RefusalReason = {
  /** The passages do not answer it. */
  INSUFFICIENT_EVIDENCE: "INSUFFICIENT_EVIDENCE",
  /** Drafted, but the evidence does not support it. */
  UNVERIFIABLE_ANSWER: "UNVERIFIABLE_ANSWER",
  /** A time, token or attempt cap fired first. */
  BUDGET_EXHAUSTED: "BUDGET_EXHAUSTED",
} as const;
export type RefusalReason = (typeof RefusalReason)[keyof typeof RefusalReason];

const TEXT: Record<RefusalReason, string> = {
  INSUFFICIENT_EVIDENCE:
    "I couldn't find anything in the provided documents that answers this question.",
  UNVERIFIABLE_ANSWER:
    "I found related material, but couldn't confirm an answer was fully " +
    "supported by it, so I'm not going to guess.",
  BUDGET_EXHAUSTED:
    "This question hit the processing limit before a verified answer was " +
    "ready. Please try again.",
};

/** Prose that is safe to show for a reason code. No model output reaches it. */
export function refusalText(reason: RefusalReason): string {
  const text = TEXT[reason];
  if (text === undefined) throw new RangeError(`unknown refusal reason: ${String(reason)}`);
  return text;
}
