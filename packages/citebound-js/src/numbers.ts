/**
 * Reading figures, however they are written.
 *
 * "4.0" and "4", "sixty" and "60", "5:00 pm" and "17:00" are the same
 * quantity. Both the numeric check and the unit guard read figures through
 * this module, so a figure one of them recognises can never be invisible to
 * the other. A port of numbers.py; see there for the reasoning.
 */

import { D, W } from "./py.js";

const DIGITS = new RegExp(`[${D}][${D},]*(?:\\.[${D}]+)?`, "gu");
// "4.0" is "4", but "3.10" is not "3.1", and the "2.0" inside "2.0.1" is not
// a figure of its own.
const ZERO_FRACTION = /\.0+$/;
const ATTACHED = new RegExp(`\\.[${D}]`, "uy");
// The 19 in "COVID-19" is part of a name, not a figure.
const COVID_19 = /[Cc][Oo][Vv][Ii][Dd]-19(?![0-9]|[.,][0-9])/uy;
const COVID = "COVID-".length;

const UNITS =
  "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(
    " ",
  );
const TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split(" ");
const SMALL = new Map<string, number>([
  ...UNITS.map((w, i) => [w, i] as const),
  ...TENS.map((w, i) => [w, 10 * (i + 2)] as const),
]);
const SCALES = new Map([
  ["thousand", 1_000],
  ["million", 1_000_000],
  ["billion", 1_000_000_000],
]);
const STARTS = [...SMALL.keys()].join("|");
const CONTINUES = [...SMALL.keys(), "hundred", ...SCALES.keys()].join("|");
// A run of number words, always opening with one that is a figure by itself:
// "hundreds of" and "a million" state no exact amount.
const WORD_RUN = new RegExp(
  `(?<![${W}])(?:${STARTS})(?:(?:[ \\t]+and[ \\t]+|[ \\t]+|-)(?:${CONTINUES}))*(?![${W}])`,
  "gu",
);
const HALF = new RegExp(`(?:[ \\t]+|-)and(?:[ \\t]+|-)a(?:[ \\t]+|-)half(?![${W}])`, "uy");
const COUNTS = new Set(["0", "1", "2", "3"]);

// "5 pm", "5:30 p.m.", "17:00" and the "17:0" that JSON opening hours use.
const CLOCK = new RegExp(
  `(?<![${W}:.,])([0-9]{1,2})(?::([0-9]{1,2}))?(?:[ \\t]?([AaPp])\\.?[Mm])?(?![${W}:])`,
  "gu",
);

export interface Figure {
  readonly value: string;
  readonly start: number;
  readonly end: number;
  readonly spelled: boolean;
}

/** A figure a claim states, and every reading of it that evidence may give. */
export interface Need {
  readonly value: string;
  readonly accepted: readonly string[];
}

/** Every figure in `text`, digits first and then the spelled-out ones. */
export function scan(text: string): Figure[] {
  const out: Figure[] = [];
  for (const match of text.matchAll(DIGITS)) {
    const start = match.index;
    COVID_19.lastIndex = Math.max(0, start - COVID);
    if (COVID_19.test(text)) continue;
    const end = start + match[0].length;
    let value = match[0].replaceAll(",", "");
    ATTACHED.lastIndex = end;
    if (text[start - 1] !== "." && !ATTACHED.test(text)) value = value.replace(ZERO_FRACTION, "");
    out.push({ value, start, end, spelled: false });
  }
  // ASCII only, and without changing length, so offsets still fit the original.
  const lowered = text.replace(/[A-Z]+/g, (s) => s.toLowerCase());
  for (const run of lowered.matchAll(WORD_RUN)) {
    const found = readRun(run[0], run.index);
    const last = found.pop() as Figure; // a run opens with a figure, so there is one
    out.push(...found);
    HALF.lastIndex = last.end;
    const half = HALF.exec(lowered);
    if (half !== null && Number(last.value) < 100) {
      out.push({ ...last, value: `${last.value}.5`, end: HALF.lastIndex });
    } else {
      out.push(last);
    }
  }
  return out;
}

/** Read "two hundred and five" as one figure and "twenty, thirty" as two. */
function readRun(run: string, offset: number): Figure[] {
  const out: Figure[] = [];
  let total = 0;
  let group = 0;
  let first = -1; // offsets of the figure being read; -1 when there is none
  let last = -1;
  let room = 0; // the next word must be below `room`, a scale below `scale`
  let scale = 0;
  let joined = false;
  const finish = () => {
    if (first >= 0) out.push({ value: String(total + group), start: first, end: last, spelled: true });
  };
  for (const match of run.matchAll(/[a-z]+/g)) {
    const word = match[0];
    if (word === "and") {
      joined = true;
      continue;
    }
    const small = SMALL.get(word);
    const bigger = SCALES.get(word);
    if (first >= 0 && small !== undefined && small > 0 && small < room && (!joined || room !== 10)) {
      group += small;
      room = small >= 20 ? 10 : 0;
    } else if (first >= 0 && word === "hundred" && !joined && group > 0 && group < 10) {
      group *= 100;
      room = 100;
    } else if (first >= 0 && !joined && group > 0 && bigger !== undefined && bigger < scale) {
      scale = bigger;
      total += group * scale;
      group = 0;
      room = 100;
    } else {
      finish();
      first = -1;
      if (small !== undefined) {
        total = 0;
        group = small;
        first = offset + match.index;
        room = small >= 20 ? 10 : 0;
        scale = 10 ** 12;
      }
    }
    last = offset + match.index + word.length;
    joined = false;
  }
  finish();
  return out;
}

/** Times of day as [start, end, "@HH:MM"], on the 24-hour clock. */
function clockTimes(text: string): Array<readonly [number, number, string]> {
  const out: Array<readonly [number, number, string]> = [];
  for (const match of text.matchAll(CLOCK)) {
    let hour = Number(match[1]);
    const minute = Number(match[2] ?? 0);
    const half = (match[3] ?? "").toLowerCase();
    if ((match[2] === undefined && !half) || minute > 59 || hour > 23) continue;
    if (half) {
      if (hour < 1 || hour > 12) continue;
      hour = (hour % 12) + (half === "p" ? 12 : 0);
    }
    const pad = (n: number) => String(n).padStart(2, "0");
    out.push([match.index, match.index + match[0].length, `@${pad(hour)}:${pad(minute)}`]);
  }
  return out;
}

/** Every reading of every figure in a piece of evidence. */
export function stated(text: string): Set<string> {
  return new Set([...scan(text).map((f) => f.value), ...clockTimes(text).map((t) => t[2])]);
}

/**
 * The figures a claim states, each of which its evidence must contain.
 *
 * `measured` holds the figures the claim gives a unit. A small number written
 * as a word is only required with one: "two days" is a figure, but "the two
 * women" counts people the passage may simply name.
 */
export function needed(text: string, measured: { has(value: string): boolean }): Need[] {
  const times = clockTimes(text);
  const out = new Map<string, Need>();
  for (const f of scan(text)) {
    if (f.spelled && COUNTS.has(f.value) && !measured.has(f.value)) continue;
    const time = times.filter(([start, end]) => start <= f.start && f.end <= end).map((t) => t[2]);
    const accepted = [f.value, ...time];
    out.set(accepted.join(" "), { value: f.value, accepted }); // the same need counts once
  }
  return [...out.values()];
}

/** The needs that none of `evidence` meets. */
export function missing(needs: readonly Need[], ...evidence: ReadonlySet<string>[]): Need[] {
  return needs.filter((n) => !n.accepted.some((v) => evidence.some((e) => e.has(v))));
}
