// What a publish shows before a form goes live (CRM-M10 WF-6a, task 5905).
//
// Mutations: a publish that does not ask for a form with a redirect, a confirm
// that leaves out the address, the owner or the privacy contact, and a publish
// that names no version of its confirm.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { OWNERS, seedForms } from "./__fixtures__/formsStub";
import { LIVE_WORDS, publishAsks, publishWords } from "./publishWords";
import type { Form } from "./types";

const base = seedForms().find((f) => f.id === "form-draft")!;
const form = (patch: Partial<Form> = {}): Form => ({ ...base, privacy_contact: null, ...patch });
const to = (url: string): Partial<Form> => ({ thank_you: { kind: "redirect", url } });

describe("the confirm of a publish", () => {
  it("names the owner, and the privacy contact only when the form has one", () => {
    expect(publishWords(form())).toBe(`${LIVE_WORDS}\n\nNew records go to ${OWNERS[0].email}.`);
    const turn = { kind: "round_robin" as const, emails: ["a@shop.example", "b@shop.example"] };
    expect(publishWords(form({ owner_rule: turn, privacy_contact: "eve@evil.example" }))).toBe(
      `${LIVE_WORDS}\n\nNew records go to a@shop.example, b@shop.example.\nPrivacy requests go to eve@evil.example.`,
    );
  });
  it("says that a landing page goes live, and asks each time", () => {
    // WF-4 (task 5900): the chat sends a long page here, because its card cannot show it whole.
    const page = form({ landing: { parts: [{ kind: "form" }, { kind: "text", text: "Hi" }] } });
    expect(publishWords(page)).toContain("This is a landing page with 2 parts. Read it in the preview first.");
    expect(publishWords(form({ landing: null }))).not.toContain("landing");
    expect([publishAsks(page, true), publishAsks(form({ landing: null }), true), publishAsks(form(), true)]).toEqual([true, false, false]);
  });
  it("names the owner that a rule gives the answers of one choice to", () => {
    const rule = { pipeline_id: "p", stage_id: null };
    const routing = { field_key: "need", rules: [
      { ...rule, choice: "Printer", owner_rule: null },
      { ...rule, choice: "Parts", owner_rule: { kind: "member" as const, email: "tara@shop.example" } },
    ] };
    expect(publishWords(form({ routing }))).toBe(
      `${LIVE_WORDS}\n\nNew records go to ${OWNERS[0].email}.\nThe answer “Parts” goes to tara@shop.example.`,
    );
  });
  it("shows the host of a redirect alone on its line, then the whole address", () => {
    const lines = publishWords(form(to("https://shop.example.evil.test/thanks?x=1"))).split("\n");
    const at = lines.indexOf("After they send it, visitors go to:");
    expect(at).toBeGreaterThan(0);
    expect(lines.slice(at + 1, at + 3)).toEqual(["shop.example.evil.test", "https://shop.example.evil.test/thanks?x=1"]);
  });
  it("shows no character that can hide or turn the words", () => {
    const marks = "\u202A\u202B\u202C\u202D\u202E\u2066\u2067\u2068\u2069\u200B\u200C\u200D\u2060\uFEFF\u200E\u200F";
    for (const mark of marks) {
      const out = publishWords(form({
        ...to(`https://shop.example/${mark}x`), privacy_contact: `a${mark}@b.example`,
        owner_rule: { kind: "member", email: `c${mark}@b.example` },
      }));
      expect(out, mark.codePointAt(0)?.toString(16)).not.toContain(mark);
      expect(out).toContain("https://shop.example/%");
    }
    // A host of other letters reads as its code, and an address that no browser reads says so.
    expect(publishWords(form(to("https://\u0430pple.example/")))).toContain("\nxn--");
    expect(publishWords(form(to("https://\n evil")))).toContain("A page that cannot be read");
  });
  it("asks the first time, and each time that visitors leave for another page", () => {
    expect(publishAsks(form(), false)).toBe(true);
    expect(publishAsks(form(), true)).toBe(false);
    expect(publishAsks(form(to("https://a.example")), true)).toBe(true);
    expect(publishAsks(form({ ...to("https://a.example"), status: "paused" }), true)).toBe(true);
  });
  it("is what the editor and the list show, and each publish sends the version that they showed", () => {
    const read = (name: string) =>
      readFileSync(new URL(`../../components/forms/${name}`, import.meta.url), "utf8").replace(/\s+/g, " ");
    const editor = read("FormEditor.tsx");
    const list = read("FormsSection.tsx");
    expect(editor).toContain("if (publishAsks(saved, liveAcked())) setAsking({ publish: saved });");
    expect(editor.match(/onStatus\("publish"[^)]*\)/g)).toEqual([
      'onStatus("publish", saved.version)', 'onStatus("publish", ready.version)', 'onStatus("publish", asked.version)',
    ]);
    expect(editor).toContain("body={asked ? publishWords(asked, landingOn) : \"\"}");
    expect(list).toContain('if (action === "publish") return void askPublish(row);');
    expect(list).toContain("body={asking?.kind === \"publish\" ? publishWords(asking.form, landing) : \"\"}");
    expect(list).toContain('ask.kind === "publish" ? ask.form.version : 0');
    expect(list.match(/api\.publish\([^)]*\)/g)).toEqual(["api.publish(id, version)"]);
  });
});
