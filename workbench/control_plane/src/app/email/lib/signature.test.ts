/**
 * WS-17 SG-5b part 2 (`email_app_master_plan.md` §23.3.6): the server signs a
 * reply by its kind, so a composer must know each form of the signature. Else
 * a pop-out of a compact draft gets the full form under it, and the mail
 * carries two.
 *
 * Mutations caught: `openingBody` knows the form of new mail only, or signs a
 * kept body; `heldSignature` takes the first form and not the longest; the
 * pane or the store does not name a kept body.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getAssistantSettings: vi.fn() }));
vi.mock("./api", () => api);

import { swapSignature } from "./mailbox";
import {
  appendSignature, getSignatureForms, getSignatureText, heldSignature, NO_FORMS,
  openingBody, stripSignature, type SignatureForms,
} from "./signature";

const FULL = "Asha Rao\nSales Lead\nContoso\n+91 98450 12345";
const SHORT = "Asha Rao · Sales Lead · Contoso · +91 98450 12345";
const forms = (reply: string): SignatureForms => ({ new: FULL, reply, forward: reply });
const MODES: [string, SignatureForms, string][] = [
  ["full", forms(FULL), FULL], ["short", forms(SHORT), SHORT], ["none", forms(""), ""],
];
const signed = (form: string) => (form ? `Hi Ravi.\n\n${form}` : "Hi Ravi.");

describe("the read of the forms", () => {
  beforeEach(() => api.getAssistantSettings.mockReset());

  it("takes the three texts from one cached call", async () => {
    api.getAssistantSettings.mockResolvedValue({
      signature: "", signature_text: FULL, signature_text_reply: SHORT, signature_text_forward: "",
    });
    expect(await getSignatureForms("a-three")).toEqual({ new: FULL, reply: SHORT, forward: "" });
    expect(await getSignatureText("a-three")).toBe(FULL);
    expect(api.getAssistantSettings).toHaveBeenCalledTimes(1);
  });

  it("reads one text for each kind from an older gateway", async () => {
    api.getAssistantSettings.mockResolvedValue({ signature: "", signature_text: FULL });
    expect(await getSignatureForms("a-old")).toEqual({ new: FULL, reply: FULL, forward: FULL });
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
    const both = { new: "Asha Rao\nasha@example.com", reply: "Asha Rao", forward: "Asha Rao" };
    expect(heldSignature(`Hi.\n\n${both.new}`, both)).toBe(both.new);
    expect(stripSignature(`Hi.\n\n${both.new}`, both)).toBe("Hi.");
    // The order of the three kinds does not count.
    const turned = { new: both.reply, reply: both.new, forward: both.new };
    expect(heldSignature(`Hi.\n\n${both.new}`, turned)).toBe(both.new);
  });

  it.each(MODES)("counts a body with only its signature as no text, in %s", (_m, f, held) => {
    for (const form of [FULL, held]) expect(stripSignature(form, f).trim()).toBe("");
    expect(stripSignature(signed(held), f)).toBe("Hi Ravi.");
  });

  it("swaps the compact form for the form of new mail when the From changes", () => {
    const body = signed(SHORT);
    expect(swapSignature(body, heldSignature(body, forms(SHORT)), "-- Asha, Home"))
      .toBe("Hi Ravi.\n\n-- Asha, Home");
  });
});

describe("the text that the composer opens with", () => {
  it.each(MODES)("keeps a stored reply as it is, in %s", (_m, f, held) => {
    expect(openingBody(signed(held), f, true)).toBe(signed(held));
  });

  it.each(MODES)("gives a fresh reply with a form no second one, in %s", (_m, f) => {
    expect(openingBody(signed(FULL), f, false)).toBe(signed(FULL));
    expect(openingBody(signed(SHORT), forms(SHORT), false)).toBe(signed(SHORT));
  });

  it.each(MODES)("seeds a fresh mail with the full form, in %s", (_m, f) => {
    expect(openingBody("", f, false)).toBe(FULL);
  });

  it("opens as before the kinds for a mailbox with one form", () => {
    for (const sig of [FULL, ""]) {
      const one = { new: sig, reply: sig, forward: sig };
      for (const body of ["", "\n\n", "Hi.", "Hi.  \n", signed(FULL), FULL, signed(SHORT)]) {
        for (const kept of [true, false]) {
          expect(openingBody(body, one, kept)).toBe(appendSignature(body, sig));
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
    expect(detail).toContain("keptBody: draftIdRef.current !== null,");
    expect(read("lib/emailStore.ts")).toMatch(/replyToBody: main,[\s\S]{0,80}keptBody: true,/);
    expect(read("page.tsx")).toContain("keptBody={composeDefaults?.keptBody}");
  });

  it("swaps the form that the body holds on a change of From", () => {
    for (const src of [compose, detail]) {
      expect(src).toContain("swapSignature(prev, heldSignature(prev, oldForms), newForms.new)");
    }
  });
});
