/**
 * Check a Vercel AI SDK model's answer before your code sees it.
 *
 *     import { wrapLanguageModel } from "ai";
 *     import { verified } from "citebound/ai-sdk";
 *
 *     const model = wrapLanguageModel({
 *       model: anyModel,
 *       middleware: verified(passages, { question }),
 *     });
 *
 * Use the wrapped model with `generateText` or `streamText`. Written against
 * the shape of AI SDK 5, 6 and 7 middleware, so this package imports none of them.
 */

import { type VerifyAsyncOptions, type VerdictDict, verifyAsync } from "./grounding.js";
import { Passage, type PassageInit, withIds } from "./passages.js";

export interface VerifiedOptions extends Omit<VerifyAsyncOptions, "citationStyle"> {
  /** What the user asked. Figures in it may be repeated in the answer. */
  question?: string;
}

/**
 * Assignable to `LanguageModelMiddleware` in every supported SDK version. Each
 * version names its own, so the parts that differ are left as `any`.
 */
export interface VerifiedMiddleware {
  specificationVersion: any;
  transformParams(options: any): Promise<any>;
  wrapGenerate(options: any): Promise<any>;
  wrapStream(options: any): Promise<any>;
}

interface Part {
  type: string;
  text?: string;
  delta?: string;
  providerExecuted?: boolean;
  providerMetadata?: Record<string, unknown>;
}

interface Checked {
  text: string;
  providerMetadata: { citebound: VerdictDict };
}

const TEXT_STREAM = new Set(["text-start", "text-delta", "text-end"]);

/** The model is waiting for your tool's result, so this is not the answer yet. */
const callsYourTool = (part: Part): boolean => part.type === "tool-call" && !part.providerExecuted;

/**
 * Middleware that replaces the model's text with `verdict.safeText()`.
 *
 * `passages` are what the model was shown, in the order it was told to cite
 * them as `[1]`, `[2]`. The verdict is in `providerMetadata.citebound`. An
 * answer without citations is refused.
 *
 * A streamed answer arrives in one piece, once checked. Text the model writes
 * alongside a call to one of your tools is dropped, since it cannot be checked
 * as an answer. Reasoning, tool calls and sources pass through unchecked.
 */
export function verified(
  passages: ReadonlyArray<string | Passage | PassageInit>,
  options: VerifiedOptions = {},
): VerifiedMiddleware {
  const { question = "", ...verifyOptions } = options;
  const evidence = withIds(passages.map((p) => (typeof p === "string" ? { text: p } : p)));

  async function check(draft: string): Promise<Checked> {
    const verdict = await verifyAsync(draft, evidence, question, {
      ...verifyOptions,
      citationStyle: "numeric",
    });
    return { text: verdict.safeText(), providerMetadata: { citebound: verdict.toDict() } };
  }

  return {
    specificationVersion: "v4",

    async transformParams({ params }) {
      if (params.responseFormat?.type === "json") {
        throw new TypeError("citebound checks prose answers, not structured output");
      }
      return params;
    },

    async wrapGenerate({ doGenerate }) {
      const result = await doGenerate();
      const content: Part[] = result.content;
      const rest = content.filter((part) => part.type !== "text");
      if (content.some(callsYourTool)) return { ...result, content: rest };

      const draft = content.map((part) => (part.type === "text" ? part.text : "")).join("");
      const { text, providerMetadata } = await check(draft);
      return {
        ...result,
        content: [...rest, { type: "text", text }],
        providerMetadata: { ...result.providerMetadata, ...providerMetadata },
      };
    },

    async wrapStream({ doStream }) {
      const result = await doStream();
      let draft = "";
      let isAnswer = true;
      const gate = new TransformStream<Part, unknown>({
        async transform(part, controller) {
          if (TEXT_STREAM.has(part.type)) {
            draft += part.delta ?? "";
            return;
          }
          if (callsYourTool(part) || part.type === "error") isAnswer = false;
          if (part.type !== "finish" || !isAnswer) {
            controller.enqueue(part);
            return;
          }
          // Only now is the draft complete. A stream that breaks off before
          // this point never shows any of it.
          const { text, providerMetadata } = await check(draft);
          const id = "citebound";
          controller.enqueue({ type: "text-start", id });
          controller.enqueue({ type: "text-delta", id, delta: text });
          controller.enqueue({ type: "text-end", id });
          controller.enqueue({
            ...part,
            providerMetadata: { ...part.providerMetadata, ...providerMetadata },
          });
        },
      });
      return { ...result, stream: result.stream.pipeThrough(gate) };
    },
  };
}
