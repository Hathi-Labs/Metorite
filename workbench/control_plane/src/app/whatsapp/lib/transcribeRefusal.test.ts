import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { transcribeMessage } from "./api";

/** Task 6836. The gateway names why a voice note was not transcribed, and the
 *  next step. The page dropped those words, so the button only came back. */
describe("a refused voice note", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("gives the words of the gateway to the page", async () => {
    vi.stubGlobal("fetch", async () =>
      new Response(JSON.stringify({ detail: "Try again in a few minutes." }), { status: 503 }));
    expect(await transcribeMessage("m1")).toEqual({
      ok: false, data: null, error: "Try again in a few minutes.",
    });
  });

  it("shows them under the button, as an alert, and clears them on the next try", () => {
    const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
    const from = page.indexOf("const doTranscribe");
    const handler = page.slice(from, page.indexOf("return (", from));
    expect(handler).toMatch(/setRefusal\(null\);\s+const res = await transcribeMessage/);
    expect(handler).toMatch(/else setRefusal\(res\.error \?\? /);
    expect(page).toMatch(/\{refusal && \(\s+<p className="[^"]*text-destructive[^"]*" role="alert">\s+\{refusal\}/);
  });
});
