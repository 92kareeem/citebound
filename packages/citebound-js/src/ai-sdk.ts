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

import { type Verdict, type VerdictDict, verifyAsync, type VerifyAsyncOptions } from "./grounding.js";
import { Passage, type PassageInit, withIds } from "./passages.js";
import { VerifiedStreamAsync } from "./streaming.js";

export interface VerifiedOptions extends Omit<VerifyAsyncOptions, "citationStyle"> {
  /** What the user asked. Figures in it may be repeated in the answer. */
  question?: string;
  /**
   * Stream each sentence as soon as it has passed, not the whole answer once
   * checked. An answer that turns out to be mostly unsupported is then refused
   * after the sentences already shown.
   */
  bySentence?: boolean;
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

const TEXT_STREAM = new Set(["text-start", "text-delta", "text-end"]);

/** The model is waiting for your tool's result, so this is not the answer yet. */
const callsYourTool = (part: Part): boolean => part.type === "tool-call" && !part.providerExecuted;

const metadata = (verdict: Verdict): { citebound: VerdictDict } => ({ citebound: verdict.toDict() });

/**
 * Middleware that replaces the model's text with `verdict.safeText()`.
 *
 * `passages` are what the model was shown, in the order it was told to cite
 * them as `[1]`, `[2]`. The verdict is in `providerMetadata.citebound`. An
 * answer without citations is refused.
 *
 * A streamed answer arrives in one piece, once checked, unless `bySentence` is
 * set. Text the model writes alongside a call to one of your tools is dropped,
 * since it cannot be checked as an answer. (With `bySentence`, sentences that
 * passed before the call are already shown.) Reasoning, tool calls and sources
 * pass through unchecked.
 */
export function verified(
  passages: ReadonlyArray<string | Passage | PassageInit>,
  options: VerifiedOptions = {},
): VerifiedMiddleware {
  const { question = "", bySentence = false, ...given } = options;
  const verifyOptions = { ...given, citationStyle: "numeric" } as const;
  const evidence = withIds(passages.map((p) => (typeof p === "string" ? { text: p } : p)));

  const check = (draft: string) => verifyAsync(draft, evidence, question, verifyOptions);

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
      const verdict = await check(draft);
      return {
        ...result,
        content: [...rest, { type: "text", text: verdict.safeText() }],
        providerMetadata: { ...result.providerMetadata, ...metadata(verdict) },
      };
    },

    async wrapStream({ doStream }) {
      const result = await doStream();
      const live = bySentence ? new VerifiedStreamAsync(evidence, question, verifyOptions) : null;
      const id = "citebound";
      let draft = "";
      let isAnswer = true;
      let isOpen = false;
      const say = (delta: string, controller: TransformStreamDefaultController<unknown>) => {
        if (!isOpen) controller.enqueue({ type: "text-start", id });
        isOpen = true;
        controller.enqueue({ type: "text-delta", id, delta });
      };
      const gate = new TransformStream<Part, unknown>({
        async transform(part, controller) {
          if (TEXT_STREAM.has(part.type)) {
            const delta = part.delta ?? "";
            draft += delta;
            const passed = isAnswer && (await live?.feed(delta));
            if (passed) say(passed, controller);
            return;
          }
          if (callsYourTool(part) || part.type === "error") isAnswer = false;
          if (part.type !== "finish" || !isAnswer) {
            if (isOpen && !isAnswer) {
              controller.enqueue({ type: "text-end", id });
              isOpen = false;
            }
            controller.enqueue(part);
            return;
          }
          // Only now is the draft complete. A stream that breaks off before
          // this point never shows anything that was not checked.
          const last = await live?.finish();
          const verdict = live ? live.verdict : await check(draft);
          const text = last ?? verdict.safeText();
          if (text) say(text, controller);
          controller.enqueue({ type: "text-end", id });
          controller.enqueue({
            ...part,
            providerMetadata: { ...part.providerMetadata, ...metadata(verdict) },
          });
        },
      });
      return { ...result, stream: result.stream.pipeThrough(gate) };
    },
  };
}
