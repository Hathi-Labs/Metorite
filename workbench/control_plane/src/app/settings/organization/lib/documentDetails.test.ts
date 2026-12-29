/**
 * OI-6a (task 7092): the store of the company details form.
 *
 * The four rules of `documentDetails.ts`. All the values here are invented.
 */
import { describe, expect, it } from "vitest";

import {
  CHANGED_BY_OTHER,
  FIELDS,
  FIX_FIELDS,
  NOT_A_NUMBER,
  SAVE_FAILED,
  changedLabels,
  createDetailsStore,
  isDirty,
  readSaved,
  type DetailsDoc,
  type Group,
} from "./documentDetails";

const empty = (group: Group) => Object.fromEntries(FIELDS[group].map((f) => [f.name, ""]));

export const doc = (over: Partial<DetailsDoc> = {}): DetailsDoc => ({
  company: { ...empty("company"), legal_name: "Kite & Co. Private Limited" },
  premises: [
    { name: "Pune factory", address: "1 Mill Road", state: "IN-MH", gstin: "27AAPFU0939F1ZV" },
    { name: "Bengaluru office", address: "2 Lake Road", state: "IN-KA", gstin: "29AAPFU0939F1ZR" },
  ],
  payment: empty("payment"),
  defaults: { ...empty("defaults"), currency: "INR", validity_days: 30 },
  ...over,
});

const CHOICES = {
  states: [
    { code: "IN-MH", name: "Maharashtra", gstin: ["27"] },
    { code: "IN-KA", name: "Karnataka", gstin: ["29"] },
  ],
  currencies: ["INR", "USD"],
  max_premises: 30,
};
const T1 = "2026-12-01T10:00:00+00:00";
const T2 = "2026-12-02T10:00:00+00:00";
const answer = (details: DetailsDoc, at = T1) => ({
  details,
  updated_by: "asha@example.com",
  updated_at: at,
  choices: CHOICES,
});

type Reply = { status: number; body: unknown } | Error;

/** A store on a scripted fetch. Each call takes the next reply. */
function make(...replies: Reply[]) {
  const calls: { method: string; headers: Record<string, string>; body: DetailsDoc | null }[] = [];
  const store = createDetailsStore(async (_url, init) => {
    calls.push({
      method: init?.method ?? "GET",
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: init?.body ? (JSON.parse(String(init.body)) as DetailsDoc) : null,
    });
    const reply = replies.shift();
    if (!reply || reply instanceof Error) throw reply ?? new Error("no reply is scripted");
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  });
  return { store, calls, replies };
}
const ok = (details = doc(), at = T1): Reply => ({ status: 200, body: answer(details, at) });
const refusal = (status: number, code: string, more: object = {}): Reply => ({
  status,
  body: { detail: { code, message: "words of the gateway", ...more } },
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
    ["details with no groups", { details: {} }],
    ["a field that is missing", { ...answer(doc({ company: { legal_name: "X" } })) }],
  ])("a 200 with %s is a fault, and not an empty form", async (_name, body) => {
    const { store } = make({ status: 200, body });
    await store.load();
    expect(store.get().phase).toBe("failed");
    expect(store.get().saved).toBeNull();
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
    ["a 503", refusal(503, "details_not_saved")],
    ["a lost connection", new TypeError("fetch failed") as Reply],
    ["a 200 that is not the details", { status: 200, body: {} } as Reply],
  ])("%s keeps what the admin typed", async (_name, reply) => {
    const { store, replies } = make(ok());
    await store.load();
    store.setField("company", "phone", "12");
    replies.push(reply);
    await expect(store.save()).rejects.toThrow(SAVE_FAILED);
    expect(store.get().draft.company.phone).toBe("12");
    expect(store.get().saved?.updatedAt).toBe(T1);
    expect(store.get().refusal).toBe("fault");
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

  it("takes theirs: the form shows the other save, with nothing to save", async () => {
    const { store, calls } = await conflicted();
    store.takeTheirs();
    expect(store.get().draft.company.phone).toBe("99");
    expect(isDirty(store.get())).toBe(false);
    expect(calls).toHaveLength(2);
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
    expect(state()).toBe("IN-MH");
    store.setPremises(key, "gstin", "29AAPFU");
    expect(state()).toBe("IN-KA");
    store.setPremises(key, "state", "IN-MH");
    store.setPremises(key, "gstin", "29AAPFU0");
    expect(state()).toBe("IN-MH");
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
