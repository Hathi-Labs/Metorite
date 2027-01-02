/**
 * OI-6a (task 7092): the store of the company details form.
 *
 * The seven rules of `documentDetails.ts`. All the values here are invented.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it, vi } from "vitest";

import { leaveAccount, resetAccountLeft } from "@/lib/accountLeave";

import {
  ACCOUNT_CHANGED,
  CHANGED_BY_OTHER,
  DISCARD_ACCOUNT_CHANGED,
  DISCARD_UNREAD,
  EXPECTED_ORG,
  FIELDS,
  FIX_FIELDS,
  FORM_CLOSED,
  LAYOUTS,
  NOT_A_NUMBER,
  NO_RIGHT,
  SAVE_FAILED,
  SAVE_UNSURE,
  SIGNED_OUT,
  changedLabels,
  cleanDoc,
  createDetailsStore,
  isDirty,
  readSaved,
  sellersOf,
  type DetailsDoc,
  type DetailsStore,
  type Group,
} from "./documentDetails";

const empty = (group: Group) => Object.fromEntries(FIELDS[group].map((f) => [f.name, ""]));

export const doc = (over: Partial<DetailsDoc> = {}): DetailsDoc => ({
  company: { ...empty("company"), legal_name: "Kite & Co. Private Limited" },
  premises: [
    { name: "Pune factory", address: "1 Mill Road", state: "MH", gstin: "27AAPFU0939F1ZV" },
    { name: "Bengaluru office", address: "2 Lake Road", state: "KA", gstin: "29AAPFU0939F1ZR" },
  ],
  payment: empty("payment"),
  defaults: { ...empty("defaults"), currency: "INR", validity_days: 30 },
  format: { layout: "standard", hsn_sac: "show", unit: "show", discount: "show", picture: "hide" },
  tax: { mode: "none", seller_gstin: "" },
  numbers: { prefix: "", start: "1" },
  ...over,
});

const CHOICES = {
  states: [
    { code: "MH", name: "Maharashtra", gstin: ["27"] },
    { code: "KA", name: "Karnataka", gstin: ["29"] },
  ],
  currencies: ["INR", "USD"],
  max_premises: 30,
};
const T1 = "2026-12-01T10:00:00+00:00";
const T2 = "2026-12-02T10:00:00+00:00";
const ORG_A = "11111111-1111-4111-8111-111111111111";
const ORG_B = "22222222-2222-4222-8222-222222222222";
const answer = (details: DetailsDoc, at = T1, org = ORG_A) => ({
  organization_id: org,
  details,
  updated_by: "asha@example.com",
  updated_at: at,
  choices: CHOICES,
});

type Reply = { status: number; body: unknown } | Error;

/** A store on a scripted fetch. Each call takes the next reply. */
function make(...replies: Reply[]) {
  /** True after the page left its account. */
  const page: { left: boolean; shows: string | null } = { left: false, shows: ORG_A };
  const calls: { method: string; headers: Record<string, string>; body: DetailsDoc | null }[] = [];
  const store = createDetailsStore(() => page.shows, async (_url, init) => {
    calls.push({
      method: init?.method ?? "GET",
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: init?.body ? (JSON.parse(String(init.body)) as DetailsDoc) : null,
    });
    const reply = replies.shift();
    if (!reply || reply instanceof Error) throw reply ?? new Error("no reply is scripted");
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  }, () => page.left);
  return { store, calls, replies, page };
}
const ok = (details = doc(), at = T1): Reply => ({ status: 200, body: answer(details, at) });
const refusal = (status: number, code: string, more: object = {}): Reply => ({
  status,
  body: { detail: { code, message: "words of the gateway", ...more } },
});

it("offers the layouts of the gateway, in its order", () => {
  const code = readFileSync(`${process.cwd()}/../../apps/services/gateway/gateway/document_details.py`, "utf8");
  const names = code.match(/^LAYOUTS = \(([^)]+)\)/m)![1].match(/"(\w+)"/g)!.map((n) => n.slice(1, -1));
  expect(LAYOUTS.map((l) => l.value)).toEqual(names);
});

describe("the columns of a quote", () => {
  const off = (...names: string[]) =>
    doc({ format: { ...doc().format, ...Object.fromEntries(names.map((n) => [n, "hide"])) } });

  it("an edit counts as a change, goes out, and stays after the save", async () => {
    const { store, calls } = make(ok(), ok(off("unit"), T2));
    await store.load();
    store.setField("format", "unit", "hide");
    expect(isDirty(store.get())).toBe(true);
    await store.save();
    expect(calls[1].body?.format).toEqual(off("unit").format);
    expect(store.get().draft.format.unit).toBe("hide");
    expect(isDirty(store.get())).toBe(false);
  });

  it("a 412 names the column that the other admin changed", async () => {
    const theirs = { ...answer(off("discount"), T2) };
    const { store } = make(ok(), refusal(412, "precondition_failed", { current: theirs }));
    await store.load();
    store.setField("format", "unit", "hide");
    await expect(store.save()).rejects.toThrow(CHANGED_BY_OTHER);
    expect(store.get().conflict?.changed).toEqual(["Discount column"]);
    expect(store.get().draft.format.unit).toBe("hide");
    store.takeTheirs();
    expect(store.get().draft.format).toEqual(off("discount").format);
  });

  it("an answer with no columns is a fault, so a save never sends a form without them", async () => {
    const { format: _gone, ...rest } = doc();
    expect(readSaved(answer(rest as DetailsDoc))).toBeNull();
  });
});

describe("the GSTIN that sells", () => {
  const MH = "27AAPFU0939F1ZV";
  const KA = "29AAPFU0939F1ZR";

  it("names each GSTIN once, with the place that prints", async () => {
    const { store } = make(ok());
    await store.load();
    store.setField("company", "gstin", " 27 aapfu-0939 f1zv");
    expect(sellersOf(store.get().draft)).toEqual([
      // The registered address is empty, so the premises with the same GSTIN prints.
      { gstin: MH, place: "Pune factory" },
      { gstin: KA, place: "Bengaluru office" },
    ]);
    // A hidden mark alone is no address, as in the gateway.
    store.setField("company", "registered_address", "\u200b");
    expect(sellersOf(store.get().draft)[0].place).toBe("Pune factory");
    store.setField("company", "registered_address", "1 Mill Road");
    expect(sellersOf(store.get().draft)[0]).toEqual({ gstin: MH, place: "Registered address" });
  });

  it("an edit of a GSTIN clears the message of the one that sells", async () => {
    const bad = refusal(422, "bad_fields", { errors: [{ field: "tax.seller_gstin", message: "gone" }] });
    const { store } = make(ok(), bad, bad, bad, bad, bad, bad);
    await store.load();
    store.setField("tax", "mode", "gst");
    const key = store.get().draft.premises[0].key;
    const gone = store.removePremises(store.get().draft.premises[1].key);
    for (const repair of [
      () => store.setPremises(key, "gstin", KA),
      () => store.setField("company", "gstin", KA),
      () => store.setPremises(key, "address", "9 New Road"),
      () => store.setField("company", "registered_address", "9 New Road"),
      () => gone.undo(),
      () => store.setField("tax", "mode", "none"),
    ]) {
      await expect(store.save()).rejects.toThrow(FIX_FIELDS);
      expect(store.get().errors["tax.seller_gstin"]).toBe("gone");
      repair();
      expect(store.get().errors).toEqual({});
      expect(store.get().refusal).toBeNull();
    }
  });
});

describe("GST on and off again", () => {
  it("is no change, and the old pick is not saved", async () => {
    const { store } = make(ok());
    await store.load();
    store.setField("tax", "mode", "gst");
    store.setField("tax", "seller_gstin", "27AAPFU0939F1ZV");
    expect(isDirty(store.get())).toBe(true);
    store.setField("tax", "mode", "none");
    expect(isDirty(store.get())).toBe(false);
  });
});

describe("the first read", () => {
  it.each([401, 403, 404, 500, 502])("a %i draws no tab", async (status) => {
    const { store } = make(refusal(status, "x"));
    await store.load();
    expect(store.get().phase).toBe("hidden");
  });

  it("a lost connection draws no tab", async () => {
    const { store } = make(new TypeError("fetch failed"));
    await store.load();
    expect(store.get().phase).toBe("hidden");
  });

  it("a read fault draws an error and never a form that can be saved", async () => {
    const { store, calls } = make(refusal(503, "details_unreadable"), ok());
    await store.load();
    expect(store.get().phase).toBe("failed");
    expect(store.get().saved).toBeNull();
    await store.save();
    expect(calls).toHaveLength(1);
    // Try again reads the real details.
    await store.load();
    expect(store.get().phase).toBe("ready");
    expect(store.get().draft.company.legal_name).toBe("Kite & Co. Private Limited");
  });

  it.each([
    ["no details", {}],
    ["no organization", { ...answer(doc()), organization_id: undefined }],
    ["details with no groups", { details: {} }],
    ["a field that is missing", { ...answer(doc({ company: { legal_name: "X" } })) }],
  ])("a 200 with %s is a fault, and not an empty form", async (_name, body) => {
    const { store } = make({ status: 200, body });
    await store.load();
    expect(store.get().phase).toBe("failed");
    expect(store.get().saved).toBeNull();
  });

  it("a second Try again while the first one runs does nothing, so it wipes no typed text", async () => {
    const { store, calls } = make(refusal(503, "details_unreadable"), ok(), ok());
    await store.load();
    const first = store.load();
    const second = store.load();
    expect(store.get().reading).toBe(true);
    await first;
    store.setField("company", "phone", "12");
    await second;
    expect(calls).toHaveLength(2);
    expect(store.get()).toMatchObject({ reading: false, phase: "ready" });
    expect(store.get().draft.company.phone).toBe("12");
  });

  it("a retry with no answer keeps the error and its button", async () => {
    const { store } = make(refusal(503, "details_unreadable"), new TypeError("fetch failed"), refusal(502, "x"));
    await store.load();
    await store.load();
    expect(store.get().phase).toBe("failed");
    await store.load();
    expect(store.get().phase).toBe("failed");
  });
});

describe("a save", () => {
  it("sends the whole form and the time of the read, and keeps both premises apart", async () => {
    const { store, calls, replies } = make(ok());
    await store.load();
    expect(isDirty(store.get())).toBe(false);
    store.setField("payment", "bank_name", "Example Bank");
    expect(isDirty(store.get())).toBe(true);
    replies.push(ok(doc({ payment: { ...empty("payment"), bank_name: "Example Bank" } }), T2));
    await store.save();
    expect(calls[1].method).toBe("PUT");
    expect(calls[1].headers["If-Match"]).toBe(T1);
    expect(calls[1].body?.premises).toEqual(doc().premises);
    expect(calls[1].body?.defaults.validity_days).toBe(30);
    expect(store.get().saved?.updatedAt).toBe(T2);
    expect(isDirty(store.get())).toBe(false);
  });

  it("sends no If-Match when nothing was saved before", async () => {
    const { store, calls, replies } = make({ status: 200, body: { ...answer(doc()), updated_at: null } });
    await store.load();
    store.setField("company", "phone", "020 0000 0000");
    replies.push(ok());
    await store.save();
    expect(calls[1].headers["If-Match"]).toBeUndefined();
  });

  it("keeps an edit that came during the save", async () => {
    const { store, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "1");
    replies.push(ok(doc(), T2));
    const saving = store.save();
    store.setField("company", "phone", "12");
    await saving;
    expect(store.get().draft.company.phone).toBe("12");
    expect(isDirty(store.get())).toBe(true);
  });

  it("puts the message of a 422 on its field and its own premises", async () => {
    const { store, replies } = make(ok());
    await store.load();
    const [, second] = store.get().draft.premises;
    store.setPremises(second.key, "gstin", "29BAD");
    replies.push(
      refusal(422, "bad_fields", {
        errors: [
          { field: "premises.1.gstin", label: "GSTIN", message: "bad gstin", row: 2 },
          { field: "company.pan", label: "PAN", message: "bad pan", row: null },
        ],
      }),
    );
    await expect(store.save()).rejects.toThrow(FIX_FIELDS);
    expect(store.get().errors).toEqual({ [`premises.${second.key}.gstin`]: "bad gstin", "company.pan": "bad pan" });
    expect(store.get().draft.premises[1].gstin).toBe("29BAD");
    // The message stays with its row when the row above it goes.
    store.removePremises(store.get().draft.premises[0].key);
    expect(store.get().errors[`premises.${second.key}.gstin`]).toBe("bad gstin");
    // A corrected field drops its message, and the last one clears the refusal.
    store.setPremises(second.key, "gstin", "");
    expect(store.get().refusal).toBe("invalid");
    store.setField("company", "pan", "");
    expect(store.get().errors).toEqual({});
    expect(store.get().refusal).toBeNull();
  });

  it("asks for a number of days, and sends nothing", async () => {
    const { store, calls } = make(ok());
    await store.load();
    store.setField("defaults", "validity_days", "a month");
    await expect(store.save()).rejects.toThrow(FIX_FIELDS);
    expect(store.get().errors).toEqual({ "defaults.validity_days": NOT_A_NUMBER });
    expect(calls).toHaveLength(1);
  });

  it.each([
    ["a write that the gateway names as failed", refusal(503, "details_not_saved"), SAVE_FAILED],
    ["a gateway that does not answer", refusal(503, "gateway_unreachable"), SAVE_UNSURE],
    ["a lost connection", new TypeError("fetch failed") as Reply, SAVE_UNSURE],
    ["a 200 that is not the details", { status: 200, body: {} } as Reply, SAVE_UNSURE],
  ])("%s keeps what the admin typed", async (_name, reply, words) => {
    const { store, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    replies.push(reply);
    await expect(store.save()).rejects.toThrow(words);
    expect(store.get().draft.company.phone).toBe("12");
    expect(store.get().saved?.updatedAt).toBe(T1);
    expect(store.get()).toMatchObject({ refusal: "fault", refusalText: words, unsure: true });
    // The page does not know what is saved, so the old text is not "saved" too.
    store.setField("company", "phone", "");
    expect(isDirty(store.get())).toBe(true);
  });

  it.each([
    ["a 401", refusal(401, "x"), SIGNED_OUT, "fault"],
    ["a 403", refusal(403, "forbidden"), NO_RIGHT, "blocked"],
    ["a 404", { status: 404, body: { detail: "Not Found" } } as Reply, FORM_CLOSED, "blocked"],
    ["a 413", refusal(413, "body_too_large"), "words of the gateway", "blocked"],
    ["a 422 of the whole body", refusal(422, "bad_body"), "words of the gateway", "blocked"],
  ])("%s says what to do, and never only to try again", async (_name, reply, words, kind) => {
    const { store, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    replies.push(reply);
    await expect(store.save()).rejects.toThrow(words);
    expect(words).not.toMatch(/try again/i);
    expect(store.get()).toMatchObject({ refusal: kind, refusalText: words, saving: false });
    expect(store.get().draft.company.phone).toBe("12");
  });

  it("keeps the key of each premises, so the focus stays in its row", async () => {
    const { store, replies } = make(ok());
    await store.load();
    const keys = () => store.get().draft.premises.map((p) => p.key);
    const before = keys();
    const blank = store.addPremises();
    const yard = store.addPremises();
    store.setPremises(yard, "name", " Yard ");
    const three = [...doc().premises, { name: "Yard", address: "", state: "", gstin: "" }];
    replies.push(ok(doc({ premises: three }), T2));
    await store.save();
    // The gateway drops the row with no text. Each other row keeps its own key.
    expect(keys()).toEqual([...before, yard]);
    expect(keys()).not.toContain(blank);
    expect(store.get().draft.premises[2].name).toBe("Yard");
  });
});

describe("a 412 on the own save of this page", () => {
  const typed = doc({ company: { ...doc().company, phone: "12" } });
  const stale = (current: DetailsDoc, at = T2) => refusal(412, "precondition_failed", { current: answer(current, at) });

  it("is a save that landed, when the stored details are what the form sent", async () => {
    const { store, calls, replies } = make(ok());
    await store.load();
    const keys = store.get().draft.premises.map((p) => p.key);
    store.setField("company", "phone", "  12 ");
    replies.push(new TypeError("fetch failed"), stale(typed));
    await expect(store.save()).rejects.toThrow(SAVE_UNSURE);
    await store.save();
    expect(calls).toHaveLength(3);
    expect(store.get()).toMatchObject({ refusal: null, conflict: null, saving: false });
    expect(store.get().saved?.updatedAt).toBe(T2);
    expect(store.get().draft.company.phone).toBe("12");
    expect(store.get().draft.premises.map((p) => p.key)).toEqual(keys);
    expect(isDirty(store.get())).toBe(false);
  });

  it("goes on top of it, when the admin typed more after the lost answer", async () => {
    const { store, calls, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    replies.push(new TypeError("fetch failed"));
    await expect(store.save()).rejects.toThrow(SAVE_UNSURE);
    store.setField("company", "phone", "123");
    replies.push(stale(typed), ok(doc({ company: { ...doc().company, phone: "123" } }), "T3"));
    await store.save();
    expect(calls.slice(1).map((c) => c.headers["If-Match"])).toEqual([T1, T1, T2]);
    expect(calls[3].body?.company.phone).toBe("123");
    expect(store.get().saved?.updatedAt).toBe("T3");
  });

  it("is still a conflict, when someone else saved after the lost answer", async () => {
    const { store, calls, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    replies.push(new TypeError("fetch failed"), stale(doc({ company: { ...doc().company, phone: "99" } })));
    await expect(store.save()).rejects.toThrow(SAVE_UNSURE);
    await expect(store.save()).rejects.toThrow(CHANGED_BY_OTHER);
    expect(calls).toHaveLength(3);
    expect(store.get().conflict?.changed).toEqual(["Phone"]);
  });

  it("cleans a document as the gateway does", () => {
    const file = fileURLToPath(
      new URL("../../../../../../../tests/fixtures/document_details_clean_cases.json", import.meta.url),
    );
    const cases = JSON.parse(readFileSync(file, "utf-8")) as {
      fields: { name: string; group: Group; field: string; raw: string; clean: string }[];
      premises: { raw: DetailsDoc["premises"]; clean: DetailsDoc["premises"] };
    };
    const blank = (over: Partial<DetailsDoc> = {}): DetailsDoc => ({
      company: empty("company"),
      premises: [],
      payment: empty("payment"),
      defaults: { ...empty("defaults"), currency: "INR", validity_days: null },
      format: { layout: "standard", hsn_sac: "show", unit: "show", discount: "show", picture: "hide" },
      tax: { mode: "none", seller_gstin: "" },
  numbers: { prefix: "", start: "1" },
      ...over,
    });
    expect(cases.fields.length).toBeGreaterThan(10);
    for (const c of cases.fields) {
      const one = (value: string) => ({ ...blank(), [c.group]: { ...blank()[c.group], [c.field]: value } });
      expect(cleanDoc(one(c.raw)), c.name).toEqual(one(c.clean));
    }
    expect(cleanDoc(blank({ premises: cases.premises.raw }))).toEqual(blank({ premises: cases.premises.clean }));
  });
});

/** A discard that dropped something: its way back. */
const discard = async (store: DetailsStore) => (await store.discard())!.step;

describe("the way back from an act that dropped text", () => {
  it("puts a removed premises back in its place, and touches nothing else", async () => {
    const { store } = make(ok());
    await store.load();
    const [first, second] = store.get().draft.premises;
    const step = store.removePremises(first.key);
    store.setPremises(second.key, "name", "Bengaluru works");
    store.setField("company", "phone", "12");
    const third = store.addPremises();
    expect(step.undo()).toBe(true);
    expect(step.undo()).toBe(true);
    expect(store.get().draft.premises.map((p) => p.key)).toEqual([first.key, second.key, third]);
    expect(store.get().draft.premises[0]).toEqual(first);
    expect(store.get().draft.premises[1].name).toBe("Bengaluru works");
    expect(store.get().draft.company.phone).toBe("12");
    expect(step.redo()).toBe(true);
    expect(store.get().draft.premises.map((p) => p.key)).toEqual([second.key, third]);
  });

  it("does not drop a premises again that the admin changed after Undo", async () => {
    const { store } = make(ok());
    await store.load();
    const [first] = store.get().draft.premises;
    const step = store.removePremises(first.key);
    step.undo();
    store.setPremises(first.key, "address", "9 New Road");
    expect(step.redo()).toBe(false);
    expect(store.get().draft.premises[0].address).toBe("9 New Road");
    // With the old text back in the row, there is nothing to lose.
    store.setPremises(first.key, "address", first.address);
    expect(step.redo()).toBe(true);
    expect(store.get().draft.premises).toHaveLength(1);
  });

  it("puts a removed premises back after a save, as an edit to save", async () => {
    const { store, replies } = make(ok());
    await store.load();
    const step = store.removePremises(store.get().draft.premises[1].key);
    replies.push(ok(doc({ premises: [doc().premises[0]] }), T2));
    await store.save();
    expect(isDirty(store.get())).toBe(false);
    expect(step.undo()).toBe(true);
    expect(store.get().draft.premises.map((p) => p.name)).toEqual(["Pune factory", "Bengaluru office"]);
    expect(store.get().saved?.updatedAt).toBe(T2);
    expect(isDirty(store.get())).toBe(true);
  });

  it("puts no row in another form: a discard brought that row back", async () => {
    const { store } = make(ok());
    await store.load();
    const removed = store.removePremises(store.get().draft.premises[0].key);
    const discarded = await discard(store);
    expect(removed.undo()).toBe(false);
    expect(store.get().draft.premises).toHaveLength(2);
    // The steps go back in order.
    expect(discarded.undo()).toBe(true);
    expect(store.get().draft.premises).toHaveLength(1);
    expect(removed.undo()).toBe(true);
    expect(isDirty(store.get())).toBe(false);
  });

  it("puts discarded text back, and discards it again", async () => {
    const { store } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    const typed = store.get().draft;
    const step = await discard(store);
    expect(isDirty(store.get())).toBe(false);
    expect(step.undo()).toBe(true);
    expect(store.get().draft).toBe(typed);
    expect(step.redo()).toBe(true);
    expect(isDirty(store.get())).toBe(false);
  });

  it("never writes discarded text over newer typing", async () => {
    const { store } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    const step = await discard(store);
    store.setField("company", "email", "new@example.com");
    expect(step.undo()).toBe(false);
    expect(store.get().draft.company).toMatchObject({ phone: "", email: "new@example.com" });
  });

  it("never puts discarded text on a newer save of the same values", async () => {
    const { store, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    const step = await discard(store);
    // The admin saves another text, and then the first text again. So the form reads
    // as it did after the discard, and only the version of the save is newer.
    for (const [phone, at] of [["34", T2], ["", "T3"]]) {
      store.setField("company", "phone", phone);
      replies.push(ok(doc({ company: { ...doc().company, phone } }), at));
      await store.save();
    }
    expect(step.undo()).toBe(false);
    expect(store.get().draft.company.phone).toBe("");
    expect(store.get().saved?.updatedAt).toBe("T3");
  });

  it("never puts discarded text on a newer save", async () => {
    const { store, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    const step = await discard(store);
    store.setField("company", "phone", "34");
    const newer = doc({ company: { ...doc().company, phone: "34" } });
    replies.push(ok(newer, T2));
    await store.save();
    expect(step.undo()).toBe(false);
    expect(store.get().draft.company.phone).toBe("34");
    expect(isDirty(store.get())).toBe(false);
  });
});

describe("a discard after a save with no clear answer", () => {
  const typed = doc({ payment: { ...empty("payment"), account_number: "000111222333" } });
  const account = (store: DetailsStore) => store.get().draft.payment.account_number;

  /** The admin typed a bank account, and the answer of the save was lost. */
  async function unsure() {
    const made = make(ok());
    await made.store.load();
    made.store.setField("payment", "account_number", "000111222333");
    made.replies.push(new TypeError("fetch failed"));
    await expect(made.store.save()).rejects.toThrow(SAVE_UNSURE);
    return made;
  }

  it("shows the save that landed, and never the old details", async () => {
    const { store, calls, replies } = await unsure();
    replies.push(ok(typed, T2));
    const done = await store.discard();
    expect(calls.map((c) => c.method)).toEqual(["GET", "PUT", "GET"]);
    expect(done?.reread).toBe(true);
    expect(account(store)).toBe("000111222333");
    expect(store.get()).toMatchObject({ unsure: false, refusal: null, saved: { updatedAt: T2 } });
    expect(isDirty(store.get())).toBe(false);
  });

  it("goes back to the old details when nothing landed, and Undo gives the typed text", async () => {
    const { store, replies } = await unsure();
    replies.push(ok());
    const step = await discard(store);
    expect(account(store)).toBe("");
    expect(isDirty(store.get())).toBe(false);
    expect(step.undo()).toBe(true);
    expect(account(store)).toBe("000111222333");
    expect(store.get().refusal).toBeNull();
    expect(isDirty(store.get())).toBe(true);
  });

  it("Undo asks the question, when someone else saved in between", async () => {
    const { store, calls, replies } = await unsure();
    replies.push(ok(doc({ company: { ...doc().company, phone: "99" } }), T2));
    const step = await discard(store);
    expect(store.get().draft.company.phone).toBe("99");
    expect(step.undo()).toBe(true);
    expect(account(store)).toBe("000111222333");
    expect(store.get()).toMatchObject({ refusal: "conflict", conflict: { changed: ["Phone"] } });
    replies.push(ok(typed, "T3"));
    await store.keepMine();
    expect(calls.at(-1)?.headers["If-Match"]).toBe(T2);
  });

  it.each([
    ["no answer", new TypeError("fetch failed") as Reply, DISCARD_UNREAD, "unread"],
    ["a read fault", refusal(503, "details_unreadable"), DISCARD_UNREAD, "unread"],
    ["a 401", refusal(401, "x"), "Nothing was discarded. You are signed out.", "unread"],
    ["a 403", refusal(403, "forbidden"), "Nothing was discarded. Your account cannot", "blocked"],
  ])("drops nothing after %s, and says so", async (_name, reply, words, kind) => {
    const { store, replies } = await unsure();
    replies.push(reply);
    await expect(store.discard()).rejects.toThrow(words);
    expect(account(store)).toBe("000111222333");
    expect(store.get()).toMatchObject({ refusal: kind, unsure: true, reading: false });
    expect(store.get().refusalText).toContain(words);
    expect(isDirty(store.get())).toBe(true);
  });

  it("drops nothing when the admin typed during the read", async () => {
    const { store, replies } = await unsure();
    replies.push(ok(typed, T2));
    const discarding = store.discard();
    store.setField("company", "phone", "12");
    expect(await discarding).toBeNull();
    expect(store.get().draft.company.phone).toBe("12");
    expect(store.get()).toMatchObject({ unsure: false, conflict: null, saved: { updatedAt: T2 } });
  });

  it("a plain discard reads nothing", async () => {
    const { store, calls } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    expect((await store.discard())?.reread).toBe(false);
    expect(calls).toHaveLength(1);
  });
});

describe("a 412: someone else saved", () => {
  const theirs = doc({ company: { ...doc().company, phone: "99" }, premises: [doc().premises[0]] });

  async function conflicted() {
    const made = make(ok());
    await made.store.load();
    made.store.setField("company", "phone", "12");
    made.replies.push(refusal(412, "precondition_failed", { current: answer(theirs, T2) }));
    await expect(made.store.save()).rejects.toThrow(CHANGED_BY_OTHER);
    return made;
  }

  it("keeps the typed text and names what changed", async () => {
    const { store } = await conflicted();
    expect(store.get().draft.company.phone).toBe("12");
    expect(store.get().draft.premises).toHaveLength(2);
    expect(store.get().conflict?.changed).toEqual(["Phone", "Premises 2"]);
    expect(store.get().conflict?.current.updatedBy).toBe("asha@example.com");
  });

  it("keeps mine: it saves the typed text with the time of the other save", async () => {
    const { store, calls, replies } = await conflicted();
    replies.push(ok(doc({ company: { ...doc().company, phone: "12" } }), "T3"));
    await store.keepMine();
    expect(calls[2].headers["If-Match"]).toBe(T2);
    expect(calls[2].body?.company.phone).toBe("12");
    expect(store.get().conflict).toBeNull();
  });

  it("Undo of takes theirs asks the question again, with the typed text", async () => {
    const { store, calls, replies } = await conflicted();
    const step = store.takeTheirs();
    expect(step.undo()).toBe(true);
    expect(store.get().refusal).toBe("conflict");
    expect(store.get().conflict?.current.updatedAt).toBe(T2);
    expect(store.get().draft.company.phone).toBe("12");
    // So a save still names the version of the other admin.
    replies.push(ok(doc({ company: { ...doc().company, phone: "12" } }), "T3"));
    await store.keepMine();
    expect(calls[2].headers["If-Match"]).toBe(T2);
    expect(step.redo()).toBe(false);
    expect(store.get().draft.company.phone).toBe("12");
  });

  it("Undo of takes theirs changes nothing after newer typing", async () => {
    const { store } = await conflicted();
    const step = store.takeTheirs();
    store.setField("company", "phone", "77");
    expect(step.undo()).toBe(false);
    expect(store.get().draft.company.phone).toBe("77");
    expect(store.get().conflict).toBeNull();
  });

  it("takes theirs: the form shows the other save, with nothing to save", async () => {
    const { store, calls } = await conflicted();
    store.takeTheirs();
    expect(store.get().draft.company.phone).toBe("99");
    expect(isDirty(store.get())).toBe(false);
    expect(calls).toHaveLength(2);
  });
});

describe("the account changes under the form (task 7249)", () => {
  const okOfB = (at = T2): Reply => ({
    status: 200,
    body: answer(doc({ company: { ...doc().company, legal_name: "Other Company" } }), at, ORG_B),
  });
  const elsewhere = () => refusal(409, "other_organization");
  /** The typed text is there, the form is the one of A, and no detail of B shows. */
  const stillMine = (store: DetailsStore, words: string) => {
    expect(store.get()).toMatchObject({ phase: "ready", refusal: "account", refusalText: words, saving: false, conflict: null });
    expect(store.get().draft.company).toMatchObject({ phone: "12", legal_name: "Kite & Co. Private Limited" });
    expect(isDirty(store.get())).toBe(true);
    expect(JSON.stringify(store.get())).not.toContain("Other Company");
  };
  async function typed() {
    const made = make(ok());
    await made.store.load();
    made.store.setField("company", "phone", "12");
    return made;
  }

  it("each save names the organization of the read, also Keep mine and a save after Undo", async () => {
    const { store, calls, replies } = await typed();
    replies.push(refusal(412, "precondition_failed", { current: answer(doc({ payment: { ...empty("payment"), upi: "a@b" } }), T2) }));
    await expect(store.save()).rejects.toThrow(CHANGED_BY_OTHER);
    replies.push(ok(doc(), "T3"));
    await store.keepMine();
    const step = store.removePremises(store.get().draft.premises[0].key);
    step.undo();
    store.setField("company", "phone", "13");
    replies.push(ok(doc(), "T4"));
    await store.save();
    const puts = calls.filter((c) => c.method === "PUT");
    expect(puts).toHaveLength(3);
    for (const put of puts) expect(put.headers[EXPECTED_ORG]).toBe(ORG_A);
  });

  // Mutation: let the 409 fall through to `lost` -> red.
  it("a 409 keeps the text, says so, and sends nothing by itself", async () => {
    const { store, calls, replies } = await typed();
    replies.push(elsewhere());
    await expect(store.save()).rejects.toThrow(ACCOUNT_CHANGED);
    stillMine(store, ACCOUNT_CHANGED);
    expect(store.get().unsure).toBe(false);
    await new Promise((r) => setTimeout(r, 0));
    expect(calls).toHaveLength(2);
  });

  it("another 409 is no clear answer, and not a change of the account", async () => {
    const { store, replies } = await typed();
    replies.push(refusal(409, "x"));
    await expect(store.save()).rejects.toThrow(SAVE_UNSURE);
  });

  // Mutation: set the organization at each read -> red.
  it("a later read of another organization changes nothing under unsaved text", async () => {
    const { store, calls, replies } = await typed();
    replies.push(okOfB());
    await store.load();
    stillMine(store, ACCOUNT_CHANGED);
    // The next save still names A, so the gateway refuses it.
    replies.push(elsewhere());
    await expect(store.save()).rejects.toThrow(ACCOUNT_CHANGED);
    expect(calls.at(-1)?.headers[EXPECTED_ORG]).toBe(ORG_A);
  });

  it("a discard that reads first never shows the details of another organization", async () => {
    const { store, calls, replies } = await typed();
    replies.push(new TypeError("fetch failed"));
    await expect(store.save()).rejects.toThrow(SAVE_UNSURE);
    replies.push(okOfB());
    await expect(store.discard()).rejects.toThrow(DISCARD_ACCOUNT_CHANGED);
    stillMine(store, DISCARD_ACCOUNT_CHANGED);
    replies.push(elsewhere());
    await expect(store.save()).rejects.toThrow(ACCOUNT_CHANGED);
    expect(calls.at(-1)?.headers[EXPECTED_ORG]).toBe(ORG_A);
  });

  it("sends nothing after the page left its account", async () => {
    const { store, calls, page } = await typed();
    page.left = true;
    await expect(store.save()).rejects.toThrow(ACCOUNT_CHANGED);
    await store.load();
    stillMine(store, ACCOUNT_CHANGED);
    expect(calls).toHaveLength(1);
  });

  it("sends no second save when the page leaves during the first one", async () => {
    const { store, calls, replies, page } = await typed();
    replies.push(new TypeError("fetch failed"));
    await expect(store.save()).rejects.toThrow(SAVE_UNSURE);
    const landed = doc({ company: { ...doc().company, phone: "12" } });
    store.setField("company", "email", "a@example.com");
    replies.push(refusal(412, "precondition_failed", { current: answer(landed, T2) }));
    const saving = store.save();
    page.left = true;
    await expect(saving).rejects.toThrow(ACCOUNT_CHANGED);
    expect(calls).toHaveLength(3);
    expect(store.get().draft.company.email).toBe("a@example.com");
  });

  // Mutation: compare the first read with nothing -> red.
  it("the first read fills the form only with the organization that the page shows", async () => {
    const { store, page, replies } = make(okOfB());
    await store.load();
    expect(store.get()).toMatchObject({ phase: "hidden", saved: null, reading: false });
    expect(JSON.stringify(store.get())).not.toContain("Other Company");
    page.shows = null;
    replies.push(ok());
    await store.load();
    expect(store.get().saved).toBeNull();
    page.shows = ORG_B;
    replies.push(okOfB());
    await store.load();
    expect(store.get()).toMatchObject({ phase: "ready", saved: { doc: { company: { legal_name: "Other Company" } } } });
  });

  // Mutation: give the store a `left` that is always false -> red.
  it("by default it hears that the page left its account", async () => {
    const fetched = vi.fn(async () => new Response("{}", { status: 500 }));
    const store = createDetailsStore(() => ORG_A, fetched);
    leaveAccount();
    try {
      await store.load();
      expect(fetched).not.toHaveBeenCalled();
    } finally {
      resetAccountLeft();
    }
    await store.load();
    expect(fetched).toHaveBeenCalledTimes(1);
  });

  it("the first read draws nothing when the page left before the answer", async () => {
    const { store, page } = make(ok());
    const reading = store.load();
    page.left = true;
    await reading;
    expect(store.get()).toMatchObject({ phase: "hidden", saved: null, reading: false });
  });
});

describe("the state of a premises", () => {
  it("follows the GSTIN until the admin picks another one", async () => {
    const { store } = make(ok(doc({ premises: [] })));
    await store.load();
    const key = store.addPremises();
    const state = () => store.get().draft.premises[0].state;
    store.setPremises(key, "gstin", "2");
    expect(state()).toBe("");
    store.setPremises(key, "gstin", "27AAPFU");
    expect(state()).toBe("MH");
    store.setPremises(key, "gstin", "29AAPFU");
    expect(state()).toBe("KA");
    store.setPremises(key, "state", "MH");
    store.setPremises(key, "gstin", "29AAPFU0");
    expect(state()).toBe("MH");
  });

  /** Each value that the box has while a person types *text* over all of it. */
  const typeOver = (store: ReturnType<typeof make>["store"], key: string, text: string) => {
    for (let i = 1; i <= text.length; i++) store.setPremises(key, "gstin", text.slice(0, i));
  };

  it("follows a GSTIN that is typed over the old one, key by key", async () => {
    const { store } = make(ok());
    await store.load();
    const [pune] = store.get().draft.premises;
    typeOver(store, pune.key, "29AAPFU0939F1ZR");
    expect(store.get().draft.premises[0]).toMatchObject({ state: "KA", gstin: "29AAPFU0939F1ZR" });
  });

  it("keeps a state that the admin picked, also one with no GSTIN in the saved row", async () => {
    const saved = [doc().premises[0], { name: "Yard", address: "", state: "MH", gstin: "" }];
    const { store } = make(ok(doc({ premises: saved })));
    await store.load();
    const [pune, yard] = store.get().draft.premises;
    store.setPremises(pune.key, "state", "MH");
    typeOver(store, pune.key, "29AAPFU0939F1ZR");
    typeOver(store, yard.key, "29AAPFU0939F1ZR");
    expect(store.get().draft.premises.map((p) => p.state)).toEqual(["MH", "MH"]);
    // No choice is no pick, so the GSTIN fills it again.
    store.setPremises(yard.key, "state", "");
    typeOver(store, yard.key, "29AAPFU0939F1ZR");
    expect(store.get().draft.premises[1].state).toBe("KA");
  });
});

it("changedLabels names each field once, with no value", () => {
  expect(changedLabels(doc(), doc())).toEqual([]);
  const after = doc({ payment: { ...empty("payment"), account_number: "000111222333" } });
  expect(changedLabels(doc(), after)).toEqual(["Account number"]);
});

it("readSaved refuses a premises that is not whole", () => {
  expect(readSaved(answer(doc()))).not.toBeNull();
  expect(readSaved({ details: { ...doc(), premises: [{ name: "x" }] } })).toBeNull();
});
