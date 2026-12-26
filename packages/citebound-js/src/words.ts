/**
 * Content words, in any script. Port of words.py; see it for the reasoning.
 *
 * A word is a run of letters and combining marks after NFKC normalisation.
 * Scripts written without spaces (Chinese, Japanese kana, Thai, Lao, Khmer,
 * Myanmar) are cut into overlapping character pairs; elsewhere a word needs
 * at least two characters. Pure-ASCII text takes the original path, so
 * English verdicts are unchanged.
 *
 * Python's `[^\W\d_]` is `[\p{L}\p{Nl}\p{No}]`. Python takes combining marks
 * from a table pinned to Unicode 15.0; `\p{M}` here follows the engine's
 * Unicode version, which differs only for marks added since.
 */

import { findAll } from "./py.js";

const ASCII_ONLY = /^[\x00-\x7f]*$/;
const ASCII_WORD_RE = /[A-Za-z]{2,}/g;

const UNSPACED =
  "\\u0e00-\\u0eff\\u1000-\\u109f\\u1780-\\u17ff\\u3040-\\u30ff\\u31f0-\\u31ff" +
  "\\u3400-\\u4dbf\\u4e00-\\u9fff\\uf900-\\ufaff\\uff66-\\uff9f\\u{20000}-\\u{3ffff}";
const LETTER = "[\\p{L}\\p{Nl}\\p{No}\\p{M}]";
const WORD_RE = new RegExp(
  `((?:(?=[${UNSPACED}])${LETTER})+)|(?:(?![${UNSPACED}])${LETTER})+`,
  "gu",
);

/** The words of `text`, in order, case preserved. */
export function words(text: string): string[] {
  if (ASCII_ONLY.test(text)) return findAll(ASCII_WORD_RE, text);
  const out: string[] = [];
  for (const m of text.normalize("NFKC").matchAll(WORD_RE)) {
    const run = Array.from(m[0]);
    if (m[1] === undefined) {
      if (run.length >= 2) out.push(m[0]);
    } else if (run.length === 1) {
      out.push(m[0]);
    } else {
      for (let i = 0; i < run.length - 1; i++) out.push(run[i]! + run[i + 1]!);
    }
  }
  return out;
}
