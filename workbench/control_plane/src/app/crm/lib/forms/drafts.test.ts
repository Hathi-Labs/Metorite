import { afterEach, describe, expect, it, vi } from "vitest";

import { createFormsStub, OWNERS, PIPELINES, LEAD_PIPELINES, TARGETS, seedForms } from "./__fixtures__/formsStub";
import {
  clashesOf, draftBody, draftChanges, keepsDraft, MAIL_CLEARS, partsOfKeys, restoredWords, sameValue, savedWords, shownForm,
  updateBody, updateNotes, versionModel, versionWords, whatChanges, whenWords, withoutKeys,
} from "./drafts";
import { modelOf, type FormModel } from "./editorState";
import { followRead, keepEdits, landAnswer, takeRead } from "./followServer";
import { createFormsApi } from "./formsApi";
import { clashKeys, FORM_ERROR_WORDS, formsErrorMessage } from "./formsErrors";
import { draftOn } from "./formsFlag";
import { mailView, UPDATE_FIRST_NOTE } from "./mailModel";
import { PENDING_STAYS, publishWords } from "./publishWords";
import type { Form, FormsLists } from "./types";

const lists: FormsLists = { pipelines: PIPELINES, leadPipelines: LEAD_PIPELINES, owners: OWNERS, targets: TARGETS };
const live = (): Form => ({ ...seedForms()[0], routing: null });
const waits = (pending: Form["pending"]): Form => ({ ...live(), pending, pending_by: OWNERS[0].email, pending_at: "2026-12-11T08:35:00Z" });
const edit = (patch: Partial<FormModel>): FormModel => ({ ...modelOf(live()), ...patch });
const said = (patch: Partial<FormModel>) => whatChanges(modelOf(live()), edit(patch), lists);

afterEach(() => vi.unstubAllGlobals());

describe("the draft of a live form", () => {
  it("waits for Update on a live and a paused form only, with the flag on", () => {
    for (const status of ["live", "paused"] as const) expect([keepsDraft({ status }, true), keepsDraft({ status }, false)]).toEqual([true, false]);
    for (const status of ["draft", "closed"] as const) expect(keepsDraft({ status }, true)).toBe(false);
    expect(keepsDraft(null, true)).toBe(false);
    expect([draftOn({ form_draft: true } as never), draftOn({ forms: true } as never), draftOn(null)]).toEqual([true, false, false]);
  });
  it("shows over the live values, and a form with none is itself", () => {
    expect(shownForm(waits({ name: "New" })).name).toBe("New");
    const plain = live();
    expect(shownForm(plain)).toBe(plain);
    expect(shownForm(waits({ name: "New" }), false).name).toBe(live().name);
    const closed = { ...waits({ name: "New" }), status: "closed" as const };
    expect(shownForm(closed).name).toBe(live().name);
  });
  it("sends what waits and what changed, and nothing else", () => {
    const form = waits({ name: "New", daily_cap: 9 });
    const base = modelOf(shownForm(form));
    expect(draftBody(form, base, { ...base, privacy_contact: "a@b.co" })).toEqual({ name: "New", daily_cap: 9, privacy_contact: "a@b.co" });
    // An edit of a key that waits takes the place of it.
    expect(draftBody(form, base, { ...base, name: "Newer" })).toEqual({ name: "Newer", daily_cap: 9 });
    expect(draftBody(live(), modelOf(live()), modelOf(live()))).toEqual({});
    expect(withoutKeys({ name: "New", daily_cap: 9 }, ["name"])).toEqual({ daily_cap: 9 });
  });
  it("reads two values as one, whatever the order of the keys", () => {
    expect(sameValue({ a: 1, b: [{ c: 2, d: null }] }, { b: [{ c: 2 }], a: 1 })).toBe(true);
    expect(sameValue([1, 2], [2, 1])).toBe(false);
  });
});

describe("the open editor and a draft that the chat saved", () => {
  const held = () => takeRead(live());
  const read = (): Form => ({ ...waits({ name: "From the chat" }), version: 2 });
  it("shows it, and asks when the member has edits", () => {
    expect(followRead(held(), read())).toBe("take");
    expect(takeRead(read()).model.name).toBe("From the chat");
    const typed = { ...held(), model: edit({ daily_cap: 3 }) };
    expect(followRead(typed, read())).toBe("ask");
    expect(keepEdits(typed, read()).baseline.name).toBe("From the chat");
  });
  it("keeps the draft on screen after a save", () => {
    expect(landAnswer(modelOf(live()), modelOf(live()), read()).model.name).toBe("From the chat");
  });
});

describe("what changes, in plain words", () => {
  it("says nothing for a form with no change", () => {
    expect(said({})).toEqual([]);
    expect(draftChanges(live(), lists)).toEqual([]);
  });
  it("names each question that comes, goes or changes", () => {
    const [a, b, c] = live().fields;
    const now = [{ ...b, label: "Your email", required: false }, { ...a }, { key: "f9", label: "Budget", type: "text" as const, required: false, maps_to: null }];
    const [one] = said({ fields: now });
    expect(one.label).toBe("Questions");
    expect(one.lines).toEqual([
      "Adds “Budget”.",
      `Takes out “${c.label}”.`,
      "“Work email”: the question becomes “Your email”, an answer is not needed.",
      "The order changes.",
    ]);
  });
  it("says the words, the look, the owner, the page after sending and the place", () => {
    const all = said({
      name: "Talk to us",
      design: { headline: "Get a quote", color: "#112233" },
      owner_rule: { kind: "member", email: "dev@example.com" },
      thank_you: { kind: "redirect", url: "https://shop.example/thanks" },
      target: "deal", deal_pipeline_id: "pl-sales", deal_stage_id: "st-new",
      allowed_origins: [], show_marketing_box: false, closes_at: "2031-01-31T23:59:59Z", daily_cap: 20,
    });
    const line = (label: string) => all.find((c) => c.label === label)?.lines.join(" ");
    expect(line("Form name")).toBe("“Website contact form” becomes “Talk to us”.");
    expect(line("Words and look")).toBe("Headline: “Get a quote” is new. The colour of the page changes.");
    expect(line("Owner of new answers")).toBe("New answers go to Dev Menon.");
    expect(line("After the visitor sends it")).toBe("Visitors go to shop.example: https://shop.example/thanks");
    expect(line("Where answers go")).toContain("Sales pipeline, New enquiry");
    expect(line("Websites that may show the form")).toBe("Any website.");
    expect(line("Last day")).toBe("The form takes no answers after 2031-01-31.");
    expect(line("Daily cap")).toBe("500 becomes 20 answers in one day.");
    // One part for the five keys of the place.
    expect(all.filter((c) => c.label === "Where answers go")).toHaveLength(1);
    expect(all.find((c) => c.label === "Where answers go")?.keys).toEqual(["target", "deal_pipeline_id", "deal_stage_id"]);
  });
  it("says the live value beside the change, where the change does not", () => {
    const form = waits({ name: "Mine", owner_rule: { kind: "member", email: "dev@example.com" } });
    const [name, owner] = clashesOf(form, ["name", "owner_rule"], lists);
    expect([name.live, owner.live]).toEqual([undefined, ["New answers go in turn to Asha Rao, Dev Menon."]]);
    expect(clashesOf(form, ["name"], lists)).toHaveLength(1);
    expect(said({ design: { look: "bold", columns: 2, color: "#112233" } })[0].lines).toEqual(["The look, columns and colour of the page change."]);
  });
  it("says the old and the new words of a landing page", () => {
    const page = (parts: object[]) => ({ ...modelOf(live()), landing: { parts } as never });
    const from = page([{ kind: "form", title: "Ask" }, { kind: "points", title: "Why", items: [{ title: "Fast", text: "" }] }, { kind: "picture", id: "p1", alt: "", caption: "" }]);
    const to = page([{ kind: "form", title: "Ask us" }, { kind: "points", title: "Why", items: [{ title: "Fast", text: "In a day" }] }, { kind: "picture", id: "p2", alt: "", caption: "" }]);
    expect(whatChanges(from, to, lists)[0].lines).toEqual(["The form: “Ask” becomes “Ask us”.", "Key points: “In a day” is new.", "A picture: the picture changes."]);
    const many = (w: string) => page([{ kind: "form", title: "" }, { kind: "questions", title: w, items: Array.from({ length: 8 }, (_, n) => ({ question: `${w}${n}`, answer: w })) }]);
    const lines = whatChanges(many("a"), many("b"), lists)[0].lines;
    expect([lines.length, lines.at(-1)]).toEqual([9, "9 more changes of the words."]);
  });
  it("turns no letters around, and names a key of a later server", () => {
    expect(said({ name: "evil‮fdp" })[0].lines[0]).not.toContain("‮");
    expect(partsOfKeys(["fields", "target", "routing", "new_key"])).toEqual(["Questions", "Where answers go", "new key"]);
  });
  it("says that the approval of the mail ends, and that the answers stay", () => {
    const mail = { enabled: true, subject: "Hi", body: "Hello", mailbox_account_id: "mb-1" };
    const approved = { confirmation_mail: mail, confirmation_mail_approval: { approved: true, approved_by: "a", approved_at: "b" } };
    expect(updateNotes({ ...waits({ confirmation_mail: { ...mail, subject: "New" } }), ...approved }, lists)).toEqual([MAIL_CLEARS]);
    expect(updateNotes({ ...waits({ name: "New" }), ...approved }, lists)).toEqual([]);
    expect(updateNotes(waits({ lead_pipeline_id: "lp-fair" }), lists)).toEqual(["The 128 answers you have stay where they are."]);
    expect(updateBody({ ...live(), status: "paused" })).toContain("when you resume it");
  });
});

describe("who and when", () => {
  it("names the member and a day that each reader reads the same way", () => {
    expect(savedWords(waits({ name: "x" }), lists, "UTC")).toBe("Saved by Asha Rao, 11 Dec 2026, 08:35.");
    expect(savedWords(live(), lists)).toBe("");
    expect(whenWords("not a day")).toBe("");
  });
  it("says a version", () => {
    const v = { number: 2, by: OWNERS[0].email, at: "2026-12-11T08:35:00Z", live: true, changed: ["fields", "design"] };
    expect(versionWords(v, lists)).toBe("Updated by Asha Rao. Changed: Questions, Words and look.");
    expect(versionWords({ ...v, by: null, changed: null }, lists)).toBe("What was live before the next update.");
    expect(versionModel(live(), { name: "Old" }).name).toBe("Old");
  });
  it("says what a Go back did", () => {
    expect(restoredWords(waits({ name: "x" }), ["p1", "p2"], ["closes_at"])).toEqual([
      expect.stringContaining("press Update"), "2 pictures of it are gone. Choose them again before you update.", "Its last day is past, so the last day did not come back.",
    ]);
    expect(restoredWords(live(), [], [])[0]).toContain("the same as the live form");
  });
  it("says that a resume leaves the changes", () => {
    expect(publishWords(waits({ name: "x" }))).toContain(PENDING_STAYS);
    expect(publishWords(live())).not.toContain(PENDING_STAYS);
  });
});

describe("the approval of a mail that waits", () => {
  it("says Update first", () => {
    const mail = { enabled: true, subject: "Hi", body: "Hello", mailbox_account_id: "m1" };
    const saved = { ...live(), confirmation_mail: mail, confirmation_mail_approval: null } as Form;
    const view = (waits: boolean) => mailView({ mail, saved, mailboxes: [{ id: "m1", label: "me" }] as never, fields: live().fields, dirty: false, waits, unavailable: false }).approveOff;
    expect([view(false), view(true)]).toEqual([null, UPDATE_FIRST_NOTE]);
  });
});

describe("the calls", () => {
  const start = () => {
    const stub = createFormsStub({ drafts: true });
    vi.stubGlobal("fetch", stub.fetch);
    return { stub, api: createFormsApi() };
  };
  it("saves, updates, lists and goes back, and the live form moves at Update only", async () => {
    const { stub, api } = start();
    const liveName = () => stub.forms.find((f) => f.id === "form-live")!.name;
    let form = await api.savePending("form-live", { name: "New" }, 1);
    expect([form.name, form.pending, liveName()]).toEqual(["Website contact form", { name: "New" }, "Website contact form"]);
    expect((await api.list()).items[0].has_pending).toBe(true);
    form = await api.updateLive("form-live", form.version);
    expect([form.pending, liveName()]).toEqual([null, "New"]);
    const { items } = await api.versions("form-live");
    expect(items.map((v) => [v.number, v.by, v.live])).toEqual([[2, OWNERS[0].email, true], [1, null, false]]);
    expect((await api.version("form-live", 1)).content.name).toBe("Website contact form");
    const back = await api.restore("form-live", 1, form.version);
    expect([back.pending, liveName()]).toEqual([{ name: "Website contact form" }, "New"]);
    form = await api.dropPending("form-live", back.version);
    expect(form.pending).toBeNull();
    expect(stub.calls.some((c) => c.method === "PATCH")).toBe(false);
  });
  it("gives a 404 of a draft its own words", async () => {
    vi.stubGlobal("fetch", createFormsStub().fetch);
    const e = await createFormsApi().savePending("form-live", { name: "x" }, 1).catch((x: unknown) => x);
    expect(formsErrorMessage(e)).toBe(FORM_ERROR_WORDS.drafts_off);
  });
  it("reads the parts of a refusal, and has words for each", async () => {
    const { stub, api } = start();
    const form = await api.savePending("form-live", { name: "New" }, 1);
    Object.assign(stub.forms[0], { name: "Somebody else", version: form.version + 1 });
    const refused = await api.updateLive("form-live", form.version + 1).catch((e: unknown) => e);
    expect(clashKeys(refused)).toEqual(["name"]);
    expect(clashKeys(new Error("x"))).toEqual([]);
    for (const code of ["nothing_pending", "version_gone", "draft_pending", "form_not_live", "live_changed", "unknown_picture"]) expect(FORM_ERROR_WORDS[code]).toBeTruthy();
  });
});
