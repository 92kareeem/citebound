/**
 * Citation tags: the shapes models write them in, and one canonical form.
 *
 * Internally every citation is `[chunk:<passage id>]`. Two things feed that:
 *
 * - Tag style (`[chunk:id]`), which models also write as `【chunk:id】`,
 *   `[ chunk: id ]` or with full-width brackets. All are normalised.
 * - Numeric style (`[1]`, `[2, 3]`, `[1][2]`), where the number is the
 *   passage's 1-based position in the context. Converted to tags for
 *   checking and back to numbers for output.
 */

import { D, pyInt, S, strip, W } from "./py.js";

export type CitationStyle = "tag" | "numeric";

/** Global: use with matchAll/replace only. */
export const CITATION_RE = new RegExp(`\\[chunk:([${W}-]+)\\]`, "gu");
const ALT_CITATION_RE = new RegExp(
  `[\\[【［〔][${S}]*chunk[${S}]*:[${S}]*([${W}-]+)[${S}]*[\\]】］〕]`,
  "gu",
);
// "[1]", "[1, 2]", "[1][2]", "【3】": digits and separators only, so a bracketed
// word in ordinary prose ("[sic]") is never read as a citation.
const NUMERIC_GROUP_RE = new RegExp(
  `[\\[【［][${S}]*([${D}]+(?:[${S}]*[,;][${S}]*[${D}]+)*)[${S}]*[\\]】］]`,
  "gu",
);
const NUMBER_SEPARATOR_RE = new RegExp(`[${S}]*[,;][${S}]*`, "u");

/** Rewrite every recognised tag-style citation to the canonical `[chunk:id]`. */
export function normalizeCitations(text: string): string {
  return text.replace(ALT_CITATION_RE, (_m, id: string) => `[chunk:${id}]`);
}

/**
 * `[1, 3]` -> `[chunk:<ids[0]>] [chunk:<ids[2]>]`.
 *
 * A number with no passage behind it (`[9]` when five were retrieved) is kept
 * as a tag naming a passage that does not exist, so the gate treats it like
 * any other fabricated citation rather than silently dropping it.
 */
export function numericToTags(text: string, ids: readonly string[]): string {
  return text.replace(NUMERIC_GROUP_RE, (_m, group: string) =>
    group
      .split(NUMBER_SEPARATOR_RE)
      .map((n) => {
        const i = pyInt(n);
        return i >= 1n && i <= BigInt(ids.length)
          ? `[chunk:${ids[Number(i) - 1]}]`
          : `[chunk:missing-${i}]`;
      })
      .join(" "),
  );
}

/** `[chunk:<ids[2]>]` -> `[3]`. Adjacent tags become `[1][3]`. */
export function tagsToNumeric(text: string, ids: readonly string[]): string {
  const position = new Map(ids.map((pid, i) => [pid, i + 1] as const));
  const out = text.replace(CITATION_RE, (_m, id: string) => {
    const n = position.get(id);
    return n === undefined ? "" : `[${n}]`;
  });
  return out.replace(new RegExp(`\\][${S}]+\\[`, "gu"), "][");
}

/** The prose alone, for display surfaces that render citations separately. */
export function stripCitations(text: string): string {
  let out = normalizeCitations(text).replace(CITATION_RE, "");
  out = out.replace(new RegExp(`[${S}]+([,.;:!?])`, "gu"), "$1");
  return strip(out.replace(/[ \t]{2,}/g, " "));
}
