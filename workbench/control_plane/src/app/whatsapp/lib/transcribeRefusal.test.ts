import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { transcribeMessage } from "./api";
import { NOT_TRANSCRIBED, transcribeRefusal } from "./transcribeRefusal";

/** Task 6836. The gateway names why a voice note was not transcribed, and the
 *  next step. The page dropped those words, so the button only came back. */
describe("a refused voice note", () => {
  afterEach(() => vi.unstubAllGlobals());

  const answer = async (make: () => Response) => {
    vi.stubGlobal("fetch", async () => make());
    const res = await transcribeMessage("m1");
    expect(res.ok).toBe(false);
    return transcribeRefusal(res.error);
  };

  it("shows the words of the gateway", async () => {
    const detail = "Try again in a few minutes. If this continues, ask an admin.";
    expect(await answer(() => new Response(JSON.stringify({ detail }), { status: 503 }))).toBe(detail);
  });

  it.each([
    ["an empty body", () => new Response("{}", { status: 500 })],
    ["a page of a proxy", () => new Response("<html>", { status: 502 })],
    ["a proxy with no gateway", () => new Response('{"detail":"gateway unreachable"}', { status: 502 })],
    ["no answer", () => { throw new Error("down"); }],
  ])("shows a sentence and no technical word for %s", async (_name, make) => {
    expect(await answer(make as () => Response)).toBe(NOT_TRANSCRIBED);
  });

  it("shows them under the button, as an alert, and clears them on the next try", () => {
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    const from = page.indexOf("const doTranscribe");
    const handler = page.slice(from, page.indexOf("return (", from));
    expect(handler).toMatch(/setRefusal\(null\);\s+const res = await transcribeMessage/);
    expect(handler).toContain("else setRefusal(transcribeRefusal(res.error));");
    expect(page).toMatch(/\{refusal && \(\s+<p className="[^"]*text-destructive[^"]*" role="alert">\s+\{refusal\}/);
  });
});
