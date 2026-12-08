// STU-LOGO (task 5588): the IDE bar logo opens a menu, and the logo write is the gateway's.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { makeLogo, uploadLogo } from "@/lib/studio/logoApi";
import LogoMenu from "./LogoMenu";


const PKG = "6f1f7a3e-2b0f-4f43-a3a5-0d3f8f6f9c11";

describe("LogoMenu", () => {
  it("draws one named control that opens a menu, and a hidden file input", () => {
    const out = renderToStaticMarkup(createElement(LogoMenu, { pkg: PKG, name: "Support desk", stamp: null, onChanged: () => {} }));
    expect(out).toContain('aria-label="Logo of Support desk"');
    expect(out).toContain('aria-haspopup="menu"');
    expect(out).toContain('aria-expanded="false"');
    expect(out).toMatch(/<input[^>]*type="file"[^>]*class="hidden"|<input[^>]*class="hidden"[^>]*type="file"/);
  });
  it("shows the logo of the stamp in the control", () => {
    const out = renderToStaticMarkup(createElement(LogoMenu, { pkg: PKG, name: "Support desk", stamp: "0123456789ab", onChanged: () => {} }));
    expect(out).toContain("<img");
  });
});

describe("the logo writes", () => {
  it("POSTs the hint as JSON and reads the stamp", async () => {
    const seen: { url: string; init: RequestInit }[] = [];
    const fetchImpl = (async (url: string, init: RequestInit) => {
      seen.push({ url, init });
      return new Response(JSON.stringify({ logo: "0123456789ab", manifest_hash: "h" }), { status: 200 });
    }) as unknown as typeof fetch;
    const out = await makeLogo(PKG, "a basket", fetchImpl);
    expect(out).toEqual({ ok: true, stamp: "0123456789ab", manifestHash: "h" });
    expect(seen[0].url).toBe(`/api/studio/packages/${PKG}/logo`);
    expect(seen[0].init.method).toBe("POST");
    expect(seen[0].init.body).toBe('{"hint":"a basket"}');
  });
  it("PUTs the bytes of an upload", async () => {
    let init: RequestInit | undefined;
    const fetchImpl = (async (_u: string, i: RequestInit) => {
      init = i;
      return new Response(JSON.stringify({ logo: "0123456789ab" }), { status: 200 });
    }) as unknown as typeof fetch;
    const file = new Blob([new Uint8Array([1, 2, 3])]);
    expect((await uploadLogo(PKG, file, fetchImpl)).ok).toBe(true);
    expect(init?.method).toBe("PUT");
    expect(init?.body).toBe(file);
  });
  it("turns a refusal into its sentence and a network failure into one", async () => {
    const refused = (async () => new Response(JSON.stringify({ detail: { message: "Out of credits." } }), { status: 402 })) as unknown as typeof fetch;
    expect(await makeLogo(PKG, "", refused)).toEqual({ ok: false, message: "Out of credits." });
    const down = (async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    const out = await makeLogo(PKG, "", down);
    expect(out.ok).toBe(false);
  });
  it("refuses an answer with no stamp", async () => {
    const odd = (async () => new Response("{}", { status: 200 })) as unknown as typeof fetch;
    expect((await makeLogo(PKG, "", odd)).ok).toBe(false);
  });
});
