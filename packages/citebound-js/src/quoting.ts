/**
 * Show the reader where a claim comes from: the sentence, not just the document.
 *
 *     for (const claim of verdict.claims) {
 *       for (const quote of quotes(claim, passages)) {
 *         highlight(quote.passageId, quote.start, quote.end);
 *       }
 *     }
 *
 * `verify` decides whether a passage supports a claim. This finds the sentence
 * of that passage to show for it. It shares the gate's limits: it goes by
 * figures and words, not meaning. A port of quoting.py.
 */

import {
  type Claim,
  claimTerms,
  contentTerms,
  isEvidenceCommentary,
  LIST_MARKER_RE,
  MIN_WORDS_PER_SENTENCE,
  SENTENCE_SPLIT_RE,
} from "./grounding.js";
import { missing, needed, stated } from "./numbers.js";
import { type Passage, type PassageInit, withIds } from "./passages.js";
import { lstrip, pyLen, rstrip, S } from "./py.js";
import { figures } from "./units.js";
import { words } from "./words.js";

// A longer quote is linked by its ends, which also survives a footnote mark
// or a line break in the middle of it.
const LONGEST_WHOLE_LINK = 300;
const WORDS_AT_EACH_END = 5;

const BREAK_RE = new RegExp(SENTENCE_SPLIT_RE.source, "gu");
const SPACES_RE = new RegExp(`[${S}]+`, "u");
const LOWERCASE_RE = /^\p{Ll}/u;

/** A sentence of a passage that stands behind a claim. */
export interface Quote {
  readonly passageId: string;
  /** Exactly `passage.text.slice(start, end)`. */
  readonly text: string;
  readonly start: number;
  readonly end: number;
  /** Share of the claim's content words found in it, 0 to 1. */
  readonly match: number;
  /** Opens the source at this text, when `Passage.source` is a web address. */
  readonly url: string;
}

interface Sentence {
  start: number;
  end: number;
  shared: ReadonlySet<string>;
  numbers: ReadonlySet<string>;
}

/**
 * The sentences that best show the claim, from the passages that support it.
 *
 * One sentence per supporting passage, and another for each figure the first
 * one lacks. In reading order. Empty for a claim that was removed, and for one
 * that only says the passages hold no answer.
 *
 * `match` tells a close quote from a loose one: the more of the claim's words
 * a sentence holds, the more likely it is the one a person would pick.
 *
 * `passages` are the ones given to `verify`.
 */
export function quotes(
  claim: Claim,
  passages: ReadonlyArray<Passage | PassageInit>,
): readonly Quote[] {
  if (isEvidenceCommentary(claim.text)) return [];
  const terms = claimTerms(claim.text);
  const plain = claim.text.replace(LIST_MARKER_RE, "");
  const figuresNeeded = needed(plain, figures(plain));
  return withIds(passages)
    .filter((passage) => claim.supportedBy.includes(passage.id))
    .flatMap((passage) =>
      choose(readSentences(passage.text, terms), figuresNeeded).map(({ start, end, shared }) => {
        const text = passage.text.slice(start, end);
        return Object.freeze({
          passageId: passage.id,
          text,
          start,
          end,
          match: terms.size ? shared.size / terms.size : 0,
          url: link(passage.source, text),
        });
      }),
    );
}

function readSentences(text: string, terms: ReadonlySet<string>): Sentence[] {
  return sentenceSpans(text).map(([start, end]) => {
    const sentence = text.slice(start, end);
    const shared = new Set([...contentTerms(sentence)].filter((t) => terms.has(t)));
    return { start, end, shared, numbers: stated(sentence) };
  });
}

function choose(sentences: Sentence[], figuresNeeded: ReturnType<typeof needed>): Sentence[] {
  const total = sentences.length;
  const foundIn = new Map<string, number>();
  for (const { shared } of sentences) {
    for (const term of shared) foundIn.set(term, (foundIn.get(term) ?? 0) + 1);
  }
  // A word found in few of the sentences says more than one found in all.
  const weight = (s: Sentence) =>
    [...s.shared].reduce((sum, term) => sum + total + 1 - foundIn.get(term)!, 0);

  const chosen: Sentence[] = [];
  const left = sentences.map((sentence) => ({ sentence, weight: weight(sentence) }));
  let open = figuresNeeded;
  while (left.length) {
    // The sentence with most of the figures still to be shown, then the one
    // that says most. The first wins a tie.
    let at = 0;
    let fewest = Infinity;
    left.forEach(({ sentence, weight }, i) => {
      const unmet = missing(open, sentence.numbers).length;
      if (unmet < fewest || (unmet === fewest && weight > left[at]!.weight)) {
        at = i;
        fewest = unmet;
      }
    });
    const best = left.splice(at, 1)[0]!.sentence;
    if (fewest === open.length && (chosen.length || !best.shared.size)) break; // nothing new
    chosen.push(best);
    open = missing(open, best.numbers);
    if (!open.length) break;
  }
  return chosen.sort((a, b) => a.start - b.start);
}

/** Offsets of each sentence or line, without the white space around it. */
function sentenceSpans(text: string): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  const breaks = Array.from(text.matchAll(BREAK_RE), (m) => [m.index, m[0]] as const);
  let start = 0;
  for (const [end, gap] of [...breaks, [text.length, "\n"] as const]) {
    const piece = text.slice(start, end);
    const after = Math.min(end + gap.length, text.length);
    if (
      !gap.includes("\n") &&
      (words(piece).length < MIN_WORDS_PER_SENTENCE || LOWERCASE_RE.test(text.slice(after, after + 2)))
    ) {
      continue; // "No. 5", "Acme Inc. reported": not the end of a sentence
    }
    const left = lstrip(piece);
    if (left) out.push([start + piece.length - left.length, start + rstrip(piece).length]);
    start = after;
  }
  return out;
}

/** A link that scrolls to the text and highlights it, in any current browser. */
function link(source: string, text: string): string {
  if (!/^https?:\/\//.test(source)) return "";
  const tokens = text.split(SPACES_RE).filter(Boolean);
  const whole = tokens.join(" ");
  const ends =
    pyLen(whole) > LONGEST_WHOLE_LINK && tokens.length > 2 * WORDS_AT_EACH_END
      ? [tokens.slice(0, WORDS_AT_EACH_END).join(" "), tokens.slice(-WORDS_AT_EACH_END).join(" ")]
      : [whole];
  return `${source}${source.includes("#") ? "" : "#"}:~:text=${ends.map(encode).join(",")}`;
}

/** "-" separates parts of the directive, so it must be encoded too. */
function encode(text: string): string {
  return encodeURIComponent(text.replace(/\p{Cs}/gu, "?")).replace(
    /[-!*'()]/g,
    (ch) => `%${ch.charCodeAt(0).toString(16).toUpperCase()}`,
  );
}
