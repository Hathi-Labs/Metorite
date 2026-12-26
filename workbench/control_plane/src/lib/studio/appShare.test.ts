/**
 * The flow of the tab "Who can open it" (SHARE-3a-2a, task 6861). The answers are real ones of the gateway.
 *
 * Mutation 1: send the share again after a 409. "a 409" turns red.
 * Mutation 2: skip the second check of a removal. "a removal checks again" turns red.
 * Mutation 3: put the address in the path of the DELETE. "a removal" turns red.
 * Mutation 4: send again after a lost answer. "a lost answer" turns red.
 * Mutation 5: drop the `busy` guard of `press`. "a double press" turns red.
 * Mutation 6: do not read after an act. "a share" turns red.
 * Mutation 7: stay on the page after a 422 of the cursor. "a cursor" turns red.
 */
import { describe, expect, it } from "vitest";

import { peek, put } from "@/lib/dataCache";

import real from "./__fixtures__/appShare.json";
import { REFUSED_SHARE_WORDS, SIGNED_OUT_WORDS } from "./appAccess";
import { type ShareView, createShareFlow } from "./appShare";
import {
  ASK_FAILED_WORDS, CHECK_FAILED_WORDS, KEEP_FAILED_WORDS, KEPT_WORDS, MOVED_WORDS, NOBODY_WORDS, NO_ACCOUNT_WORDS, NO_COPY_WORDS, NOTHING_SENT_WORDS, NOT_REMOVED_YET_WORDS, NOT_SHARED_YET_WORDS, NOT_THERE_WORDS,
  OTHER_SHARER_WORDS, RESTORED_WORDS, UNSURE_FIX_WORDS, UNSURE_SHARE_WORDS, YOURSELF_WORDS,
} from "./appShareModel";
import { lifetimeKey } from "./packageLifetime";

type Reply = { status: number; body: unknown } | "drop";
const K = "@kiteandco.example";
const PRIYA = { email: `priya${K}`, name: "Priya Nair" };
const ROHAN = { email: `rohan${K}`, name: "Rohan Mehta" };
const ROHAN_ID = real.unshareRole.body.people[0].user_id;
const shared = { ...real.shareNew, body: { ...real.shareNew.body, asked: [{ ...real.shareNew.body.asked[0], people: [{ ...real.shareNew.body.asked[0].people[0], shared: true }] }] } };
const moved = { ...real.shareNew, body: { ...real.shareNew.body, version: 2, share_hash: "a".repeat(64) } };
const no = (status: number, code: string, more: object = {}): Reply => ({ status, body: { detail: { code, message: "x", ...more } } });

/** A gateway with one queue for each call. The last answer of a queue stays. A call with no queue fails the test. */
function gateway(replies: Record<string, Reply[]>) {
  const calls: { key: string; body?: unknown }[] = [];
  const all: Record<string, Reply[]> = { "GET /audience": [real.people], ...replies };
  const fetchImpl = (async (input: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${String(input).replace(/^\/api\/studio\/packages\/[^/]+/, "")}`;
    calls.push({ key, ...(init?.body ? { body: JSON.parse(String(init.body)) } : {}) });
    const queue = all[key];
    if (!queue) throw new Error(`no answer for ${key}`);
    const r = queue.length > 1 ? queue.shift()! : queue[0];
    if (r === "drop") throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(r.body), { status: r.status });
  }) as unknown as typeof fetch;
  return { calls, fetchImpl, keys: () => calls.map((c) => c.key), count: (key: string) => calls.filter((c) => c.key === key).length };
}
async function open(replies: Record<string, Reply[]> = {}) {
  const g = gateway(replies);
  const seen: ShareView[] = [];
  const flow = createShareFlow("p1", { onChange: (v) => seen.push(v), fetchImpl: g.fetchImpl });
  await flow.read(null);
  g.calls.length = 0;
  return { ...g, flow, seen, told: () => flow.view().acts, step: () => flow.view().step };
}
const CHECK = "POST /share/check", SHARE = "POST /share", GONE = `DELETE /share/${ROHAN_ID}`, LIST = "GET /audience";
const OK: Reply = { status: 200, body: { people: [PRIYA.email] } };

describe("a share", () => {
  it("the first press checks, the second one sends the version and the hash, then the list reads again", async () => {
    const g = await open({ [CHECK]: [real.shareNew], [SHARE]: [OK] });
    await g.flow.start("share", PRIYA);
    expect(g.calls).toEqual([{ key: CHECK, body: { act: "share", people: [PRIYA.email] } }]);
    expect(g.step()).toMatchObject({ kind: "card", lead: null });
    await g.flow.press();
    expect(g.calls[1]).toEqual({ key: SHARE, body: { people: [PRIYA.email], version: 1, share_hash: real.shareNew.body.share_hash } });
    expect(g.keys()).toEqual([CHECK, SHARE, LIST]);
    expect(g.flow.view()).toMatchObject({ busy: false, step: { kind: "pick" }, notice: "Priya Nair has your share now. Metorite sent no message." });
    expect(g.told()).toBe(1);
  });
  it("a double press sends one share", async () => {
    const g = await open({ [CHECK]: [real.shareNew], [SHARE]: [OK] });
    await Promise.all([g.flow.start("share", PRIYA), g.flow.start("share", PRIYA)]);
    await Promise.all([g.flow.press(), g.flow.press()]);
    expect([g.count(CHECK), g.count(SHARE)]).toEqual([1, 1]);
  });
  it.each([["consent_changed", real.moved], ["version_changed", real.versionMoved]])("a 409 %s gives a new card and sends nothing again", async (_code, reply) => {
    const g = await open({ [CHECK]: [real.shareNew, moved], [SHARE]: [reply, OK] });
    await g.flow.start("share", PRIYA);
    await g.flow.press();
    expect(g.keys()).toEqual([CHECK, SHARE, CHECK]);
    expect(g.step()).toMatchObject({ kind: "card", lead: MOVED_WORDS, card: { version: 2 } });
    expect(g.told()).toBe(0);
    await g.flow.press();
    expect(g.calls[3].body).toMatchObject({ version: 2, share_hash: "a".repeat(64) });
  });
  it("a lost answer: the flow reads what stands, and sends nothing", async () => {
    const worked = await open({ [CHECK]: [real.shareNew, shared], [SHARE]: ["drop"] });
    await worked.flow.start("share", PRIYA);
    await worked.flow.press();
    expect(worked.count(SHARE)).toBe(1);
    expect(worked.flow.view().notice).toContain("has your share now");
    const failed = await open({ [CHECK]: [real.shareNew], [SHARE]: ["drop"] });
    await failed.flow.start("share", PRIYA);
    await failed.flow.press();
    expect(failed.step()).toMatchObject({ kind: "card", lead: NOT_SHARED_YET_WORDS });
    expect(failed.count(SHARE)).toBe(1);
  });
  it("a lost answer and a lost check: not known, and a press checks again", async () => {
    const g = await open({ [CHECK]: [real.shareNew, "drop", shared], [SHARE]: ["drop"] });
    await g.flow.start("share", PRIYA);
    await g.flow.press();
    expect(g.step()).toMatchObject({ kind: "again", settle: true, words: UNSURE_SHARE_WORDS });
    await g.flow.again();
    expect(g.flow.view()).toMatchObject({ step: { kind: "pick" }, notice: expect.stringContaining("has your share now") });
    expect(g.count(SHARE)).toBe(1);
  });
  it("a share that is there already cannot be pressed", async () => {
    const g = await open({ [CHECK]: [real.already] });
    await g.flow.start("share", ROHAN);
    await g.flow.press();
    expect(g.keys()).toEqual([CHECK]);
  });
  it("Cancel leaves the card, and a late check changes nothing", async () => {
    const g = await open({ [CHECK]: [real.shareNew] });
    const run = g.flow.start("share", PRIYA);
    g.flow.cancel();
    await run;
    expect(g.step()).toEqual({ kind: "pick" });
  });
  it("a check that fails says so, and another press reads", async () => {
    const g = await open({ [CHECK]: ["drop", real.shareNew] });
    await g.flow.start("share", PRIYA);
    expect(g.step()).toMatchObject({ kind: "again", settle: false, words: CHECK_FAILED_WORDS });
    await g.flow.again();
    expect(g.step().kind).toBe("card");
  });
});

describe("a removal", () => {
  it("checks again before the DELETE, and the path has the id and no address", async () => {
    const g = await open({ [CHECK]: [real.unshareRole], [GONE]: [{ status: 200, body: { removed: true } }] });
    await g.flow.start("unshare", ROHAN);
    await g.flow.press();
    expect(g.keys()).toEqual([CHECK, CHECK, GONE, LIST]);
    expect(g.keys().join()).not.toContain("@");
    expect(g.flow.view()).toMatchObject({ step: { kind: "pick" }, notice: "Your share with Rohan Mehta is gone." });
    expect(g.told()).toBe(1);
  });
  it("a card that changed shows again, and nothing goes", async () => {
    const other = { ...real.unshareRole, body: { ...real.unshareRole.body, share_hash: "b".repeat(64) } };
    const g = await open({ [CHECK]: [real.unshareRole, other] });
    await g.flow.start("unshare", ROHAN);
    await g.flow.press();
    expect(g.keys()).toEqual([CHECK, CHECK]);
    expect(g.step()).toMatchObject({ kind: "card", lead: MOVED_WORDS, card: { hash: "b".repeat(64) } });
  });
  it("a refusal of the second check stops the removal", async () => {
    const g = await open({ [CHECK]: [real.unshareRole, { status: 403, body: { detail: "x" } }] });
    await g.flow.start("unshare", ROHAN);
    await g.flow.press();
    expect(g.keys()).toEqual([CHECK, CHECK]);
    expect(g.step()).toEqual({ kind: "stopped", words: REFUSED_SHARE_WORDS });
  });
  it("a share of an account with no id sends no DELETE", async () => {
    const b = real.unshareRole.body;
    const none = { status: 200, body: { ...b, asked: [{ ...b.asked[0], people: [{ ...b.asked[0].people[0], user_id: null, active: false }] }] } };
    const g = await open({ [CHECK]: [none] });
    await g.flow.start("unshare", ROHAN);
    await g.flow.press();
    expect(g.keys()).toEqual([CHECK, CHECK]);
    expect(g.step()).toMatchObject({ kind: "refused", words: NO_ACCOUNT_WORDS, offer: null });
  });
  it("another tab took it back already: the end is the same, and the list reads", async () => {
    const g = await open({ [CHECK]: [real.unshareRole, real.unshareNobody] });
    await g.flow.start("unshare", ROHAN);
    await g.flow.press();
    expect(g.keys()).toEqual([CHECK, CHECK, LIST]);
    expect(g.flow.view().notice).toBe("Your share with Rohan Mehta is gone.");
  });
  it("a lost answer never sends the DELETE again", async () => {
    const lost = await open({ [CHECK]: [real.unshareRole], [GONE]: ["drop"] });
    await lost.flow.start("unshare", ROHAN);
    await lost.flow.press();
    expect(lost.step()).toMatchObject({ kind: "card", lead: NOT_REMOVED_YET_WORDS });
    const worked = await open({ [CHECK]: [real.unshareRole, real.unshareRole, real.unshareNobody], [GONE]: ["drop"] });
    await worked.flow.start("unshare", ROHAN);
    await worked.flow.press();
    expect(worked.step()).toEqual({ kind: "pick" });
    expect([lost.count(GONE), worked.count(GONE)]).toEqual([1, 1]);
    const before = await open({ [CHECK]: [real.unshareRole, "drop"] });
    await before.flow.start("unshare", ROHAN);
    await before.flow.press();
    expect(before.step()).toMatchObject({ kind: "card", lead: NOTHING_SENT_WORDS });
    expect(before.count(GONE)).toBe(0);
  });
});

describe("a refusal", () => {
  const refused = async (reply: Reply, more: Record<string, Reply[]> = {}) => {
    const g = await open({ [CHECK]: [reply], ...more });
    await g.flow.start("share", PRIYA);
    return g;
  };
  it.each<[string, Reply, object]>([
    ["a person who left", real.nobody, { kind: "refused", words: NOBODY_WORDS, offer: null }],
    ["the own address", no(422, "own_address"), { kind: "refused", words: YOURSELF_WORDS }],
    ["the share of another person", no(409, "shared_by_another_owner"), { kind: "refused", words: OTHER_SHARER_WORDS, offer: null }],
    ["an app with no version", no(409, "not_published"), { kind: "refused", words: "Publish the app first. Then you can share it." }],
    ["no right", { status: 403, body: { detail: "x" } }, { kind: "stopped", words: REFUSED_SHARE_WORDS }],
    ["an app that is gone", { status: 404, body: { detail: "x" } }, { kind: "stopped" , words: NOT_THERE_WORDS }],
    ["a session that ended", { status: 401, body: { error: "x" } }, { kind: "stopped", words: SIGNED_OUT_WORDS }],
    ["a code of a later server", no(409, "new_code"), { kind: "again", words: CHECK_FAILED_WORDS }],
  ])("%s", async (_name, reply, want) => expect((await refused(reply)).step()).toMatchObject(want));

  it("not kept: Keep, then the card", async () => {
    const g = await open({ [CHECK]: [real.notKept, real.shareNew], [LIST]: [real.notKeptAudience, real.people], "POST /keep": [{ status: 200, body: {} }] });
    await g.flow.start("share", PRIYA);
    expect(g.step()).toMatchObject({ kind: "refused", offer: "keep", words: expect.stringContaining("Keep it first") });
    await g.flow.fix("keep");
    expect(g.step().kind).toBe("card");
    expect(g.count(SHARE)).toBe(0);
  });
  it("Keep from the list, and a Keep that fails", async () => {
    const g = await open({ [LIST]: [real.notKeptAudience], "POST /keep": ["drop", { status: 200, body: {} }] });
    await g.flow.fix("keep");
    expect(g.flow.view()).toMatchObject({ busy: false, problem: KEEP_FAILED_WORDS });
    await g.flow.fix("keep");
    expect(g.flow.view()).toMatchObject({ busy: false, problem: null, notice: KEPT_WORDS });
    // The act ends after the list reads again. Before, the focus went to a Keep button that the read then took away.
    const good = await open({ [LIST]: [real.notKeptAudience, real.people], "POST /keep": [{ status: 200, body: {} }] });
    await good.flow.fix("keep");
    const end = good.seen.find((v) => v.notice === KEPT_WORDS)!;
    expect([end.busy, end.reading, end.found]).toEqual([false, false, good.flow.view().found]);
  });
  it("a Keep or a Restore whose answer was lost, and that did save, says so and offers nothing again", async () => {
    const keep = await open({ [LIST]: [real.notKeptAudience, real.people], "POST /keep": ["drop"] });
    await keep.flow.fix("keep");
    expect(keep.flow.view()).toMatchObject({ busy: false, problem: null, notice: KEPT_WORDS });
    const back = await open({ [LIST]: [real.archivedAudience, real.notKeptAudience], "GET /lifetime": [real.archivedLife], "POST /restore": ["drop"] });
    await back.flow.fix("restore");
    expect(back.flow.view()).toMatchObject({ busy: false, problem: null, notice: RESTORED_WORDS, archived: null });
    // Another tab restored it first: a real refusal, and the same end.
    const tab = await open({ [LIST]: [real.archivedAudience, real.notKeptAudience], "GET /lifetime": [real.archivedLife], "POST /restore": [no(409, "state_refused")] });
    await tab.flow.fix("restore");
    expect(tab.flow.view()).toMatchObject({ problem: null, notice: RESTORED_WORDS });
  });
  it("a Restore that comes too late gives the reason of the server", async () => {
    const late: Reply = { status: 409, body: { detail: { code: "restore_closed", message: "The time to restore this install has ended." } } };
    const g = await open({ [LIST]: [real.archivedAudience], "GET /lifetime": [real.archivedLife], "POST /restore": [late] });
    await g.flow.fix("restore");
    expect(g.flow.view()).toMatchObject({ busy: false, problem: "The time to restore this install has ended.", notice: null });
  });
  it("a Keep of an app that somebody archived meanwhile leaves the card, and the block says what stands", async () => {
    const g = await open({ [CHECK]: [real.notKept], [LIST]: [real.notKeptAudience, real.archivedAudience], "GET /lifetime": [real.archivedLife], "POST /keep": [no(409, "state_refused")] });
    await g.flow.start("share", PRIYA);
    await g.flow.fix("keep");
    expect(g.flow.view()).toMatchObject({ busy: false, step: { kind: "pick" }, problem: null, notice: null, archived: { until: expect.any(String) } });
  });
  it.each([[401, SIGNED_OUT_WORDS], [403, REFUSED_SHARE_WORDS], [404, NOT_THERE_WORDS]])("a %s on Keep, Restore or the ask stops the window with its reason", async (status, words) => {
    const bad: Reply = { status, body: { detail: "x" } };
    const g = await open({ [LIST]: [real.notKeptAudience], "POST /keep": [bad] });
    await g.flow.fix("keep");
    expect(g.flow.view()).toMatchObject({ busy: false, step: { kind: "stopped", words } });
    const ask = await refused(real.codeWaits, { "POST /versions/1/approval": [bad] });
    await ask.flow.fix("approval");
    expect(ask.flow.view()).toMatchObject({ busy: false, step: { kind: "stopped", words } });
  });
  it("a failed read of the end date is not known, and never a copy that is gone or paused", async () => {
    for (const bad of ["drop", { status: 503, body: {} }] as Reply[]) {
      const g = await open({ [LIST]: [real.archivedAudience], "GET /lifetime": [bad, real.archivedLife] });
      expect(g.flow.view().archived).toBe("unknown");
      await g.flow.read();
      expect(g.flow.view().archived).toEqual({ until: expect.any(String) });
      expect((await refused(real.archived, { "GET /lifetime": [bad] })).step()).toMatchObject({ kind: "again", words: CHECK_FAILED_WORDS });
    }
    const none = await open({ [LIST]: [real.archivedAudience], "GET /lifetime": [{ status: 200, body: { install: null } }] });
    expect(none.flow.view().archived).toBeNull();
    expect((await refused(real.archived, { "GET /lifetime": [{ status: 200, body: { install: null } }] })).step()).toMatchObject({ kind: "refused", words: NO_COPY_WORDS });
  });
  it.each(["org", "group"])("with a %s install, a refusal speaks of the own copy", async (kind) => {
    const wide = { ...real.teamPeople.body.installs[1], scope_kind: kind };
    const kept = { status: 200, body: { ...real.notKeptAudience.body, installs: [...real.notKeptAudience.body.installs, wide] } };
    expect((await refused(real.notKept, { [LIST]: [kept] })).step()).toMatchObject({ offer: "keep", words: expect.stringMatching(/^Your own copy of this app ends on/) });
    const old = { status: 200, body: { ...real.archivedAudience.body, installs: [wide] } };
    expect((await refused(real.archived, { [LIST]: [old], "GET /lifetime": [real.archivedLife] })).step()).toMatchObject({ offer: "restore", words: expect.stringMatching(/^Your own copy of this app is archived/) });
  });
  it("an archived app offers Restore, and an app that is paused for the reader does not", async () => {
    const yes = await refused(real.archived, { "GET /lifetime": [real.archivedLife] });
    expect(yes.step()).toMatchObject({ kind: "refused", offer: "restore" });
    const as = (state: string) => ({ "GET /lifetime": [{ ...real.archivedLife, body: { install: { ...real.archivedLife.body.install, state } } }] });
    expect((await refused(real.archived, as("paused"))).step()).toMatchObject({ kind: "refused", offer: null, words: "Your own copy of this app is paused, so you cannot share it now." });
    // The copy came back between the two answers. Another press reads again.
    expect((await refused(real.archived, as("active"))).step()).toMatchObject({ kind: "again", words: CHECK_FAILED_WORDS });
  });
  it("the audience of an archived app names the last day of a restore", async () => {
    const g = await open({ [LIST]: [real.archivedAudience], "GET /lifetime": [real.archivedLife] });
    expect(g.flow.view().archived).toEqual({ until: real.archivedLife.body.install.restore_until });
  });
  it("somebody approved the version meanwhile: the card comes, and nobody is asked again", async () => {
    const g = await open({ [CHECK]: [real.codeWaits, real.shareNew], "POST /versions/1/approval": [no(409, "review_conflict", { review_status: "approved" })] });
    await g.flow.start("share", PRIYA);
    await g.flow.fix("approval");
    expect(g.step()).toMatchObject({ kind: "card", lead: null });
  });
  it("code with no approval: ask one time, and say that it waits", async () => {
    const ASK = "POST /versions/1/approval";
    const g = await refused(real.codeWaits, { [ASK]: ["drop", { status: 200, body: {} }] });
    expect(g.step()).toMatchObject({ kind: "refused", offer: "approval", version: 1 });
    await g.flow.fix("approval");
    expect(g.flow.view()).toMatchObject({ busy: false, problem: ASK_FAILED_WORDS });
    await g.flow.fix("approval");
    expect(g.step()).toMatchObject({ offer: null, words: "We asked for the approval of version 1. Share the app when it is approved." });
    for (const state of ["pending", "rejected"]) expect((await refused(no(409, "approval_required", { version: 1, review_status: state }))).step()).toMatchObject({ offer: null });
  });
});

describe("an answer that nobody read", () => {
  it.each(["keep", "restore"] as const)("%s with a lost answer and a lost read is not known, and a read clears the words", async (offer) => {
    const start = offer === "keep" ? real.notKeptAudience : real.archivedAudience;
    for (const bad of ["drop", { status: 502, body: {} }] as Reply[]) {
      const g = await open({ [LIST]: [start, "drop", start], "GET /lifetime": [real.archivedLife], [`POST /${offer}`]: [bad] });
      await g.flow.fix(offer);
      expect(g.flow.view()).toMatchObject({ busy: false, old: true, problem: UNSURE_FIX_WORDS, notice: null });
      await g.flow.read();
      expect(g.flow.view()).toMatchObject({ old: false, problem: null });
    }
  });
  it("a Restore with a lost answer and a failed read of the own copy is not known", async () => {
    const g = await open({ [LIST]: [real.archivedAudience], "GET /lifetime": [real.archivedLife, "drop"], "POST /restore": ["drop"] });
    await g.flow.fix("restore");
    expect(g.flow.view()).toMatchObject({ busy: false, archived: "unknown", problem: UNSURE_FIX_WORDS });
  });
  it("a refusal of the server is known, also when no read follows", async () => {
    const late: Reply = { status: 409, body: { detail: { code: "restore_closed", message: "The time to restore this install has ended." } } };
    const g = await open({ [LIST]: [real.archivedAudience, "drop"], "GET /lifetime": [real.archivedLife], "POST /restore": [late] });
    await g.flow.fix("restore");
    expect(g.flow.view().problem).toBe("The time to restore this install has ended.");
  });
  it("a Keep that saved behind a lost answer drops both caches of the app", async () => {
    const keys = [lifetimeKey("p1"), "studio:package-preview:pkg:p1"];
    for (const k of keys) put(k, 1);
    const g = await open({ [LIST]: [real.notKeptAudience, real.people], "POST /keep": ["drop"] });
    await g.flow.fix("keep");
    expect(keys.map((k) => peek(k))).toEqual([undefined, undefined]);
  });
});

describe("a flow that is busy, or behind", () => {
  /** A gateway that holds each answer of one call until `release`. */
  const held = async (key: string, replies: Record<string, Reply[]>) => {
    const g = gateway(replies);
    let release = () => {};
    const gate = new Promise<void>((ok) => { release = ok; });
    const flow = createShareFlow("p1", { onChange: () => {}, fetchImpl: (async (input: string, init?: RequestInit) => {
      const answer = await g.fetchImpl(input, init);
      if (`${init?.method ?? "GET"} ${input}`.endsWith(key)) await gate;
      return answer;
    }) as unknown as typeof fetch });
    await flow.read(null);
    return { ...g, flow, release };
  };
  it("Cancel, Try again and Keep do nothing while a share runs", async () => {
    const g = await held("/share", { [CHECK]: [real.shareNew], [SHARE]: [OK] });
    await g.flow.start("share", PRIYA);
    const run = g.flow.press();
    const n = g.calls.length;
    g.flow.cancel();
    await g.flow.again();
    await g.flow.fix("keep");
    expect([g.flow.view().busy, g.flow.view().step.kind, g.calls.length]).toEqual([true, "card", n]);
    g.release();
    await run;
    expect(g.flow.view().notice).toContain("has your share now");
  });
  it("one press of Keep sends one, and a double press of Check again reads once", async () => {
    const g = await open({ [LIST]: [real.notKeptAudience, real.people], "POST /keep": [{ status: 200, body: {} }] });
    await Promise.all([g.flow.fix("keep"), g.flow.fix("keep")]);
    expect(g.count("POST /keep")).toBe(1);
    const lost = await open({ [CHECK]: [real.shareNew, "drop", shared], [SHARE]: ["drop"] });
    await lost.flow.start("share", PRIYA);
    await lost.flow.press();
    await Promise.all([lost.flow.again(), lost.flow.again()]);
    expect(lost.count(CHECK)).toBe(3);
  });
  it("a page answer that comes late never covers a newer read", async () => {
    const id = "e931faa4-d292-42e3-bcc8-984989ff359f";
    const g = await held(`after=${id}`, { [`GET /audience?after=${id}`]: [real.teamPeople] });
    const late = g.flow.read(id);
    await g.flow.read(null);
    g.release();
    await late;
    expect(g.flow.view()).toMatchObject({ after: null, reading: false, found: { data: { people: [{ name: "Karthik Iyer" }, { name: "Rohan Mehta" }, { name: "Vikram Das" }] } } });
  });
  it("a page with nobody left starts again at the first one", async () => {
    const id = "e931faa4-d292-42e3-bcc8-984989ff359f";
    const g = await open({ [`GET /audience?after=${id}`]: [{ status: 200, body: { ...real.people.body, people: [] } }] });
    await g.flow.read(id);
    expect(g.keys()).toEqual([`GET /audience?after=${id}`, LIST]);
    expect(g.flow.view().after).toBeNull();
    expect(g.flow.view().found).toMatchObject({ data: { people: [{}, {}, {}] } });
  });
});

describe("the list", () => {
  it("a cursor goes in `after`, and a cursor that is bad starts at the first page", async () => {
    const id = "e931faa4-d292-42e3-bcc8-984989ff359f";
    const next = { ...real.people, body: { ...real.people.body, next_after: id, people_more: 1 } };
    const g = await open({ [LIST]: [next], [`GET /audience?after=${id}`]: [real.people, real.badCursor] });
    await g.flow.read(id);
    expect(g.flow.view().after).toBe(id);
    await g.flow.read();
    expect(g.keys()).toEqual([`GET /audience?after=${id}`, `GET /audience?after=${id}`, LIST]);
    expect(g.flow.view()).toMatchObject({ after: null, old: false });
  });
  it("a read that fails after a share keeps the list, and says that it is old", async () => {
    const g = await open({ [CHECK]: [real.shareNew], [SHARE]: [OK], [LIST]: [real.people, "drop", real.people] });
    await g.flow.start("share", PRIYA);
    await g.flow.press();
    expect(g.flow.view()).toMatchObject({ old: true, reading: false, found: { kind: "ok" }, notice: expect.stringContaining("has your share now") });
    await g.flow.read();
    expect(g.flow.view().old).toBe(false);
  });
  it("a window that is closed gets no answer", async () => {
    const g = await open({ [CHECK]: [real.shareNew], [SHARE]: [OK] });
    await g.flow.start("share", PRIYA);
    const run = g.flow.press();
    const n = g.seen.length;
    g.flow.dispose();
    await run;
    expect([g.seen.length, g.told()]).toEqual([n, 0]);
  });
});
