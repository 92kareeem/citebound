/**
 * The evidence an answer is checked against.
 *
 * A `Passage` is one retrieved piece of text. Only `text` is required; the
 * rest lets the gate do more: `section` is counted as evidence (a heading
 * like "Item 7.2 > Refunds" grounds both the topic and the figure 7.2), and
 * the span plus document checksum let anyone recompute the provenance hash.
 *
 * The adapters at the bottom build passages from the objects LangChain.js and
 * LlamaIndex.TS hand you. They are duck-typed, so this package imports nothing.
 */

import { pyLen } from "./py.js";
import { provenanceHash } from "./provenance.js";

export interface PassageInit {
  text: string;
  id?: string;
  section?: string;
  /** Filename, URL, title: whatever a reader would recognise. */
  source?: string;
  page?: number | null;
  /** Code point offsets of `text` in its source document. */
  charStart?: number | null;
  charEnd?: number | null;
  /** Checksum of the file the span was cut from. */
  documentSha256?: string;
  provenanceHash?: string;
  metadata?: Record<string, unknown>;
}

export class Passage {
  readonly text: string;
  readonly id: string;
  readonly section: string;
  readonly source: string;
  readonly page: number | null;
  readonly charStart: number | null;
  readonly charEnd: number | null;
  readonly documentSha256: string;
  readonly provenanceHash: string;
  readonly metadata: Record<string, unknown>;

  constructor(init: PassageInit) {
    if (typeof init?.text !== "string") throw new TypeError("a passage needs a string `text`");
    this.text = init.text;
    this.id = init.id ?? "";
    this.section = init.section ?? "";
    this.source = init.source ?? "";
    this.page = init.page ?? null;
    this.charStart = init.charStart ?? null;
    this.charEnd = init.charEnd ?? null;
    this.documentSha256 = init.documentSha256 ?? "";
    this.provenanceHash = init.provenanceHash ?? "";
    this.metadata = { ...(init.metadata ?? {}) };
    Object.freeze(this);
  }

  /** What a claim may be supported by: the section path plus the text. */
  get evidence(): string {
    return this.section ? `${this.section}\n${this.text}` : this.text;
  }

  /** A copy with these fields replaced. */
  with(changes: Partial<PassageInit>): Passage {
    return new Passage({ ...this.toInit(), ...changes });
  }

  /**
   * A copy whose `provenanceHash` is computed from the span. Needs
   * `documentSha256`, `charStart` and `charEnd`; without them there is
   * nothing to prove and the passage is returned unchanged.
   */
  withProvenance(): Passage {
    if (!this.documentSha256 || this.charStart === null || this.charEnd === null) return this;
    return this.with({
      provenanceHash: provenanceHash(this.documentSha256, this.charStart, this.charEnd, this.text),
    });
  }

  private toInit(): PassageInit {
    return {
      text: this.text,
      id: this.id,
      section: this.section,
      source: this.source,
      page: this.page,
      charStart: this.charStart,
      charEnd: this.charEnd,
      documentSha256: this.documentSha256,
      provenanceHash: this.provenanceHash,
      metadata: this.metadata,
    };
  }
}

/**
 * Give every passage without an id a positional one (`p1`, `p2`...).
 *
 * Ids must be unique: two passages with the same id would make a citation
 * ambiguous, and the gate would silently check against the wrong one.
 */
export function withIds(passages: Iterable<Passage | PassageInit>): Passage[] {
  const out: Passage[] = [];
  const seen = new Set<string>();
  let i = 0;
  for (const item of passages) {
    i += 1;
    const p = item instanceof Passage ? item : new Passage(item);
    const pid = p.id || `p${i}`;
    if (seen.has(pid)) throw new RangeError(`duplicate passage id '${pid}'`);
    seen.add(pid);
    out.push(p.id ? p : p.with({ id: pid }));
  }
  return out;
}

/** Passages from plain strings, for the simplest possible call site. */
export function passagesFromTexts(texts: readonly string[], ids?: readonly string[]): Passage[] {
  if (ids !== undefined && ids.length !== texts.length) {
    throw new RangeError("ids and texts must have the same length");
  }
  return withIds(texts.map((text, i) => new Passage({ text, id: ids?.[i] ?? "" })));
}

// ------------------------------------------------------------------ adapters

type Meta = Record<string, unknown>;

function metaOf(obj: unknown): Meta {
  const md = (obj as { metadata?: unknown } | null)?.metadata;
  return md && typeof md === "object" && !Array.isArray(md) ? { ...(md as Meta) } : {};
}

/** Python's `str(x or "")` for the metadata values these adapters read. */
function str(value: unknown): string {
  return value === undefined || value === null || value === false || value === 0 || value === ""
    ? ""
    : String(value);
}

function int(value: unknown): number | null {
  if (typeof value === "number" && Number.isInteger(value)) return value;
  if (typeof value === "string" && /^[0-9]+$/.test(value)) return Number(value);
  return null;
}

/**
 * Passages from LangChain.js `Document` objects (`pageContent` + `metadata`).
 *
 * Recognised metadata keys, all optional: `id`/`chunk_id`, `source`, `page`,
 * `section`, `start_index` (what `addStartIndex` on the text splitters
 * writes), `char_start`/`char_end`, `document_sha256`. LangChain.js PDF
 * loaders put the page under `loc.pageNumber`, which is read as well.
 */
export function fromLangchain(documents: Iterable<unknown>): Passage[] {
  const out: Passage[] = [];
  for (const d of documents) {
    const text = (d as { pageContent?: unknown; page_content?: unknown } | null)?.pageContent ??
      (d as { page_content?: unknown } | null)?.page_content;
    if (typeof text !== "string") {
      throw new TypeError("expected an object with .pageContent (a LangChain Document)");
    }
    const md = metaOf(d);
    const start = int(md.char_start ?? md.start_index);
    let end = int(md.char_end);
    if (start !== null && end === null) end = start + pyLen(text);
    const loc = md.loc as { pageNumber?: unknown } | undefined;
    out.push(
      new Passage({
        text,
        id: str(md.id) || str(md.chunk_id) || str((d as { id?: unknown }).id),
        section: str(md.section),
        source: str(md.source) || str(md.title),
        page: int(md.page) ?? int(loc?.pageNumber),
        charStart: start,
        charEnd: end,
        documentSha256: str(md.document_sha256),
        metadata: md,
      }),
    );
  }
  return withIds(out);
}

/**
 * Passages from LlamaIndex.TS nodes, or the `NodeWithScore` wrappers a
 * retriever returns. Uses `id_`/`nodeId`, `getContent()`, `startCharIdx`,
 * `endCharIdx` and the `file_name`/`page_label` metadata keys.
 */
export function fromLlamaindex(nodes: Iterable<unknown>): Passage[] {
  const out: Passage[] = [];
  for (const n of nodes) {
    const node = ((n as { node?: unknown } | null)?.node ?? n) as Record<string, unknown> | null;
    const getContent = node?.getContent ?? node?.get_content;
    const text =
      typeof getContent === "function" ? (getContent as () => unknown).call(node) : node?.text;
    if (typeof text !== "string") throw new TypeError("expected a LlamaIndex node or NodeWithScore");
    const md = metaOf(node);
    out.push(
      new Passage({
        text,
        id: str(node?.id_) || str(node?.nodeId) || str(node?.node_id),
        section: str(md.section),
        source: str(md.file_name) || str(md.source),
        page: int(md.page_label),
        charStart: int(node?.startCharIdx ?? node?.start_char_idx),
        charEnd: int(node?.endCharIdx ?? node?.end_char_idx),
        documentSha256: str(md.document_sha256),
        metadata: md,
      }),
    );
  }
  return withIds(out);
}
