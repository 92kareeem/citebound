/**
 * Bind a figure to the unit it is quoted with.
 *
 * A set of numbers cannot tell "3 days" from "3 months": both contribute the
 * token `3`. This module records which units a passage quotes each figure
 * with, so a claim that keeps the figure and swaps the unit stops being
 * supported by that passage.
 *
 * Conservative: a passage is rejected only when it quotes the claim's figure
 * with a *different* unit and never with the claim's own. A figure the
 * passage does not quantify is left to the numeric check. The vocabulary is
 * deliberately small and closed; counting nouns ("100 seats") are left out.
 */

import { scan } from "./numbers.js";
import type { Passage } from "./passages.js";
import { codePointsBack, END } from "./py.js";

// canonical -> the spellings that mean it. Single letters that collide with
// other conventions (m for million or metre, g for gram) are left out. So are
// cups and spoons, which recipes write after fractions ("1 1/2 cups").
const UNIT_GROUPS: ReadonlyArray<readonly [string, readonly string[]]> = [
  ["second", ["second", "seconds", "sec", "secs"]],
  ["minute", ["minute", "minutes", "min", "mins"]],
  ["hour", ["hour", "hours", "hr", "hrs"]],
  ["day", ["day", "days"]],
  ["week", ["week", "weeks"]],
  ["month", ["month", "months"]],
  ["quarter", ["quarter", "quarters"]],
  ["year", ["year", "years"]],
  ["usd", ["usd", "dollar", "dollars", "$"]],
  ["eur", ["eur", "euro", "euros", "€"]],
  // "pounds" is money in "40 pounds sterling" and a mass in "40 pounds of
  // flour", so it stands for both and agrees with either.
  ["gbp", ["gbp", "£", "pound", "pounds"]],
  ["inr", ["inr", "rupee", "rupees", "₹"]],
  ["jpy", ["jpy", "yen"]],
  ["percent", ["percent", "percentage", "pct", "%"]],
  ["byte", ["byte", "bytes"]],
  ["kb", ["kb", "kilobyte", "kilobytes"]],
  ["mb", ["mb", "megabyte", "megabytes"]],
  ["gb", ["gb", "gigabyte", "gigabytes"]],
  ["tb", ["tb", "terabyte", "terabytes"]],
  ["kilogram", ["kg", "kilogram", "kilograms"]],
  ["pound_mass", ["lb", "lbs", "pound", "pounds"]],
  ["ounce", ["oz", "ounce", "ounces"]],
  ["kilometre", ["km", "kilometre", "kilometres", "kilometer", "kilometers"]],
  ["metre", ["metre", "metres", "meter", "meters"]],
  ["centimetre", ["cm", "centimetre", "centimetres", "centimeter", "centimeters"]],
  ["millimetre", ["mm", "millimetre", "millimetres", "millimeter", "millimeters"]],
  ["mile", ["mile", "miles"]],
  ["yard", ["yard", "yards"]],
  ["foot", ["ft", "foot", "feet"]],
  ["inch", ["inch", "inches"]],
  ["litre", ["litre", "litres", "liter", "liters"]],
  ["millilitre", ["ml", "millilitre", "millilitres", "milliliter", "milliliters"]],
  ["gallon", ["gallon", "gallons"]],
];
const NONE: readonly string[] = [];
const ALIASES = new Map<string, readonly string[]>(
  UNIT_GROUPS.flatMap(([, group]) => group).map((spelling) => [
    spelling,
    UNIT_GROUPS.filter(([, group]) => group.includes(spelling)).map(([canonical]) => canonical),
  ]),
);
const CURRENCIES = new Set(["usd", "eur", "gbp", "inr", "jpy"]);
const CURRENCY_SYMBOLS = new Set(["$", "€", "£", "₹"]);

const SYMBOLS = "%$€£₹";
// Only spaces and tabs are skipped, so a unit never binds across a line
// break. A hyphen may stand for the space, as in "a 19-year-old".
const NEXT = new RegExp(`(?:-|[ \\t]*)([A-Za-z]+|[${SYMBOLS}])`, "uy");
const PREVIOUS = new RegExp(`([A-Za-z]+|[${SYMBOLS}])[ \\t]*${END}`, "u");
// "3 business days" must still bind; two words is enough for the qualifiers
// that occur in practice, and short enough not to reach the next figure.
const LOOKAHEAD = 2;
const BEHIND = 16;

export type Bindings = ReadonlyMap<string, ReadonlySet<string>>;

/** Every figure in `text`, mapped to the units it is quoted with. */
export function figures(text: string): Map<string, Set<string>> {
  const bound = new Map<string, Set<string>>();
  for (const { value, start, end } of scan(text)) {
    // Both ends: "$1,720 per year" is a sum of money AND a rate per year.
    const units = [...unitAfter(text, end), ...currencyBefore(text, start)];
    if (units.length) {
      const set = bound.get(value) ?? new Set<string>();
      for (const u of units) set.add(u);
      bound.set(value, set);
    }
  }
  return bound;
}

/** The first unit within the lookahead, not crossing into another quantity. */
function unitAfter(text: string, position: number): readonly string[] {
  let pos = position;
  for (let k = 0; k < LOOKAHEAD; k++) {
    NEXT.lastIndex = pos;
    const word = NEXT.exec(text);
    if (word === null) return NONE;
    const token = word[1] as string;
    // A currency symbol opens the next amount, as in "aged 55 is $1,720".
    if (CURRENCY_SYMBOLS.has(token)) return NONE;
    const unit = ALIASES.get(token.toLowerCase());
    if (unit !== undefined) return unit;
    pos = NEXT.lastIndex;
  }
  return NONE;
}

/** A currency written in front of its amount, as in "$500" or "USD 500". */
function currencyBefore(text: string, position: number): readonly string[] {
  // Python searches text[pos-16:pos]; 16 code points, not UTF-16 units.
  const window = text.slice(codePointsBack(text, position, BEHIND), position);
  const word = PREVIOUS.exec(window);
  if (word === null) return NONE;
  const units = ALIASES.get((word[1] as string).toLowerCase()) ?? NONE;
  return units.filter((u) => CURRENCIES.has(u));
}

/** Whether the evidence quotes one of the claim's figures with another unit. */
export function conflicts(claim: Bindings, evidence: Bindings): boolean {
  for (const [number, units] of claim) {
    const quoted = evidence.get(number);
    if (!units.size || !quoted?.size) continue; // not quantified: not our call
    let shared = false;
    for (const u of units) if (quoted.has(u)) shared = true;
    if (!shared) return true;
  }
  return false;
}

/** Request-local evidence parsing; no retained document data across calls. */
export class UnitGuard {
  private readonly evidence = new Map<string, Bindings>();

  allows(claim: Bindings, passage: Passage): boolean {
    if (!claim.size) return true; // nothing quantified: never parse for nothing
    let parsed = this.evidence.get(passage.id);
    if (parsed === undefined) {
      parsed = figures(passage.evidence);
      this.evidence.set(passage.id, parsed);
    }
    return !conflicts(claim, parsed);
  }
}
