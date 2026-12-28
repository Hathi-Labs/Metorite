import { afterEach, describe, expect, it, vi } from "vitest";

import { post, refusalOf, succeeded } from "./answer";

afterEach(() => vi.unstubAllGlobals());

describe("post", () => {
  it("keeps the status and the whole body", async () => {
    const asked = vi.fn(async () => new Response('{"detail":"no"}', { status: 409 }));
    vi.stubGlobal("fetch", asked);
    const a = await post("/x", { a: 1 });
    expect(a).toEqual({ status: 409, text: '{"detail":"no"}' });
    expect(asked).toHaveBeenCalledWith("/x", expect.objectContaining({ method: "POST", body: '{"a":1}' }));
    expect(succeeded(a)).toBe(false);
    expect(refusalOf(a)).toContain("no");
  });
  it("🔴 no answer is not a refusal: nobody knows if it was saved", async () => {
    vi.stubGlobal("fetch", async () => { throw new Error("dropped"); });
    const a = await post("/x", {});
    expect(a.status).toBeUndefined();
    expect(succeeded(a)).toBe(false);
    expect(refusalOf(a)).toContain("No answer");
  });
});
