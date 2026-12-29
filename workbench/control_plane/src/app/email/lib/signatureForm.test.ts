// WS-17 SG-3b: the signature form. The fields that the profile fills, the body
// of each save, the order of the two saves, the states of §23.3.9, and the
// window of a company with the form off.
import { readFileSync } from "node:fs";

import { describe, expect, it, vi } from "vitest";

import {
  LAYOUTS, canLink, cardSignature, cleanFields, customBody, customReply, firstView, galleryFields,
  layoutBody,
  openSignature, prefill, previewDocument, profileLinks, profilePhone, saveAsHtml, saveError,
  shownAccent, shows, startFields, startReply, withSignatureOf,
  type SignatureFields, type SignatureProfile, type SignatureSettings,
} from "./signatureForm";
import { saveSignature, type SignatureSave } from "./signatureSave";
import type { AssistantSettings } from "./types";

const PROFILE: SignatureProfile = {
  person: {
    name: "Ravi Kumar Singh", preferred_name: "Ravi Kumar", title: "Head of Sales",
    phone: "+91 98450 12345",
    links: { linkedin: "https://linkedin.com/in/ravi", github: "", website: "example.com" },
  },
  sessionName: "R Kumar", mailbox: "ravi@example.com", company: "Contoso",
};
const NO_ROW: SignatureSettings = {
  account_id: "acc-1", mode: "custom", layout: null, fields: {}, reply_mode: "full",
};
const LAYOUT_ROW: SignatureSettings = {
  account_id: "acc-1", mode: "template", layout: "classic",
  fields: { name: "Ravi Kumar", title: "Lead" }, reply_mode: "short",
};
const settings = (signature: string, more: Partial<AssistantSettings> = {}) =>
  ({ account_id: "acc-1", signature, ...more }) as AssistantSettings;
const refused = (message: string, status: number) => Object.assign(new Error(message), { status });

describe("the first fields come from the profile (§23.3.1)", () => {
  it("fills the name, the title, the company and the links", () => {
    expect(prefill(PROFILE)).toEqual({
      name: "Ravi Kumar", title: "Head of Sales", company: "Contoso",
      links: [
        { label: "LinkedIn", url: "https://linkedin.com/in/ravi" },
        { label: "Website", url: "example.com" },
      ],
    });
  });

  it("leaves the phone, the mobile and the email out, and offers the phone (SG-Q3)", () => {
    const first = prefill(PROFILE);
    for (const key of ["phone", "mobile", "email"]) expect(first).not.toHaveProperty(key);
    expect(profilePhone(PROFILE)).toBe("+91 98450 12345");
    expect(profilePhone({ ...PROFILE, person: null })).toBe("");
  });

  it("takes the name from people, then the session, then the mailbox", () => {
    const person = { ...PROFILE.person, preferred_name: null };
    expect(prefill({ ...PROFILE, person }).name).toBe("Ravi Kumar Singh");
    expect(prefill({ ...PROFILE, person: null })).toEqual({ name: "R Kumar", company: "Contoso" });
    expect(prefill({ mailbox: "ravi@example.com" })).toEqual({ name: "ravi@example.com" });
  });

  it("takes four links at most, and no value that is not a web address", () => {
    const links = { a: "a.com", b: "ravi", c: "http://c.com", d: "d.com", e: "e.com", f: "f.com", g: "g.com" };
    expect(profileLinks(links).map((l) => l.url)).toEqual(["a.com", "d.com", "e.com", "f.com"]);
    expect(profileLinks(null)).toEqual([]);
  });

  it("opens with the saved fields when there are some", () => {
    expect(startFields(LAYOUT_ROW, PROFILE)).toEqual(LAYOUT_ROW.fields);
    expect(startFields(NO_ROW, PROFILE)).toEqual(prefill(PROFILE));
  });
});

describe("a link address reads as the renderer reads it", () => {
  it.each([
    ["https://example.com/a?b=1", true], ["example.com/about", true], ["HTTPS://example.com", true],
    ["http://example.com", false], ["javascript:alert(1)", false], ["ravi", false],
    ["https://", false], ["example.com/a b", false],
  ])("%s gives %s", (url, ok) => expect(canLink(url)).toBe(ok));
});

describe("the states (§23.3.9)", () => {
  it("shows the gallery to a member with no signature", () => {
    expect(firstView(NO_ROW, settings(""))).toBe("gallery");
    expect(firstView(NO_ROW, settings("  \n"))).toBe("gallery");
  });
  it("shows the saved layout, also when an old free signature is in the store", () => {
    expect(firstView(LAYOUT_ROW, settings(""))).toBe("saved");
    expect(firstView(LAYOUT_ROW, settings("<p>Old</p>"))).toBe("saved");
  });
  it("shows the editor to a member with a signature of their own", () => {
    expect(firstView(NO_ROW, settings("<p>Ravi</p>"))).toBe("html");
  });
  it("draws five layouts, and each one draws the name", () => {
    expect(LAYOUTS.map((l) => l.id)).toEqual(["classic", "stacked", "minimal", "photo", "compact"]);
    for (const l of LAYOUTS) expect(shows(l.id, "name")).toBe(true);
    expect(shows("minimal", "logo")).toBe(false);
    expect(shows("compact", "website")).toBe(false);
    // One line draws Mobile when Phone is empty, so the form offers it.
    expect(shows("compact", "mobile")).toBe(true);
  });
});

describe("the reply choice (SG-Q2)", () => {
  it("starts a new signature with Short", () => {
    expect(startReply(NO_ROW, settings(""))).toBe("short");
  });
  it("keeps what an existing mailbox has", () => {
    expect(startReply(NO_ROW, settings("<p>Ravi</p>"))).toBe("full");
    expect(startReply({ ...LAYOUT_ROW, reply_mode: "none" }, settings(""))).toBe("none");
    // A layout signature that went back to an empty free one is not new.
    expect(startReply({ ...NO_ROW, layout: "photo" }, settings(""))).toBe("full");
  });
  it("gives a free signature Full for Short, because it has no short form", () => {
    expect([customReply("short"), customReply("full"), customReply("none")]).toEqual(["full", "full", "none"]);
  });
});

describe("the body of a layout save", () => {
  it("trims each value, drops each empty one and holds the caps", () => {
    const fields: SignatureFields = {
      name: "  Ravi   Kumar ", title: "", company: "C".repeat(140), email: " ", accent: undefined,
      links: [{ label: " Site ", url: " example.com " }, { label: "Empty", url: "" }], logo: null,
    };
    expect(layoutBody("acc-1", "classic", fields, "short")).toEqual({
      account_id: "acc-1", mode: "template", layout: "classic", reply_mode: "short",
      fields: { name: "Ravi Kumar", company: "C".repeat(100), links: [{ label: "Site", url: "example.com" }] },
    });
  });
  it("sends no key that the form does not know", () => {
    expect(cleanFields({ name: "A", other: 1 } as unknown as SignatureFields)).toEqual({ name: "A" });
  });
});

describe('"Edit as HTML" saves the HTML first, and only then sets custom', () => {
  const saved = { ok: true, settings: settings("<p>New</p>") } as SignatureSave & { ok: true };
  const body = customBody(LAYOUT_ROW, { layout: "classic", fields: LAYOUT_ROW.fields, reply: "short" });

  it("keeps the layout and the fields in the custom row", () => {
    expect(body).toEqual({ ...LAYOUT_ROW, mode: "custom" });
  });

  it("runs the two saves in that order", async () => {
    const order: string[] = [];
    const result = await saveAsHtml("<p>New</p>", body, "template", {
      saveHtml: async (html) => { order.push(`html ${html}`); return saved; },
      saveSignatureSettings: async (b) => { order.push(`mode ${b.mode}`); return { ...LAYOUT_ROW, ...b }; },
    });
    expect(order).toEqual(["html <p>New</p>", "mode custom"]);
    expect(result).toMatchObject({ ok: true, row: { mode: "custom", layout: "classic" } });
  });

  it("does not touch the mode when the HTML is refused", async () => {
    const mode = vi.fn();
    const result = await saveAsHtml("<p>New</p>", body, "template", {
      saveHtml: async () => ({ ok: false, error: "This image is a WebP file. Upload it again as a PNG." }),
      saveSignatureSettings: mode,
    });
    expect(mode).not.toHaveBeenCalled();
    expect(result).toEqual({
      ok: false, html: null, error: "This image is a WebP file. Upload it again as a PNG.",
    });
  });

  it("says that the mail does not use the text when only the second save fails", async () => {
    const result = await saveAsHtml("<p>New</p>", body, "template", {
      saveHtml: async () => saved,
      saveSignatureSettings: async () => { throw refused("Another save ran at the same time. Try again.", 409); },
    });
    expect(result).toEqual({
      ok: false, html: saved,
      error: "Your text is saved, but your mail does not use it yet. Another save ran at the same time. Try again.",
    });
  });

  it("does not say that the mail waits, when the mailbox uses its own text already", async () => {
    const reply = customBody(NO_ROW, { layout: null, fields: {}, reply: "none" });
    const fail = (e: unknown) => saveAsHtml("<p>New</p>", reply, "custom", {
      saveHtml: async () => saved, saveSignatureSettings: async () => { throw e; },
    });
    expect(await fail(refused("Gateway error 500", 500))).toMatchObject({
      ok: false, error: "Your text is saved, but your choice for replies is not. Try again.",
    });
    expect(await fail(refused("Account not found", 404))).toMatchObject({
      error: expect.stringMatching(/^Your text is saved, .* is not\. Only a person .* Ask the owner of the mailbox\.$/),
    });
  });

  it("names the next step when a member may only send from the mailbox", async () => {
    const saveHtml = (html: string) => saveSignature(settings("<p>Old</p>"), html, async () => {
      throw refused("Account not found", 404);
    });
    const result = await saveAsHtml("<p>New</p>", null, "custom", { saveHtml, saveSignatureSettings: vi.fn() });
    expect(result).toMatchObject({ ok: false, html: null, error: expect.stringMatching(/Ask the owner of the mailbox\.$/) });
    expect(result).not.toMatchObject({ error: expect.stringContaining("Account not found") });
  });

  it("makes one save, as before, for a free signature that keeps its reply choice", async () => {
    expect(customBody(NO_ROW, { layout: null, fields: {}, reply: "full" })).toBeNull();
    // A new mailbox starts at Short for a layout. For a free text that is Full.
    expect(customBody(NO_ROW, { layout: null, fields: {}, reply: "short" })).toBeNull();
    const mode = vi.fn();
    await saveAsHtml("<p>New</p>", null, "custom", { saveHtml: async () => saved, saveSignatureSettings: mode });
    expect(mode).not.toHaveBeenCalled();
  });

  it("writes the row when a free signature changes its reply choice", () => {
    expect(customBody(NO_ROW, { layout: null, fields: {}, reply: "none" })).toEqual({
      ...NO_ROW, reply_mode: "none",
    });
  });
});

describe("the first read", () => {
  it("asks for one thing, and shows the window of before, with the form off", async () => {
    const getMyProfile = vi.fn();
    const getSignatureSettings = vi.fn(async () => { throw refused("Not Found", 404); });
    expect(await openSignature("acc-1", { getSignatureSettings, getMyProfile })).toEqual({ kind: "off" });
    expect(getSignatureSettings).toHaveBeenCalledTimes(1);
    expect(getMyProfile).not.toHaveBeenCalled();
  });

  it("does not read another failure as the form off", async () => {
    const open = await openSignature("acc-1", {
      getSignatureSettings: async () => { throw refused("Gateway error 502", 502); },
      getMyProfile: vi.fn(),
    });
    expect(open).toEqual({ kind: "failed", error: "Your signature did not load. Try again." });
  });

  it("opens with no profile when the profile does not load", async () => {
    const open = await openSignature("acc-1", {
      getSignatureSettings: async () => NO_ROW,
      getMyProfile: async () => { throw refused("Gateway error 500", 500); },
    });
    expect(open).toEqual({ kind: "ready", row: NO_ROW, person: null });
  });
});

describe("the words of a refused save name the next step", () => {
  it.each([
    [refused("Account not found", 404), /Ask the owner of the mailbox\.$/],
    [refused("The logo address does not use https. Upload the picture with the image button, then save again.", 422), /save again\.$/],
    [refused("Gateway error 500", 500), /Try again\.$/],
    [new TypeError("Failed to fetch"), /again/i],
  ])("%s", (e, words) => expect(saveError(e)).toMatch(words));
});

describe("the settings card", () => {
  it("shows a layout signature, which is not in the settings row", () => {
    expect(cardSignature(settings("", { signature_text: "Ravi Kumar", signature_texts_held: ["Ravi Kumar"] }))).toBe("Ravi Kumar");
    expect(cardSignature(settings("<p>Old</p>", {
      signature_text: "Ravi Kumar", signature_texts_held: ["Ravi Kumar", "Ravi", "Old"],
    }))).toBe("Ravi Kumar");
  });
  it("shows what it showed before, for one signature of the member's own and for none", () => {
    expect(cardSignature(settings("<p>Ravi</p>", { signature_text: "Ravi", signature_texts_held: ["Ravi"] }))).toBe("<p>Ravi</p>");
    expect(cardSignature(settings("<p>Ravi</p>"))).toBe("<p>Ravi</p>");
    expect(cardSignature(settings("", { signature_text: "", signature_texts_held: [] }))).toBe("");
  });
});

describe("the refresh after a save", () => {
  it("changes the signature only, so a late answer keeps a newer setting", () => {
    const now = settings("<p>Old</p>", { draft_replies: true, about: "new" });
    const read = settings("<p>New</p>", { draft_replies: false, about: "old", signature_text: "New", signature_texts_held: ["New"] });
    expect(withSignatureOf(now, read)).toMatchObject({
      draft_replies: true, about: "new", signature: "<p>New</p>", signature_text: "New", signature_texts_held: ["New"],
    });
  });
  it("changes nothing for another mailbox", () => {
    const now = settings("<p>Mine</p>");
    expect(withSignatureOf(now, { ...settings("<p>B</p>"), account_id: "acc-2" })).toBe(now);
  });
});

describe("the preview frame", () => {
  it("forbids each script and loads https pictures only", () => {
    for (const look of ["light", "dark", "phone"] as const) {
      const doc = previewDocument("<table></table>", look);
      expect(doc).toContain("default-src 'none'; img-src https: data:; style-src 'unsafe-inline'");
      expect(doc).toContain("<table></table>");
      expect(doc.includes("invert(1)")).toBe(look === "dark");
    }
  });
  it("draws a box for a missing picture in the gallery, and asks nobody for it", () => {
    const fields: SignatureFields = { name: "Ravi Kumar" };
    const { logo } = galleryFields("classic", fields);
    // The shape that `signature_render.hosted_image_src` asks for.
    expect(logo?.url).toMatch(/^https:\/\/[^/]+\/email\/signature-image\/[0-9a-f-]{36}\/[A-Za-z0-9_-]{43}\.png$/);
    expect(galleryFields("photo", fields)).toHaveProperty("photo");
    expect(galleryFields("minimal", fields)).toEqual(fields);
    const own = { url: "https://api.example.com/logo.png", width: 10, height: 10 };
    expect(galleryFields("classic", { ...fields, logo: own }).logo).toBe(own);
    expect(previewDocument(`<img src="${logo?.url}">`, "light")).not.toContain("sample.invalid");
  });
  it("reads the colour that the server gave the name", () => {
    expect(shownAccent('<div style="color:#5f6368;font-weight:bold">Ravi</div>')).toBe("#5f6368");
    expect(shownAccent("")).toBeNull();
  });
});

describe("the window is wired to the rules", () => {
  const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");
  const tab = read("../components/automation/ai-settings/SettingsTab.tsx");
  const setup = read("../components/SignatureSetup.tsx");
  const form = read("../components/SignatureForm.tsx");

  it("gives a company with the form off the dialog of before", () => {
    expect(tab).toMatch(/classic=\{\s*<SignatureDialog\s+settings=\{s\}\s+onSave=\{persistSignature\}/);
    expect(setup).toContain('if (open?.kind === "off") return <>{classic}</>;');
  });
  it("saves HTML through the one order, and has one editor", () => {
    expect(setup).toMatch(/await runSave\(accountId, saveAsHtml\(\s*sent, customBody\(row,/);
    expect(setup.match(/<SignatureEditor\b/g)).toHaveLength(1);
    expect(form).not.toMatch(/useEditor\(|contentEditable/);
  });
  it("sends the grey box of the gallery to no save", () => {
    expect(setup).not.toContain("galleryFields");
  });
  it("gives the frame no script", () => {
    expect(form).toContain('sandbox="allow-same-origin"');
    expect(form.replace(/\/\*[\s\S]*?\*\//g, "")).not.toContain("allow-scripts");
  });
  it("never writes to the profile", () => {
    expect(setup + form).not.toMatch(/PATCH|peopleApi|\/people\//);
  });
});
