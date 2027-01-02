/**
 * The press of the next version and of a copy (CRX 10g-5, task 7298), with a scripted gateway.
 * Each value here is invented.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { leaveAccount, resetAccountLeft } from "@/lib/accountLeave";

import {
  bindPresses, createNextStore, differences, LOOK_FAILED, NEXT_CLOSED, NEXT_DOUBT, NEXT_FIRST, NEXT_GONE, NEXT_LEFT, NEXT_NO_RIGHT, NEXT_OUT, NEXT_UNSURE, NOT_AS_SHOWN,
} from "./quoteNext";
import type { NextDraft, Quote } from "./quotes";

const line = (price: string | null) => ({
  kind: "item" as const, product_id: "p1", sku: "KITE-1", name: "Kite printer", hsn_sac: "8485", unit: "NOS", gst_bp: 1800, qty: "1", price, discount_bp: 0,
  amount: price, needs_price: price === null,
});
const side = (price: string | null) => ({ quote_date: "2027-03-10", valid_until: null, state: "priced" as const, subtotal: price, currency: "INR", lines: [line(price)] });
const draft = (more: Partial<NextDraft> = {}): NextDraft => ({
  version: 2, ended: null, asks: true, notes: [{ changed: ["price"], gone: false }], old: side("10.00"), new: side("12.00"), seen: "s1", ...more,
});
const MADE = { id: "q2", version: 2, updated_at: "T1", lines: [] } as unknown as Quote;
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const refusal = (status: number, code: string, message = "Words of the gateway.") => json(status, { detail: { code, message, field: null } });
const looked = (d = draft()) => json(200, { made: null, draft: d });
const LOST = () => new TypeError("Failed to fetch");

let script: (Response | Error)[];
let sent: { path: string; body: Record<string, unknown> }[];
let hold: Promise<void> | undefined;
const told = { arrived: vi.fn(), copied: vi.fn(), replaced: vi.fn() };
const tick = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setTimeout(r)); };

beforeEach(() => {
  script = [];
  sent = [];
  hold = undefined;
  for (const f of Object.values(told)) f.mockReset();
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    sent.push({ path: url.replace("/api/crm", ""), body: JSON.parse(String(init!.body)) });
    const next = script.shift();
    if (!next) throw new Error(`no reply is scripted for ${url}`);
    await hold;
    if (next instanceof Error) throw next;
    return next;
  });
});
afterEach(() => {
  // It also drops the presses with a lost answer.
  leaveAccount();
  resetAccountLeft();
  vi.unstubAllGlobals();
});

/** The store of a card on the screen. `closed` is the card that went away. */
const closed = new Map<object, () => void>();
function card(id: string) {
  const store = createNextStore(id, told);
  closed.set(store, store.subscribe(() => {}));
  return store;
}
const closeCard = (store: object) => closed.get(store)!();
async function shown(...replies: (Response | Error)[]) {
  const store = card("q1");
  script.push(...(replies.length > 0 ? replies : [looked()]));
  store.start("next");
  await tick();
  return store;
}
const keys = () => new Set(sent.map((s) => s.body.idem_key));
/** A press of the next version whose answer got lost. */
async function lostPress() {
  const store = await shown();
  script.push(LOST());
  await store.make("new");
  return store;
}

describe("the next version", () => {
  it("looks, waits for the answer, and sends no price", async () => {
    const store = await shown();
    expect([store.get().draft?.seen, sent.length, sent[0].body.dry_run]).toEqual(["s1", 1, true]);
    script.push(json(201, MADE));
    await Promise.all([store.make("new"), store.make("old")]);
    expect(sent).toHaveLength(2);
    expect(Object.keys(sent[1].body).sort()).toEqual(["idem_key", "prices", "seen", "today"]);
    expect([sent[1].path, sent[1].body.prices, keys().size]).toEqual(["/quotes/q1/next", "new", 1]);
    expect(told.arrived).toHaveBeenCalledWith(MADE);
    expect(store.get()).toEqual(NEXT_FIRST);
  });

  /** Mutations: a second write with no new look; the old numbers stay on the screen. */
  it("a price that changed meanwhile makes nothing, and shows the new numbers", async () => {
    const store = await shown();
    script.push(refusal(409, "quote_not_as_shown"), looked(draft({ seen: "s2", new: side("13.00") })));
    await store.make("new");
    expect([store.get().words, store.get().draft?.seen, store.get().busy]).toEqual([NOT_AS_SHOWN, "s2", null]);
    expect(told.arrived).not.toHaveBeenCalled();
    script.push(json(201, MADE));
    await store.make("new");
    expect([sent.at(-1)!.body.seen, keys().size]).toEqual(["s2", 1]);
  });

  /** Mutations: a new key after a lost answer; a retry that writes before it looks. */
  it("after a lost answer looks with the same key, and takes the quote that is there", async () => {
    const store = await shown();
    script.push(LOST());
    await store.make("old");
    expect([store.get().words, store.get().draft, store.get().again]).toEqual([NEXT_UNSURE, null, true]);
    // The member closes the dialog and opens it again: it is the same press.
    store.close();
    script.push(json(200, { made: MADE, draft: null }));
    store.start("next");
    await tick();
    expect([keys().size, sent.at(-1)!.body.dry_run]).toEqual([1, true]);
    expect(told.arrived).toHaveBeenCalledTimes(1);
  });

  it("a lost look claims no quote, and a new press has a new key", async () => {
    const store = await shown(LOST());
    expect([store.get().words, store.get().again]).toEqual([LOOK_FAILED, true]);
    script.push(looked());
    await store.again();
    store.close();
    script.push(looked());
    store.start("next");
    await tick();
    expect(keys().size).toBe(2);
  });

  /** The card of the deal closed, so its store is a new one. Mutation: the press dies with the dialog or the card. */
  it("a lost answer outlives the dialog and the card, and says so when it is closed", async () => {
    const first = await lostPress();
    first.close();
    expect([first.get().kind, first.get().words]).toEqual([null, NEXT_CLOSED]);
    const later = card("q1");
    script.push(json(200, { made: MADE, draft: null }));
    later.start("next");
    await tick();
    expect([keys().size, told.arrived.mock.calls.length]).toEqual([1, 1]);
    // The quote is there, so the next press is a new one.
    await shown();
    expect(keys().size).toBe(2);
  });

  it("another quote of the deal has its own press", async () => {
    await lostPress();
    script.push(looked());
    card("q2").start("next");
    await tick();
    expect(keys().size).toBe(2);
  });

  /** Mutations: the presses stay after a change; an access read that failed drops them. */
  it.each([
    ["another member", ["ravi@example.com", "o1"], 2],
    ["another organization", ["asha@example.com", "o2"], 2],
    ["a failed access read", [undefined, undefined], 1],
    ["the same account", ["asha@example.com", "o1"], 1],
  ] as const)("keeps a lost press for its own account only: %s", async (_, [member, org], count) => {
    bindPresses("asha@example.com", "o1");
    await lostPress();
    bindPresses(member, org);
    await shown();
    expect(keys().size).toBe(count);
    bindPresses("asha@example.com", "o1");
  });

  it("a sign-out drops a lost press", async () => {
    await lostPress();
    leaveAccount();
    resetAccountLeft();
    await shown();
    expect(keys().size).toBe(2);
  });

  /** Mutation: the late failure of the first account lands in the presses of the second one. */
  it("a lost answer after a change of account stays out of the new one", async () => {
    bindPresses("asha@example.com", "o1");
    const store = await shown();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(LOST());
    const late = store.make("new");
    bindPresses("ravi@example.com", "o1");
    go();
    await late;
    hold = undefined;
    await shown();
    expect(keys().size).toBe(2);
    bindPresses("asha@example.com", "o1");
  });

  /** Mutation: the day of the press stays over midnight, and the gateway refuses it for good. */
  it("each look sends the day of now", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(2027, 2, 10, 23, 59) });
    try {
      const store = await shown();
      vi.setSystemTime(new Date(2027, 2, 12, 9));
      script.push(refusal(409, "quote_not_as_shown"), looked(), json(201, MADE));
      await store.make("new");
      await store.make("new");
      expect(sent.map((s) => s.body.today)).toEqual(["2027-03-10", "2027-03-10", "2027-03-12", "2027-03-12"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("a newer version of somebody else closes the dialog and reads the quote again", async () => {
    const store = await shown();
    script.push(refusal(409, "quote_replaced"));
    await store.make("new");
    expect([store.get().kind, told.replaced.mock.calls.length, told.arrived.mock.calls.length]).toEqual([null, 1, 0]);
  });

  it.each([
    [401, "x", NEXT_OUT], [403, "x", NEXT_NO_RIGHT], [404, "quote_not_found", NEXT_GONE], [409, "too_many_quotes", "Words of the gateway."],
    [422, "discount_needs_approval", "Words of the gateway."],
  ])("a %s says what to do", async (status, code, words) => {
    const store = await shown(refusal(status, code));
    expect([store.get().words, store.get().draft, store.get().busy]).toEqual([words, null, null]);
    // After a lost write, a refusal that proves nothing keeps the doubt.
    script.push(looked());
    await store.again();
    script.push(LOST());
    await store.make("new");
    script.push(refusal(status, code));
    await store.again();
    expect(store.get().words).toBe(status < 409 ? `${NEXT_DOUBT} ${words}` : words);
  });

  it("does not close while the quote is on its way, and an old look draws nothing", async () => {
    let go = () => {};
    const store = await shown();
    hold = new Promise((r) => (go = r));
    script.push(json(201, MADE));
    const made = store.make("new");
    store.close();
    expect([store.get().kind, store.get().busy]).toEqual(["next", "make"]);
    go();
    await made;
    hold = new Promise((r) => (go = r));
    script.push(looked());
    store.start("next");
    store.close();
    go();
    await tick();
    expect(store.get()).toEqual(NEXT_FIRST);
  });

  it("sends nothing after a change of account", async () => {
    const store = await shown();
    leaveAccount();
    await store.make("new");
    expect([store.get().words, sent.length]).toEqual([NEXT_LEFT, 1]);
  });
});

describe("a card that closes while the copy is on its way (task 7460)", () => {
  const d2 = { id: "d2", name: "Harbour office" };
  async function picked(reply = looked()) {
    const store = card("q1");
    store.start("copy");
    script.push(reply);
    store.pick(d2);
    await tick();
    return store;
  }
  /** The card closes, and the answer waits until the call of `go`. */
  async function slow(reply: Response | Error) {
    const store = await picked();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(reply);
    const write = store.make("new");
    closeCard(store);
    hold = undefined;
    return { store, land: async () => (go(), await write) };
  }

  /** Mutation: the press is kept only after the answer failed. */
  it("the next card uses the same press before the answer comes", async () => {
    const { land } = await slow(json(201, MADE));
    const later = await picked();
    expect(keys().size).toBe(1);
    await land();
    // The gateway gives the quote of the key, and makes no second one.
    script.push(json(200, MADE));
    await later.make("new");
    expect([keys().size, later.get().copied]).toEqual([1, { deal: d2, version: 2, earlier: true }]);
    await picked();
    expect(keys().size).toBe(2);
  });

  /** Mutation: an answer that no card shows ends the press. */
  it("the next card says that the quote came while nobody looked", async () => {
    const { land } = await slow(json(201, MADE));
    await land();
    const later = await picked(json(200, { made: MADE, draft: null }));
    expect([keys().size, later.get().copied]).toEqual([1, { deal: d2, version: 2, earlier: true }]);
    await picked();
    expect(keys().size).toBe(2);
  });

  /** Mutation: a refusal leaves the press that went out. */
  it.each([[403, "x"], [404, "quote_not_found"], [422, "discount_needs_approval"]])("a plain %s ends the press", async (status, code) => {
    const { land } = await slow(refusal(status, code));
    await land();
    const later = await picked();
    expect([keys().size, later.get().words]).toEqual([2, ""]);
  });

  /** Mutation: the late refusal of the first card ends the press of the second one. */
  it("a late refusal of the first card keeps the lost press of the second one", async () => {
    const { land } = await slow(refusal(403, "x"));
    const later = await picked();
    script.push(LOST());
    await later.make("new");
    await land();
    await picked();
    expect(keys().size).toBe(1);
  });

  /** Mutation: a plain refusal after "Try again" ends a press whose first write can still land. */
  it("a refusal after a lost write keeps the press", async () => {
    const store = await picked();
    script.push(LOST(), looked(), refusal(403, "x"));
    await store.make("new");
    await store.again();
    await store.make("new");
    expect(store.get().words).toBe(`${NEXT_DOUBT} ${NEXT_NO_RIGHT}`);
    closeCard(store);
    await picked();
    expect(keys().size).toBe(1);
  });

  /** Mutations: two refusals leave the press; Cancel then claims a lost answer. */
  it.each([[0, 1], [1, 0]])("two plain refusals end the press, in the order %i, %i", async (...order) => {
    const first = await slow(refusal(403, "x"));
    const later = await picked();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(refusal(403, "x"));
    const write = later.make("new");
    const answers = [first.land, async () => (go(), await write)];
    for (const i of order) await answers[i]();
    hold = undefined;
    expect(later.get().words).toBe(NEXT_NO_RIGHT);
    later.close();
    expect(later.get()).toEqual(NEXT_FIRST);
    await picked();
    expect(keys().size).toBe(2);
  });

  /** Mutation: a refused look ends a press whose write is still on its way. */
  it("a refused look keeps the press of a write on its way, and Cancel claims nothing", async () => {
    const { land } = await slow(json(201, MADE));
    const later = await picked(refusal(409, "too_many_quotes"));
    later.close();
    expect(later.get()).toEqual(NEXT_FIRST);
    await land();
    await picked(json(200, { made: MADE, draft: null }));
    expect(keys().size).toBe(1);
  });

  /** A second card writes while the first write is out. `go` lets its answer come. */
  async function second(reply: Response) {
    const store = await picked();
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(reply);
    const write = store.make("old");
    hold = undefined;
    return { store, land: async () => (go(), await write) };
  }

  /** Mutation: a plain refusal ends the press while another write is out. */
  it("a refusal of the second write keeps the press of the first one", async () => {
    const first = await slow(json(201, MADE));
    const later = await second(refusal(403, "x"));
    await later.land();
    await first.land();
    await picked(json(200, { made: MADE, draft: null }));
    expect(keys().size).toBe(1);
  });

  /** Mutation: the prices of the second answer seem to be in the quote of the first one. */
  it("a second write during the first one says that an earlier press made the quote", async () => {
    const first = await slow(json(201, MADE));
    const later = await second(json(200, MADE));
    await later.land();
    expect(later.store.get().copied).toEqual({ deal: d2, version: 2, earlier: true });
    // The member knows of the quote, so the late answer of the first card keeps nothing.
    await first.land();
    await picked();
    expect(keys().size).toBe(2);
  });

  /** Mutations: a deleted quote still counts as made; a write with an answer still counts as on its way. */
  it("a copy that somebody deleted leaves no words behind", async () => {
    const { land } = await slow(json(201, MADE));
    await land();
    const later = await picked();
    script.push(json(201, { ...MADE, version: 3 }));
    await later.make("old");
    expect(later.get().copied).toEqual({ deal: d2, version: 3, earlier: false });
    const { land: again } = await slow(json(201, MADE));
    await again();
    const last = await picked();
    last.close();
    expect(last.get()).toEqual(NEXT_FIRST);
    await picked();
    expect(keys().size).toBe(3);
  });

  /** Mutations: a key of another quote stays; a proof that nothing was made leaves the doubt. */
  it.each([["idem_key_used", 2], ["too_many_quotes", 1]])("a look with %s during a write", async (code, count) => {
    await slow(json(201, MADE));
    const lostOne = await second(json(200, MADE));
    const third = await picked();
    script.push(LOST(), refusal(409, code));
    await third.make("new");
    expect(third.get().words).toBe(NEXT_UNSURE);
    await third.again();
    expect(third.get().words).toBe("Words of the gateway.");
    third.close();
    expect(third.get()).toEqual(NEXT_FIRST);
    await picked();
    expect(keys().size).toBe(count);
    await lostOne.land();
  });

  /** Mutation: a refusal of one press ends the newer press of another card. */
  it("two cards with two keys do not end the press of each other", async () => {
    const [one, two] = [await picked(), await picked()];
    script.push(LOST(), refusal(422, "day_not_today"));
    await one.make("new");
    await two.again();
    await picked();
    expect([keys().size, sent.at(-1)!.body.idem_key]).toEqual([2, sent[0].body.idem_key]);
  });

  /** Mutation: the look after "something changed" goes out under the next account. */
  it("sends no key of the earlier account", async () => {
    bindPresses("asha@example.com", "o1");
    const { store, land } = await slow(refusal(409, "quote_not_as_shown"));
    bindPresses("asha@example.com", "o2");
    await land();
    expect([sent.length, store.get().words, store.get().busy]).toEqual([2, NEXT_LEFT, null]);
    bindPresses("asha@example.com", "o1");
  });
});

describe("a copy", () => {
  /** Mutations: the look of the first deal draws under the second; one key for two deals. */
  it("asks for the deal first, and another deal is another press", async () => {
    const store = card("q1");
    store.start("copy");
    await tick();
    expect(sent).toEqual([]);
    let go = () => {};
    hold = new Promise((r) => (go = r));
    script.push(looked(draft({ seen: "first" })), looked(draft({ seen: "second" })));
    store.pick({ id: "d2", name: "Harbour office" });
    store.pick({ id: "d3", name: "Mill showroom" });
    go();
    await tick();
    expect([store.get().draft?.seen, keys().size, sent.map((s) => s.body.deal_id), sent[1].path]).toEqual(["second", 2, ["d2", "d3"], "/quotes/q1/copy"]);
    script.push(json(201, { ...MADE, version: 5 }));
    await store.make("new");
    expect(store.get()).toEqual({ ...NEXT_FIRST, copied: { deal: { id: "d3", name: "Mill showroom" }, version: 5, earlier: false } });
    expect([told.copied.mock.calls.length, told.arrived.mock.calls.length]).toEqual([1, 0]);
  });
});

/** Mutation: a second look at the first deal gets a new key, and makes a second quote. */
it("a lost copy keeps its key over another deal and over the next version", async () => {
  const store = card("q1");
  const d2 = { id: "d2", name: "Harbour office" };
  store.start("copy");
  script.push(looked());
  store.pick(d2);
  await tick();
  script.push(LOST());
  await store.make("new");
  const key = sent[0].body.idem_key;
  script.push(looked());
  store.pick({ id: "d3", name: "Mill showroom" });
  await tick();
  expect(sent.at(-1)!.body.idem_key).not.toBe(key);
  store.close();
  script.push(looked());
  store.start("next");
  await tick();
  expect(sent.at(-1)!.body).not.toHaveProperty("deal_id");
  store.close();
  store.start("copy");
  script.push(json(200, { made: { ...MADE, version: 7 }, draft: null }));
  store.pick(d2);
  await tick();
  expect([sent.at(-1)!.body.idem_key, store.get().copied]).toEqual([key, { deal: d2, version: 7, earlier: true }]);
});

it("a deal in another currency says why, and Try again does not help", async () => {
  const store = card("q1");
  store.start("copy");
  script.push(refusal(409, "copy_other_currency", "This quote is in INR and that deal is in USD."));
  store.pick({ id: "d2", name: "Harbour office" });
  await tick();
  expect([store.get().words, store.get().again, store.get().draft]).toEqual(["This quote is in INR and that deal is in USD.", false, null]);
});

it("shows only the lines that differ", () => {
  const two = draft({
    notes: [{ changed: [], gone: false }, { changed: ["price", "unit"], gone: false }, { changed: [], gone: true }, { changed: [], gone: false }],
    old: { ...side(null), lines: [line("1.00"), line("2.00"), line(null), { kind: "note", text: "x" }] },
    new: { ...side(null), lines: [line("1.00"), line("3.00"), line(null), { kind: "note", text: "x" }] },
  });
  expect(differences(two).map((d) => [d.at, d.changed, d.gone, d.now.price])).toEqual([[1, ["price", "unit"], false, "3.00"], [2, [], true, null]]);
});
