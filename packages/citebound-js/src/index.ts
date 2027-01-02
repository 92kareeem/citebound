/**
 * citebound: a deterministic grounding gate for RAG answers.
 *
 *     import { verify, passagesFromTexts } from "citebound";
 *
 *     const passages = passagesFromTexts(["Customers may request a refund within 30 days."]);
 *     const v = verify("Refunds are available for 60 days [1].", passages, "", {
 *       citationStyle: "numeric",
 *     });
 *     v.ok;          // false: the only claim's number is not in the evidence
 *     v.safeText();  // refusal prose generated from the reason code, never the draft
 *
 * No dependencies, no model calls, no network. A port of the Python library
 * with identical verdicts.
 */

export {
  type CitationStyle,
  normalizeCitations,
  numericToTags,
  stripCitations,
  tagsToNumeric,
} from "./citations.js";
export {
  type AsyncCheck,
  type Check,
  type Claim,
  ClaimStatus,
  MAX_STRIPPED_RATIO,
  MIN_LEXICAL_OVERLAP,
  Verdict,
  type VerdictDict,
  verify,
  verifyAsync,
  type VerifyAsyncOptions,
  type VerifyOptions,
} from "./grounding.js";
export { namesInEvidence, unseenNames } from "./names.js";
export {
  fromLangchain,
  fromLlamaindex,
  Passage,
  type PassageInit,
  passagesFromTexts,
} from "./passages.js";
export { checkProvenance, documentSha256, HASH_RECIPE, provenanceHash } from "./provenance.js";
export { type Quote, quotes } from "./quoting.js";
export { isRefusal, REFUSAL_SENTINEL, RefusalReason, refusalText } from "./refusal.js";
export { VerifiedStream, VerifiedStreamAsync } from "./streaming.js";

export const VERSION = "0.3.0";
