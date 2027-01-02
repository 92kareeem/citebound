/**
 * `citebound/ai-sdk` in a real Vercel AI SDK, as a user would install both.
 *
 *     npm install ai@7 zod typescript @types/node <citebound tarball>
 *     tsc --noEmit ... && node compat/ai-sdk.ts      # AI SDK 5, 6 and 7 in CI
 *
 * Type-checking it shows the middleware is assignable to the SDK's own type.
 */

import assert from "node:assert/strict";

import { generateText, stepCountIs, streamText, tool, wrapLanguageModel } from "ai";
import * as mocks from "ai/test";
import { verified, type VerifiedOptions } from "citebound/ai-sdk";
import { z } from "zod";

const PASSAGES = [
  "Customers may request a refund within 30 days of purchase.",
  "Refund requests above 500 USD require manager approval.",
];
const DRAFT = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [1].";
const FIXED = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [2].";
const INVENTED = "Refunds are open for 90 days [1].";

// Each SDK version names its mock model and shapes its results differently.
const sdk = mocks as any;
const V2 = !sdk.MockLanguageModelV3 && !sdk.MockLanguageModelV4;
const MockModel = sdk.MockLanguageModelV4 ?? sdk.MockLanguageModelV3 ?? sdk.MockLanguageModelV2;
const reason = (r: string) => (V2 ? r : { unified: r, raw: r });
const usage = V2
  ? { inputTokens: 1, outputTokens: 1, totalTokens: 2 }
  : { inputTokens: { total: 1 }, outputTokens: { total: 1 } };

type Draft = string | { callsTool: true; saying: string };
const model = (...drafts: Draft[]) => wrapped(drafts);
function wrapped(drafts: Draft[], options: VerifiedOptions = {}) {
  let turn = 0;
  const next = () => {
    const d = drafts[turn++]!;
    return typeof d === "string" ? { text: d, call: false } : { text: d.saying, call: true };
  };
  const call = { type: "tool-call", toolCallId: "1", toolName: "lookup", input: "{}" };
  return wrapLanguageModel({
    model: new MockModel({
      doGenerate: async () => {
        const { text, call: calls } = next();
        return {
          content: [{ type: "text", text }, ...(calls ? [call] : [])],
          finishReason: reason(calls ? "tool-calls" : "stop"),
          usage,
          warnings: [],
        };
      },
      doStream: async () => {
        const { text, call: calls } = next();
        return {
          stream: sdk.simulateReadableStream({
            chunks: [
              { type: "stream-start", warnings: [] },
              { type: "text-start", id: "1" },
              ...text.split(/(?<= )/).map((delta) => ({ type: "text-delta", id: "1", delta })),
              { type: "text-end", id: "1" },
              ...(calls ? [call] : []),
              { type: "finish", finishReason: reason(calls ? "tool-calls" : "stop"), usage },
            ],
          }),
        };
      },
    }),
    middleware: verified(PASSAGES, { question: "How do refunds work?", ...options }),
  });
}

const verdictOf = (r: { providerMetadata: unknown }) => (r.providerMetadata as any).citebound;

const good = await generateText({ model: model(DRAFT), prompt: "q" });
assert.equal(good.text, FIXED);
assert.equal(verdictOf(good).repaired_citations, 1);

const bad = await generateText({ model: model(INVENTED), prompt: "q" });
assert.ok(!bad.text.includes("90"));
assert.equal(verdictOf(bad).ok, false);

const streamed = streamText({ model: model(DRAFT), prompt: "q" });
const chunks: string[] = [];
for await (const chunk of streamed.textStream) chunks.push(chunk);
assert.equal(chunks.join(""), FIXED);
assert.equal(verdictOf({ providerMetadata: await streamed.providerMetadata }).ok, true);

const live = streamText({ model: wrapped([DRAFT], { bySentence: true }), prompt: "q" });
const sentences: string[] = [];
for await (const chunk of live.textStream) sentences.push(chunk);
assert.equal(sentences.length, 2);
assert.equal(sentences.join(""), FIXED);
assert.equal(await live.text, FIXED);
assert.equal(verdictOf({ providerMetadata: await live.providerMetadata }).ok, true);

const tools = {
  lookup: tool({ description: "d", inputSchema: z.object({}), execute: async () => "ok" }),
};
const agent = await generateText({
  model: model({ callsTool: true, saying: INVENTED }, DRAFT),
  prompt: "q",
  tools,
  stopWhen: stepCountIs(3),
});
assert.equal(agent.steps.length, 2);
assert.equal(agent.steps[0]!.text, "");
assert.equal(agent.text, FIXED);

// The sentence that passed before the tool call stays, and the text is well formed.
const liveAgent = streamText({
  model: wrapped([{ callsTool: true, saying: DRAFT }, DRAFT], { bySentence: true }),
  prompt: "q",
  tools,
  stopWhen: stepCountIs(3),
});
await liveAgent.consumeStream();
assert.equal((await liveAgent.steps).length, 2);
assert.equal((await liveAgent.steps)[0]!.text, "Refunds are open for 30 days [1].");
assert.equal(await liveAgent.text, FIXED);

console.log("ai-sdk compatibility ok");
