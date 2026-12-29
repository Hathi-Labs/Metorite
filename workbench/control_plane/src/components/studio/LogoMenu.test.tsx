// STU-LOGO (task 5588): the IDE bar logo opens a menu, and the logo write is the gateway's.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { LOGO_FAILED, LOGO_PENDING, LOGO_PENDING_CODE, makeLogo, uploadLogo } from "@/lib/studio/logoApi";
import LogoMenu, { LOGO_BUSY, LOGO_PENDING_LIMIT_MS, logoAsk } from "./LogoMenu";

// The bodies that `routes/studio/logo.py` really sends (PR 4187 review P1-1). The gateway test
// `test_the_credit_words_are_the_words_that_the_menu_test_draws` holds these two sentences equal
// to CREDITS_TEXT and NO_PICTURE of the route.
const CREDITS_TEXT = "Your organization is out of AI credits. Ask an admin of your organization to get more credits.";
const NO_PICTURE = "The logo could not be made now. Try again in a moment.";
const routeRefusal = (status: number, code: string, message: string) =>
  (async () => new Response(JSON.stringify({ detail: { code, message } }), { status })) as unknown as typeof fetch;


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
  it("turns a refusal of the route into its sentence and a network failure into one", async () => {
    expect(await makeLogo(PKG, "", routeRefusal(402, "logo_refused", CREDITS_TEXT))).toEqual({ ok: false, message: CREDITS_TEXT });
    expect(await makeLogo(PKG, "", routeRefusal(400, "logo_refused", NO_PICTURE))).toEqual({ ok: false, message: NO_PICTURE });
    expect(await makeLogo(PKG, "", routeRefusal(502, "logo_unavailable", NO_PICTURE))).toEqual({ ok: false, message: NO_PICTURE });
    const capped = "You made 20 logos in the last 24 hours. Try again tomorrow, or upload an image.";
    expect(await makeLogo(PKG, "", routeRefusal(429, "logo_daily_cap", capped))).toEqual({ ok: false, message: capped });
    // The one 404 body of the route is text, and an answer with no words gets the fallback.
    const gone = (async () => new Response(JSON.stringify({ detail: "Not found" }), { status: 404 })) as unknown as typeof fetch;
    expect(await makeLogo(PKG, "", gone)).toEqual({ ok: false, message: "Not found" });
    const bare = (async () => new Response("{}", { status: 500 })) as unknown as typeof fetch;
    expect(await makeLogo(PKG, "", bare)).toEqual({ ok: false, message: LOGO_FAILED });
    const down = (async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    // Task 6691: the send dropped, so the gateway may still make and bill the logo. Mutation: answer a plain failure -> red.
    expect(await makeLogo(PKG, "", down)).toEqual({ ok: false, pending: true, message: LOGO_PENDING });
  });
  it("refuses an answer with no stamp", async () => {
    const odd = (async () => new Response("{}", { status: 200 })) as unknown as typeof fetch;
    expect((await makeLogo(PKG, "", odd)).ok).toBe(false);
  });
});

describe("a replace asks first (PR 4187 review P1-2)", () => {
  const src = readFileSync(new URL("./LogoMenu.tsx", import.meta.url), "utf8");

  it("asks nothing before a first logo, of either kind", () => {
    expect(logoAsk("make", null)).toBeNull();
    expect(logoAsk("upload", null)).toBeNull();
  });

  it("names the cost of a Regenerate and that it cannot be undone", () => {
    const ask = logoAsk("make", "0123456789ab");
    expect(ask?.body).toContain("one picture from your organization's AI credits");
    expect(ask?.body).toContain("replaces the current one");
    expect(ask?.body).toContain("This cannot be undone.");
  });

  it("says that an upload over a logo replaces it, with no cost", () => {
    const ask = logoAsk("upload", "0123456789ab");
    expect(ask?.body).toContain("replaces the current logo");
    expect(ask?.body).toContain("This cannot be undone.");
    expect(ask?.body).not.toContain("credits");
  });

  // Mutation: let the menu item or the file input call makeLogo or uploadLogo straight -> red.
  it("runs a write only through start, and the dialog confirms with go", () => {
    expect(src).toContain('onSelect: () => start("make", null)');
    expect(src).toContain('if (file) start("upload", file);');
    expect(src).toContain("if (logoAsk(act, stamp)) setAsking({ act, file });");
    expect(src.match(/makeLogo\(pkg\)/g)?.length).toBe(1);
    expect(src.match(/uploadLogo\(pkg, file\)/g)?.length).toBe(1);
    expect(src).toMatch(/<ConfirmDialog[\s\S]*onConfirm=\{\(\) => \{[\s\S]*go\(act, file\);/);
    expect(src).not.toMatch(/window\.confirm|\bconfirm\(/);
  });

  // §12 beat 2: the wait shows the verb with a spinner, not only a dimmed logo.
  it("shows the verb and a spinner while a write runs", () => {
    expect(LOGO_BUSY).toEqual({ make: "Making the logo…", upload: "Uploading the logo…" });
    expect(src).toMatch(/role="status" data-logo-busy[^>]*>\s*<Icon name="Loader2"[^>]*animate-spin/);
    expect(src).toContain("{LOGO_BUSY[busy]}");
  });
});

describe("a logo that is still on its way (PR 4187 re-review)", () => {
  const src = readFileSync(new URL("./LogoMenu.tsx", import.meta.url), "utf8");

  it("reads the logo_pending answer of the BFF as pending, never as a failure", async () => {
    const out = await makeLogo(PKG, "", routeRefusal(504, LOGO_PENDING_CODE, "any text"));
    expect(out).toEqual({ ok: false, pending: true, message: LOGO_PENDING });
    expect(LOGO_PENDING).toBe("Still making the logo. It shows here when it is ready.");
    expect(LOGO_PENDING).not.toContain("could not be made");
  });

  // Mutation: show result.message as a problem for a pending answer -> red.
  it("waits for the draft poll to bring a new stamp, and then for no more than its limit", () => {
    expect(src).toContain("else if (result.pending) setWaiting({ from: before });");
    expect(src).toContain("const pending = waiting !== null && waiting.from === stamp;");
    expect(src).toMatch(/role="status" data-logo-pending[\s\S]*?animate-spin[\s\S]*?\{LOGO_PENDING\}/);
    expect(src).toContain("disabled={busy !== null || pending}");
    // Longer than the gateway bound (750 s) and the abort of the BFF (780 s).
    expect(LOGO_PENDING_LIMIT_MS).toBeGreaterThan(780_000);
  });
});

// Task 6691. Mutation: drop the key on the menu, or the `alive` check -> red.
describe("the logo menu belongs to one app", () => {
  it("is keyed by the app, and silent after it goes", () => {
    const shell = readFileSync(new URL("../../app/studio/build/components/OneShell.tsx", import.meta.url), "utf8");
    expect(shell).toContain("<LogoMenu key={pkg} pkg={pkg}");
    expect(readFileSync(new URL("./LogoMenu.tsx", import.meta.url), "utf8")).toContain("if (!alive.current) return;");
  });
});
