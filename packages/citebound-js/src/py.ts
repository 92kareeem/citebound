/**
 * Python `re` and `str` semantics, spelled out for JavaScript.
 *
 * The verdicts must be identical to the Python library's, and the two
 * languages disagree on what several regex shorthands mean:
 *
 *   Python 3 (str patterns)          JavaScript (even with the `u` flag)
 *   \w  letter, number or "_"        ASCII [A-Za-z0-9_]
 *   \d  any decimal digit (Nd)       ASCII [0-9]
 *   \s  str.isspace() characters     a different set (has U+FEFF, lacks U+0085, U+001C-U+001F)
 *   \b  boundary of the Unicode \w   boundary of the ASCII \w
 *   .   anything but "\n"            anything but "\n", "\r", U+2028, U+2029
 *   $   end, or before a final "\n"  end only
 *   (?i) "i" also matches U+0130 and U+0131; JavaScript's case folding does not
 *
 * Every pattern in this package is written with the constants below instead
 * of the shorthands, so it means what the Python pattern means. These were
 * derived by testing every code point against CPython 3.12's `re`, and the
 * parity suite checks the result against the Python library itself.
 */

/** Python `\w`, for use inside a character class. */
export const W = "\\p{L}\\p{N}_";
/** Python `\d`, for use inside a character class. */
export const D = "\\p{Nd}";
/** Python `\s` / `str.isspace()`, for use inside a character class. */
export const S =
  "\\t\\n\\v\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
/** Python `\b`. */
export const B = `(?:(?<=[${W}])(?![${W}])|(?<![${W}])(?=[${W}]))`;
/** Python `$` without MULTILINE: the end, or just before a final newline. */
export const END = "(?=\\n?$)";

/**
 * Python IGNORECASE on a pattern that is otherwise ASCII: compile with the
 * `iu` flags, after widening every "i" to the four characters Python treats
 * as the same letter. The patterns passed here contain no escape or class
 * that uses the letter i, so the substitution cannot touch syntax.
 */
export function ignoreCase(source: string): RegExp {
  return new RegExp(source.replace(/[iI]/g, "[i\\u0130\\u0131]"), "iu");
}

const WHITESPACE = new RegExp(`^[${S}]$`, "u");

function isSpace(ch: string): boolean {
  return WHITESPACE.test(ch);
}

/** `str.strip()` / `str.strip(chars)`. */
export function strip(text: string, chars?: string): string {
  return rstrip(lstrip(text, chars), chars);
}

/** `str.lstrip()` / `str.lstrip(chars)`. */
export function lstrip(text: string, chars?: string): string {
  const drop = chars === undefined ? isSpace : (ch: string) => chars.includes(ch);
  const units = Array.from(text);
  let i = 0;
  while (i < units.length && drop(units[i] as string)) i++;
  return units.slice(i).join("");
}

/** `str.rstrip()` / `str.rstrip(chars)`. */
export function rstrip(text: string, chars?: string): string {
  const drop = chars === undefined ? isSpace : (ch: string) => chars.includes(ch);
  const units = Array.from(text);
  let end = units.length;
  while (end > 0 && drop(units[end - 1] as string)) end--;
  return units.slice(0, end).join("");
}

/** Python's string ordering: by code point, not by UTF-16 code unit. */
export function compareCodePoints(a: string, b: string): number {
  const x = Array.from(a);
  const y = Array.from(b);
  const n = Math.min(x.length, y.length);
  for (let i = 0; i < n; i++) {
    const d = (x[i] as string).codePointAt(0)! - (y[i] as string).codePointAt(0)!;
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

/** Python's `len()`: code points, not UTF-16 code units. */
export function pyLen(text: string): number {
  let n = 0;
  for (const _ of text) n++;
  return n;
}

/** The index `count` code points before `index` (not crossing 0). */
export function codePointsBack(text: string, index: number, count: number): number {
  let i = index;
  for (let k = 0; k < count && i > 0; k++) {
    const low = text.charCodeAt(i - 1);
    const high = i >= 2 ? text.charCodeAt(i - 2) : 0;
    const pair = low >= 0xdc00 && low <= 0xdfff && high >= 0xd800 && high <= 0xdbff;
    i -= pair ? 2 : 1;
  }
  return i;
}

const ND = new RegExp(`^[${D}]$`, "u");

/**
 * Python's `int()` on a run of decimal digits from any script ("١٢" is 12).
 * Unicode encodes every decimal digit set as ten consecutive code points
 * starting at zero, so a digit's value is its distance from the start of its
 * run, modulo ten. BigInt, because Python integers do not overflow.
 */
export function pyInt(digits: string): bigint {
  let ascii = "";
  for (const ch of digits) {
    let cp = ch.codePointAt(0)!;
    let start = cp;
    while (start > 0 && ND.test(String.fromCodePoint(start - 1))) start--;
    cp = (cp - start) % 10;
    ascii += String(cp);
  }
  return BigInt(ascii);
}

/** `re.findall` for a pattern without groups (`pattern` must be global). */
export function findAll(pattern: RegExp, text: string): string[] {
  return Array.from(text.matchAll(pattern), (m) => m[0]);
}

export function setEquals<T>(a: ReadonlySet<T> | undefined, b: ReadonlySet<T> | undefined): boolean {
  if (a === undefined || b === undefined) return a === b;
  if (a.size !== b.size) return false;
  for (const x of a) if (!b.has(x)) return false;
  return true;
}
