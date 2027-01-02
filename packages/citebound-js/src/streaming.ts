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
import {
  asTags,
  type Check,
  type CitedUnit,
  citedUnits,
  Gate,
  type Judged,
  refused,
  settle,
  type Verdict,
  type VerifyAsyncOptions,
  type VerifyOptions,
} from "./grounding.js";
import type { Passage, PassageInit } from "./passages.js";
import { S } from "./py.js";
import { isRefusal, mayBeRefusal } from "./refusal.js";

const CLOSING_RE = /[\]】］〕]/;
// After a citation group: what may still be followed by another tag of the
// same group, then a bracket that may turn out to be that tag.
const GROUP_MAY_GO_ON_RE = new RegExp(`^[${S}.,;:]*(?:[\\[【［〔][^\\]】］〕]*)?$`, "u");

/** Everything about a stream except who runs the checks. */
class Draft {
  readonly gate: Gate;
  #text = ""; // only what is not checked yet, so a long answer stays cheap
  #citationPending = false;
  #mayBeRefusal = true;
  #hasShown = false;
  #isFinished = false;
  #verdict: Verdict | null = null;

  constructor(
    passages: ReadonlyArray<Passage | PassageInit>,
    question: string,
    options: Omit<VerifyOptions, "checks">,
  ) {
    this.gate = new Gate(passages, question, options);
  }

  get verdict(): Verdict {
    if (this.#verdict === null) throw new Error("the verdict is known only after finish()");
    return this.#verdict;
  }

  /** Add a piece. Returns the units whose citations are now complete. */
  add(piece: string): CitedUnit[] {
    if (this.#isFinished) throw new Error("feed() was called after finish()");
    this.#text += piece;
    // Nothing can be released before a citation closes, so most pieces cost
    // no more than this.
    if (!this.#citationPending && !CLOSING_RE.test(piece)) return [];
    const tagged = this.gate.withTags(this.#text);
    const afterLastTag = tagged.split(CITATION_RE).at(-1)!;
    if (this.#mayBeRefusal) {
      this.#mayBeRefusal = mayBeRefusal(tagged.slice(0, tagged.length - afterLastTag.length));
      if (this.#mayBeRefusal) return [];
    }
    const units: CitedUnit[] = citedUnits(tagged);
    this.#text = afterLastTag;
    const last = GROUP_MAY_GO_ON_RE.test(afterLastTag) ? units.pop() : undefined;
    this.#citationPending = last !== undefined;
    if (last) this.#text = last[0] + asTags(last[1]) + afterLastTag;
    return units;
  }

  /** Nothing more comes. Returns the units left, or null if the model refused. */
  end(): CitedUnit[] | null {
    if (this.#isFinished) throw new Error("finish() was called twice");
    this.#isFinished = true;
    const tagged = this.gate.withTags(this.#text);
    return this.#mayBeRefusal && isRefusal(tagged) ? null : citedUnits(tagged);
  }

  /** The text that may now be shown. */
  show(judged: readonly Judged[]): string {
    let out = "";
    for (const sentence of this.gate.accept(judged)) {
      out += this.#hasShown ? ` ${sentence}.` : `${sentence}.`;
      this.#hasShown = true;
    }
    return out;
  }

  /** The last text to show, which is a refusal if the answer failed. */
  close(judged: readonly Judged[] | null): string {
    if (judged === null) {
      this.#verdict = refused();
      return this.#verdict.safeText();
    }
    const hadShown = this.#hasShown;
    const rest = this.show(judged);
    this.#verdict = this.gate.verdict();
    if (this.#verdict.ok) return rest;
    return (hadShown ? "\n\n" : "") + this.#verdict.safeText();
  }
}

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
  readonly #draft: Draft;
  readonly #checks: readonly Check[] | undefined;

  constructor(
    passages: ReadonlyArray<Passage | PassageInit>,
    question = "",
    options: VerifyOptions = {},
  ) {
    this.#draft = new Draft(passages, question, options);
    this.#checks = options.checks;
  }

  /** The verdict on the whole answer. Available once `finish` was called. */
  get verdict(): Verdict {
    return this.#draft.verdict;
  }

  /** Add the next piece of the draft. Returns what may now be shown, often nothing. */
  feed(text: string): string {
    return this.#draft.show(this.#draft.gate.judge(this.#draft.add(text), this.#checks));
  }

  /** End the draft. Returns the last text to show, which is a refusal if it failed. */
  finish(): string {
    const units = this.#draft.end();
    return this.#draft.close(units && this.#draft.gate.judge(units, this.#checks));
  }
}

/**
 * `VerifiedStream` with checks that may be asynchronous, such as an LLM judge.
 * Await each call before making the next one.
 */
export class VerifiedStreamAsync {
  readonly #draft: Draft;
  readonly #checks: VerifyAsyncOptions["checks"];

  constructor(
    passages: ReadonlyArray<Passage | PassageInit>,
    question = "",
    options: VerifyAsyncOptions = {},
  ) {
    this.#draft = new Draft(passages, question, options);
    this.#checks = options.checks;
  }

  /** The verdict on the whole answer. Available once `finish` has resolved. */
  get verdict(): Verdict {
    return this.#draft.verdict;
  }

  /** Add the next piece of the draft. Resolves to what may now be shown, often nothing. */
  async feed(text: string): Promise<string> {
    return this.#draft.show(await this.#judge(this.#draft.add(text)));
  }

  /** End the draft. Resolves to the last text to show, which is a refusal if it failed. */
  async finish(): Promise<string> {
    const units = this.#draft.end();
    return this.#draft.close(units && (await this.#judge(units)));
  }

  #judge(units: readonly CitedUnit[]): Promise<Judged[]> {
    return settle(this.#checks, (checks) => this.#draft.gate.judge(units, checks));
  }
}
