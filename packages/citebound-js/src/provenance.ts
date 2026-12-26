/**
 * A citation hash anyone can recompute.
 *
 * "This quote is characters 120 to 410 of the file whose SHA-256 is X" is a
 * claim. The hash makes it checkable without trusting the server that made
 * it: `sha256(document_sha256 | char_start | char_end | text)`. The recipe is
 * the Python library's, so a hash made by either one verifies in the other.
 * Offsets count Unicode code points, as Python string indices do.
 */

import { sha256Hex, sha256Text } from "./sha256.js";

export const HASH_RECIPE =
  "sha256(document_sha256 + '|' + char_start + '|' + char_end + '|' + text)";

export function provenanceHash(
  documentSha256: string,
  charStart: number,
  charEnd: number,
  text: string,
): string {
  return sha256Text(`${documentSha256}|${charStart}|${charEnd}|${text}`);
}

/** The checksum of a source file, as the recipe expects it. */
export function documentSha256(data: Uint8Array | string): string {
  return typeof data === "string" ? sha256Text(data) : sha256Hex(data);
}

/**
 * Does this passage's hash match the span it claims? Both sides are hashed
 * again before comparing, so the comparison time says nothing about how much
 * of the expected hash matched.
 */
export function checkProvenance(args: {
  documentSha256: string;
  charStart: number;
  charEnd: number;
  text: string;
  expected: string;
}): boolean {
  const actual = provenanceHash(args.documentSha256, args.charStart, args.charEnd, args.text);
  return sha256Text(actual) === sha256Text(args.expected);
}
