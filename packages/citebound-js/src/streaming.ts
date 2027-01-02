/**
 * Check an answer while the model is still writing it.
 *
 *     const stream = new VerifiedStream(passages, question, { citationStyle: "numeric" });
 *     for await (const token of llmTokens) show(stream.feed(token));
 *     show(stream.finish());
 *
 * A sentence is held back until its citation arrives, checked, and only then
 * released. So a sentence that fails the check is never shown, and the reader
 * sees a sentence at a time instead of waiting for the whole answer.
 */

import { CITATION_RE } from "./citations.js";
import { citedUnits, Gate, refused, type Verdict, type VerifyOptions } from "./grounding.js";
import type { Passage, PassageInit } from "./passages.js";
import { S } from "./py.js";
import { isRefusal } from "./refusal.js";

const CLOSING_RE = /[\]】］〕]/;
// After a citation group: what may still be followed by another tag of the
// same group, then a bracket that may turn out to be that tag.
const GROUP_MAY_GO_ON_RE = new RegExp(`^[${S}.,;:]*(?:[\\[【［〔][^\\]】］〕]*)?$`, "u");

/**
 * `verify` for an answer that arrives in pieces.
 *
 * Takes the same options and reaches the same verdict. When the answer
 * passes, the released text put together is exactly `verdict.answer`.
 *
 * Whether *most* of an answer is unsupported is known only at its end. If the
 * answer is then refused, the sentences already shown did each pass, and
 * `finish` returns the refusal to show after them. To show nothing of a
 * refused answer, use `verify`, or replace the text with `verdict.safeText()`.
 */
export class VerifiedStream {
  readonly #gate: Gate;
  #draft = "";
  #unitsChecked = 0;
  #citationPending = false;
  #hasShown = false;
  #verdict: Verdict | null = null;

  constructor(
    passages: ReadonlyArray<Passage | PassageInit>,
    question = "",
    options: VerifyOptions = {},
  ) {
    this.#gate = new Gate(passages, question, options);
  }

  /** The verdict on the whole answer. Available once `finish` was called. */
  get verdict(): Verdict {
    if (this.#verdict === null) throw new Error("the verdict is known only after finish()");
    return this.#verdict;
  }

  /** Add the next piece of the draft. Returns what may now be shown, often nothing. */
  feed(text: string): string {
    if (this.#verdict !== null) throw new Error("feed() was called after finish()");
    this.#draft += text;
    // Nothing can be released before a citation closes, so most pieces cost
    // no more than this.
    if (!this.#citationPending && !CLOSING_RE.test(text)) return "";
    const tagged = this.#gate.withTags(this.#draft);
    const afterLastTag = tagged.split(CITATION_RE).at(-1)!;
    this.#citationPending = GROUP_MAY_GO_ON_RE.test(afterLastTag);
    return isRefusal(tagged) ? "" : this.#release(tagged, this.#citationPending);
  }

  /** End the draft. Returns the last text to show, which is a refusal if it failed. */
  finish(): string {
    if (this.#verdict !== null) throw new Error("finish() was called twice");
    const tagged = this.#gate.withTags(this.#draft);
    if (isRefusal(tagged)) {
      this.#verdict = refused();
      return this.#verdict.safeText();
    }
    const hadShown = this.#hasShown;
    const rest = this.#release(tagged, false);
    this.#verdict = this.#gate.verdict();
    if (this.#verdict.ok) return rest;
    return (hadShown ? "\n\n" : "") + this.#verdict.safeText();
  }

  #release(tagged: string, holdLast: boolean): string {
    const units = citedUnits(tagged);
    const ready = holdLast ? units.length - 1 : units.length;
    let out = "";
    for (const [prose, tagIds] of units.slice(this.#unitsChecked, Math.max(ready, 0))) {
      for (const sentence of this.#gate.add(prose, tagIds)) {
        out += this.#hasShown ? ` ${sentence}.` : `${sentence}.`;
        this.#hasShown = true;
      }
    }
    this.#unitsChecked = Math.max(this.#unitsChecked, ready);
    return out;
  }
}
