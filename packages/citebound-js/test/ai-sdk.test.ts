/** The middleware's own rules, on hand-written model results. compat/ runs it in the real SDK. */

import { describe, expect, it } from "vitest";

import { verified, type VerifiedOptions } from "../src/ai-sdk.js";

const PASSAGES = [
  "Customers may request a refund within 30 days of purchase.",
  "Refund requests above 500 USD require manager approval.",
];
const DRAFT = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [1].";
const FIXED = "Refunds are open for 30 days [1]. Requests above 500 USD need manager approval [2].";
const INVENTED = "Refunds are open for 90 days [1].";

const text = (t: string) => ({ type: "text", text: t });
const yourTool = { type: "tool-call", toolCallId: "1", toolName: "search", input: "{}" };
const reasoning = { type: "reasoning", text: "Let me think." };

async function generate(content: unknown[], options?: VerifiedOptions) {
  return verified(PASSAGES, options).wrapGenerate({
    doGenerate: async () => ({ content, usage: 1, providerMetadata: { other: { a: 1 } } }),
  });
}

async function stream(parts: Array<Record<string, unknown>>, options?: VerifiedOptions) {
  const source = new ReadableStream({
    start(controller) {
      for (const part of parts) controller.enqueue(part);
      controller.close();
    },
  });
  const result = await verified(PASSAGES, options).wrapStream({
    doStream: async () => ({ stream: source, request: 1 }),
  });
  const out: Array<Record<string, any>> = [];
  for await (const part of result.stream) out.push(part);
  return out;
}

const spoken = (t: string) => [
  { type: "text-start", id: "a" },
  ...t.split(/(?<= )/).map((delta) => ({ type: "text-delta", id: "a", delta })),
  { type: "text-end", id: "a" },
];
const finish = { type: "finish", finishReason: "stop" };
const textOf = (parts: Array<Record<string, any>>) =>
  parts.filter((p) => p.type === "text-delta").map((p) => p.delta).join("");

describe("generate", () => {
  it("replaces the draft and reports the verdict", async () => {
    const r = await generate([reasoning, text(DRAFT)]);
    expect(r.content).toEqual([reasoning, text(FIXED)]);
    expect(r.usage).toBe(1);
    expect(r.providerMetadata.other).toEqual({ a: 1 });
    expect(r.providerMetadata.citebound.repaired_citations).toBe(1);
  });

  it("checks an answer split over several parts as one", async () => {
    const r = await generate([text(DRAFT.slice(0, 20)), text(DRAFT.slice(20))]);
    expect(r.content).toEqual([text(FIXED)]);
  });

  it("refuses an invented figure, and an empty answer", async () => {
    for (const content of [[text(INVENTED)], []]) {
      const r = await generate(content);
      expect(r.providerMetadata.citebound.ok).toBe(false);
      expect(r.content).toHaveLength(1);
      expect(r.content[0].text).not.toContain("90");
    }
  });

  it("drops text beside a call to your tool, and checks text beside the provider's", async () => {
    expect((await generate([text(INVENTED), yourTool])).content).toEqual([yourTool]);
    const search = { ...yourTool, providerExecuted: true };
    expect((await generate([search, text(DRAFT)])).content).toEqual([search, text(FIXED)]);
  });

  it("takes the question, thresholds and async checks", async () => {
    const echo = [text("The 90 day request is outside the 30 days allowed for a refund [1].")];
    expect((await generate(echo)).providerMetadata.citebound.ok).toBe(false);
    const asked = await generate(echo, { question: "Can I get a refund after 90 days?" });
    expect(asked.providerMetadata.citebound.ok).toBe(true);
    const judged = await generate([text(DRAFT)], { checks: [async () => false] });
    expect(judged.providerMetadata.citebound.ok).toBe(false);
  });
});

describe("stream", () => {
  it("sends the checked answer in one piece, before finish", async () => {
    const out = await stream([{ type: "stream-start" }, ...spoken(DRAFT), finish]);
    expect(out.map((p) => p.type)).toEqual([
      "stream-start", "text-start", "text-delta", "text-end", "finish",
    ]);
    expect(textOf(out)).toBe(FIXED);
    expect(out.at(-1)!.providerMetadata.citebound.ok).toBe(true);
  });

  it("never shows a rejected draft", async () => {
    expect(JSON.stringify(textOf(await stream([...spoken(INVENTED), finish])))).not.toContain("90");
  });

  it("shows nothing of a draft that broke off or failed", async () => {
    expect(await stream(spoken(DRAFT))).toEqual([]);
    const error = { type: "error", error: "x" };
    expect(await stream([...spoken(DRAFT), error, finish])).toEqual([error, finish]);
  });

  it("drops text beside a call to your tool", async () => {
    expect(await stream([...spoken(INVENTED), yourTool, finish])).toEqual([yourTool, finish]);
  });
});

describe("stream by sentence", () => {
  const live = { bySentence: true };
  const [first, second] = ["Refunds are open for 30 days [1].", " Requests above 500 USD need manager approval [2]."];
  const deltas = (parts: Array<Record<string, any>>) =>
    parts.filter((p) => p.type === "text-delta").map((p) => p.delta);

  it("sends each sentence once it passed, and the verdict at the end", async () => {
    const out = await stream([{ type: "stream-start" }, ...spoken(DRAFT), finish], live);
    expect(out.map((p) => p.type)).toEqual([
      "stream-start", "text-start", "text-delta", "text-delta", "text-end", "finish",
    ]);
    expect(deltas(out)).toEqual([first, second]);
    expect(out.at(-1)!.providerMetadata.citebound.answer).toBe(FIXED);
  });

  it("sends a sentence before the model has finished", async () => {
    let wrote = 0;
    const parts = [...spoken(DRAFT), finish];
    const source = new ReadableStream(
      { pull: (c) => (wrote < parts.length ? c.enqueue(parts[wrote++]) : c.close()) },
      { highWaterMark: 0 },
    );
    const result = await verified(PASSAGES, live).wrapStream({
      doStream: async () => ({ stream: source }),
    });
    for await (const part of result.stream) if (part.type === "text-delta") break;
    expect(wrote).toBeLessThan(parts.length - 3);
  });

  it("refuses after what was shown, or at once if nothing was", async () => {
    const draft = `${first} They cost 9 EUR [1]. They need 4 forms [2].`;
    const out = await stream([...spoken(draft), finish], live);
    const verdict = out.at(-1)!.providerMetadata.citebound;
    expect(verdict.ok).toBe(false);
    expect(textOf(out)).toBe(`${first}\n\n${verdict.safe_text}`);
    expect(textOf(await stream([...spoken(INVENTED), finish], live))).toBe(verdict.safe_text);
  });

  it("asks an async check once per claim, and shows nothing it rejected", async () => {
    const asked: string[] = [];
    const judge = async (claim: string) => {
      asked.push(claim);
      return !claim.includes("500");
    };
    const out = await stream([...spoken(DRAFT), finish], { ...live, checks: [judge] });
    expect(deltas(out)).toEqual([first]);
    expect(asked.filter((c) => c.includes("30"))).toHaveLength(1);
    expect(out.at(-1)!.providerMetadata.citebound.claims[1].status).toBe("stripped");
  });

  it("ends the text when a call to your tool or an error follows", async () => {
    const error = { type: "error", error: "x" };
    for (const part of [yourTool, error]) {
      const out = await stream([...spoken(DRAFT), part, ...spoken(DRAFT), finish], live);
      expect(out.map((p) => p.type)).toEqual([
        "text-start", "text-delta", "text-end", part.type, "finish",
      ]);
      expect(deltas(out)).toEqual([first]);
      expect(out.at(-1)).toBe(finish);
    }
  });
});

describe("misuse", () => {
  it("rejects structured output before calling the model", async () => {
    const params = { responseFormat: { type: "json" } };
    await expect(verified(PASSAGES).transformParams({ params })).rejects.toThrow("prose answers");
  });

  it("rejects repeated passage ids at once", () => {
    expect(() => verified([{ id: "a", text: "x" }, { id: "a", text: "y" }])).toThrow("duplicate");
  });
});
