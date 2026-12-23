/**
 * WS-17 SG-5b part 2 (`email_app_master_plan.md` §23.3.6): the server signs a
 * reply by its kind, so a composer must know each form of the signature. Else
 * a pop-out of a compact draft gets the full form under it, and the mail
 * carries two.
 *
 * Mutations caught: `openingBody` knows the form of new mail only, or signs a
 * kept body; `heldSignature` takes the first form and not the longest; the
 * read drops `signature_texts_held`, or a fresh read trusts the cache;
 * `moveSignature` signs no reply of `none`; the pane or the store does not
 * name a kept body, or the pane names a forward as one.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getAssistantSettings: vi.fn() }));
vi.mock("./api", () => api);

import {
  appendSignature, getSignatureForms, getSignatureText, heldSignature, moveSignature,
  NO_FORMS, openingBody, stripSignature, type SignatureForms,
} from "./signature";

const FULL = "Asha Rao\nSales Lead\nContoso\n+91 98450 12345";
const SHORT = "Asha Rao · Sales Lead · Contoso · +91 98450 12345";
const forms = (reply: string): SignatureForms => ({ new: FULL, reply, forward: reply, held: [FULL, SHORT] });
/** A mailbox with no layout: one form in every mode. */
const one = (sig: string): SignatureForms =>
  ({ new: sig, reply: sig, forward: sig, held: sig ? [sig] : [] });
const MODES: [string, SignatureForms, string][] = [
  ["full", forms(FULL), FULL], ["short", forms(SHORT), SHORT], ["none", forms(""), ""],
];
const signed = (form: string) => (form ? `Hi Ravi.\n\n${form}` : "Hi Ravi.");

describe("the read of the forms", () => {
  beforeEach(() => api.getAssistantSettings.mockReset());

  it("takes the three texts from one cached call", async () => {
    api.getAssistantSettings.mockResolvedValue({
      signature: "", signature_text: FULL, signature_text_reply: FULL, signature_text_forward: "",
      signature_texts_held: [FULL, SHORT],
    });
    expect(await getSignatureForms("a-three"))
      .toEqual({ new: FULL, reply: FULL, forward: "", held: [FULL, SHORT] });
    expect(await getSignatureText("a-three")).toBe(FULL);
    expect(api.getAssistantSettings).toHaveBeenCalledTimes(1);
  });

  it("reads one text for each kind from an older gateway", async () => {
    api.getAssistantSettings.mockResolvedValue({ signature: "", signature_text: FULL });
    expect(await getSignatureForms("a-old")).toEqual(one(FULL));
  });

  it("knows the reply form of a gateway with no list", async () => {
    api.getAssistantSettings.mockResolvedValue({
      signature: "", signature_text: FULL, signature_text_reply: SHORT, signature_text_forward: SHORT,
    });
    expect((await getSignatureForms("a-mid")).held).toEqual([FULL, SHORT]);
  });

  it("reads again for a stored draft, and renews the cache", async () => {
    api.getAssistantSettings.mockResolvedValueOnce({ signature: "", signature_text: "Old" });
    await getSignatureForms("a-fresh");
    api.getAssistantSettings.mockResolvedValueOnce({ signature: "", signature_text: FULL });
    expect((await getSignatureForms("a-fresh", true)).new).toBe(FULL);
    expect((await getSignatureForms("a-fresh")).new).toBe(FULL);
    // A failed fresh read never falls back to the old text.
    api.getAssistantSettings.mockRejectedValueOnce(new Error("down"));
    expect(await getSignatureForms("a-fresh", true)).toEqual(NO_FORMS);
  });

  it("gives no form on a failure, and reads again", async () => {
    api.getAssistantSettings.mockRejectedValueOnce(new Error("down"));
    expect(await getSignatureForms("a-down")).toEqual(NO_FORMS);
    api.getAssistantSettings.mockResolvedValue({ signature: "", signature_text: FULL });
    expect(await getSignatureText("a-down")).toBe(FULL);
  });
});

describe("the form that a body holds", () => {
  it("finds the full and the compact form", () => {
    expect(heldSignature(signed(FULL), forms(SHORT))).toBe(FULL);
    expect(heldSignature(signed(SHORT), forms(SHORT))).toBe(SHORT);
    expect(heldSignature("Hi Ravi.", forms(""))).toBe("");
  });

  it("takes the longest, because the compact text can start the full one", () => {
    const both = {
      new: "Asha Rao\nasha@example.com", reply: "Asha Rao", forward: "Asha Rao",
      held: ["Asha Rao", "Asha Rao\nasha@example.com"],
    };
    expect(heldSignature(`Hi.\n\n${both.new}`, both)).toBe(both.new);
    expect(stripSignature(`Hi.\n\n${both.new}`, both)).toBe("Hi.");
  });

  it.each(MODES)("counts a body with only its signature as no text, in %s", (_m, f, held) => {
    for (const form of [FULL, held]) expect(stripSignature(form, f).trim()).toBe("");
    expect(stripSignature(signed(held), f)).toBe("Hi Ravi.");
  });

});

describe("a change of From makes a reply new mail", () => {
  const home = one("-- Asha, Home");

  it.each(MODES)("gives the form of the new mailbox once, in %s", (_m, f, held) => {
    expect(moveSignature(signed(held), f, home)).toBe(`Hi Ravi.\n\n${home.new}`);
  });

  it("puts it above a quote that the body holds", () => {
    const quote = "On Mon, Ravi wrote:\n> Ok?";
    expect(moveSignature(`Hi Ravi.\n\n${quote}`, forms(""), home))
      .toBe(`Hi Ravi.\n\n${home.new}\n\n${quote}`);
  });

  it("changes nothing in an unsigned text of a mailbox with one form, as before", () => {
    for (const from of [one(FULL), one("")]) {
      expect(moveSignature("Hi Ravi.", from, home)).toBe("Hi Ravi.");
    }
    expect(moveSignature("Hi Ravi.", forms(""), one(""))).toBe("Hi Ravi.");
  });
});

describe("the text that the composer opens with", () => {
  it.each(MODES)("keeps a stored reply as it is, in %s", (_m, f, held) => {
    expect(openingBody(signed(held), f, true)).toBe(signed(held));
  });

  it.each(MODES)("gives a fresh reply with a form no second one, in %s", (_m, f) => {
    expect(openingBody(signed(FULL), f, false)).toBe(signed(FULL));
    expect(openingBody(signed(SHORT), f, false)).toBe(signed(SHORT));
  });

  it("knows a compact draft after the mode changed to full", () => {
    for (const kept of [true, false]) {
      expect(openingBody(signed(SHORT), forms(FULL), kept)).toBe(signed(SHORT));
    }
    // An unsigned stored draft of that mailbox gets its form from the server.
    expect(openingBody("Hi Ravi.", forms(FULL), true)).toBe("Hi Ravi.");
  });

  it.each(MODES)("seeds a fresh mail with the full form, in %s", (_m, f) => {
    expect(openingBody("", f, false)).toBe(FULL);
  });

  it("opens as before the kinds for a mailbox with one form", () => {
    for (const sig of [FULL, ""]) {
      // No body holds the compact form: a mailbox with a layout has two forms.
      for (const body of ["", "\n\n", "Hi.", "Hi.  \n", signed(FULL), FULL]) {
        for (const kept of [true, false]) {
          expect(openingBody(body, one(sig), kept)).toBe(appendSignature(body, sig));
        }
      }
    }
  });
});

describe("the wiring", () => {
  const read = (rel: string) => readFileSync(join(__dirname, "..", rel), "utf-8");
  const compose = read("components/ComposePanel.tsx");
  const detail = read("components/EmailDetail.tsx");

  it("opens the composer through openingBody only", () => {
    expect(compose).toContain("openingBody(prev, forms, Boolean(keptBody))");
    for (const src of [compose, detail, read("components/ConversationView.tsx")]) {
      expect(src).not.toContain("appendSignature(");
    }
  });

  it("names a kept body in the pop-out and in a send that comes back", () => {
    expect(detail).toContain(
      'keptBody: draftIdRef.current !== null && replyMode !== "forward" && sameConversation,');
    expect(read("lib/emailStore.ts")).toMatch(/replyToBody: main,[\s\S]{0,80}keptBody: true,/);
    expect(read("page.tsx")).toContain("keptBody={composeDefaults?.keptBody}");
  });

  it("reads the forms again for a kept body", () => {
    expect(compose).toContain("getSignatureForms(defaultFromId || accountId, Boolean(keptBody))");
  });

  it("moves the signature on a change of From", () => {
    for (const src of [compose, detail]) {
      expect(src).toContain("moveSignature(prev, oldForms, newForms)");
      expect(src).not.toContain("swapSignature(");
    }
  });
});
