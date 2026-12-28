/**
 * The flow of a share with a team or with everyone (SHARE-3a-2b, task 6862), through the one flow of the window.
 *
 * Mutation 1: send the POST again after a 409. "the terms changed" turns red.
 * Mutation 2: read the roles as empty after a failed read. "a role that did not read" turns red.
 * Mutation 3: say "gone" for a lost DELETE with no read. "a lost removal" turns red.
 * Mutation 4: raise `acts` before the read of the audience. "the list reads first" turns red.
 * Mutation 5: treat a 202 as an install. "a 202" turns red.
 */
import { describe, expect, it } from "vitest";

import real from "./__fixtures__/appShare.json";
import { REFUSED_SHARE_WORDS } from "./appAccess";
import { PUBLISH_THEN_SHARE } from "./appAccessModel";
import type { PlaceStep } from "./appPlace";
import { PLACE_LOST_WORDS, PLACE_UNSURE_WORDS, TEAM_GONE_WORDS, pendingWords } from "./appPlaceModel";
import { type ShareView, createShareFlow } from "./appShare";
import { CHECK_FAILED_WORDS, MOVED_WORDS, NOT_THERE_WORDS, approvalWords, askedWords } from "./appShareModel";

type Reply = { status: number; body: unknown } | "drop";
const TEAM = { scope: "group:operations", name: "Operations" }, ALL = { scope: "org", name: null };
const terms = (over: object = {}): Reply => ({ status: 200, body: { scope_kind: "group", scope: "group:operations", version: 2, installed_version: null, consent: { reads: [] },
  consent_hash: "h1", widens: null, copy_blocked: [], apps: {}, files_sha256: null, ...over } });
const roles = (map: object, over: object = {}): Reply => ({ status: 200, body: { scope: "x", version: 1, roles: ["manager"], role_map: map, map_hash: "a".repeat(64), gone: [], can: {}, core: false, changed: [], reach: {}, ...over } });
const no = (status: number, code: string, more: object = {}): Reply => ({ status, body: { detail: { code, message: `server: ${code}`, ...more } } });
const OFF: Reply = { status: 404, body: { detail: "Not Found" } };
const OK: Reply = { status: 201, body: { install: { version: 2 }, created: true } };
const row = (scope: string, over: object = {}) => ({ scope_kind: scope === "org" ? "org" : scope === "private" ? "private" : "group", scope, name: scope === "private" ? "You" : "Operations", version: 1, older_version: false, ends_at: null, shows_now: true, hidden_reason: null, ...over });
const list = (...installs: object[]): Reply => ({ status: 200, body: { ...real.people.body, installs } });
const own = row("private"), team = row("group:operations"), all = row("org");

const TERMS = "GET /install/consent", ADD = "POST /install", DROP = "DELETE /install", LIST = "GET /audience", ROLES = "GET /install/roles";
async function open(replies: Record<string, Reply[]>) {
  const calls: { key: string; scope: string | null; body?: Record<string, unknown> }[] = [];
  const queues: Record<string, Reply[]> = { [LIST]: [list(own)], [ROLES]: [OFF], ...replies };
  const fetchImpl = (async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://x");
    const key = `${init?.method ?? "GET"} ${url.pathname.replace(/^\/api\/studio\/packages\/[^/]+/, "")}`, scope = url.searchParams.get("scope");
    calls.push({ key, scope, ...(init?.body ? { body: JSON.parse(String(init.body)) } : {}) });
    const queue = queues[`${key} ${scope}`] ?? queues[key];
    if (!queue) throw new Error(`no answer for ${key} ${scope}`);
    const r = queue.length > 1 ? queue.shift()! : queue[0];
    if (r === "drop") throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(r.body), { status: r.status });
  }) as unknown as typeof fetch;
  const seen: ShareView[] = [];
  const flow = createShareFlow("p1", { onChange: (v) => seen.push(v), fetchImpl });
  await flow.read(null);
  calls.length = 0;
  return { flow, calls, seen, queues, step: () => flow.view().step as PlaceStep, count: (key: string) => calls.filter((c) => c.key === key).length };
}

describe("an add", () => {
  it("reads the terms, then sends the hash and the version of the terms on the screen", async () => {
    const w = await open({ [TERMS]: [terms()], [ADD]: [OK] });
    await w.flow.place("add", TEAM);
    expect(w.step()).toMatchObject({ kind: "place", phase: "ready", act: "add", version: 2 });
    expect(w.count(ADD)).toBe(0);
    w.queues[LIST] = [list(own, team)];
    await w.flow.press();
    expect(w.calls.find((c) => c.key === ADD)?.body).toEqual({ scope: "group:operations", consent_hash: "h1", version: 2 });
    expect(w.flow.view()).toMatchObject({ step: { kind: "pick" }, acts: 1, busy: false });
    expect(w.flow.view().notice).toContain("The team Operations has the app now.");
  });
  it("a double press sends one POST, and a person cannot start while a place is open", async () => {
    const w = await open({ [TERMS]: [terms()], [ADD]: [OK] });
    await w.flow.place("add", TEAM);
    await w.flow.start("share", { email: "a@b.example", name: null });
    expect(w.step().kind).toBe("place");
    await Promise.all([w.flow.press(), w.flow.press()]);
    expect(w.count(ADD)).toBe(1);
  });
  it("everyone: the card has the roles of each other way", async () => {
    const w = await open({ [LIST]: [list(own, team)], [TERMS]: [terms()], [`${ROLES} private`]: [roles({})], [`${ROLES} group:operations`]: [roles({ manager: ["a@b.example"] }, { core: true })] });
    await w.flow.place("add", ALL);
    expect(w.step()).toMatchObject({ phase: "ready", rolesOn: true, core: true, ways: [{ scope: "private", roles: [] }, { scope: "group:operations", roles: ["manager"] }] });
  });
  it("a role that did not read stops the card, and Try again reads all of it", async () => {
    const w = await open({ [TERMS]: [terms()], [ROLES]: ["drop", roles({})] });
    await w.flow.place("add", ALL);
    expect(w.step()).toMatchObject({ phase: "again", words: CHECK_FAILED_WORDS });
    await w.flow.press();
    expect(w.count(ADD)).toBe(0);
    await w.flow.again();
    expect(w.step().phase).toBe("ready");
  });
  it("the roles are off: the card is there, with no role", async () => {
    const w = await open({ [TERMS]: [terms()] });
    await w.flow.place("add", ALL);
    expect(w.step()).toMatchObject({ phase: "ready", rolesOn: false, ways: [] });
  });
  it("a 202 installs nothing, and the words say that it waits", async () => {
    const w = await open({ [TERMS]: [terms()], [ADD]: [{ status: 202, body: { install: null, created: false, review_status: "pending" } }] });
    await w.flow.place("add", ALL);
    await w.flow.press();
    expect(w.step()).toMatchObject({ phase: "waits", words: pendingWords("add", ALL, 2) });
    expect(w.flow.view()).toMatchObject({ acts: 0, notice: null, busy: false });
  });
  it.each(["consent_changed", "version_changed"])("the terms changed (%s): the new ones show, and nothing goes again without a press", async (code) => {
    const w = await open({ [TERMS]: [terms(), terms({ consent_hash: "h2", version: 3 })], [ADD]: [no(409, code), OK] });
    await w.flow.place("add", TEAM);
    await w.flow.press();
    expect(w.count(ADD)).toBe(1);
    expect(w.step()).toMatchObject({ phase: "ready", words: MOVED_WORDS, version: 3, answer: { consent_hash: "h2" } });
    await w.flow.press();
    expect(w.calls.filter((c) => c.key === ADD).at(-1)?.body).toMatchObject({ consent_hash: "h2", version: 3 });
  });
  it("a lost answer: the flow reads what stands, and sends nothing", async () => {
    const w = await open({ [TERMS]: [terms(), terms({ installed_version: 2 })], [ADD]: ["drop"] });
    await w.flow.place("add", TEAM);
    await w.flow.press();
    expect(w.count(ADD)).toBe(1);
    expect(w.flow.view()).toMatchObject({ step: { kind: "pick" }, acts: 1 });
    const x = await open({ [TERMS]: [terms(), "drop", terms()], [ADD]: [{ status: 502, body: {} }] });
    await x.flow.place("add", TEAM);
    await x.flow.press();
    expect(x.step()).toMatchObject({ phase: "again", words: PLACE_UNSURE_WORDS });
    await x.flow.again();
    expect(x.step()).toMatchObject({ phase: "ready", words: PLACE_LOST_WORDS.add });
    expect(x.count(ADD)).toBe(1);
  });
});

describe("a refusal", () => {
  const press = async (reply: Reply, to = TEAM as { scope: string; name: string | null }) => {
    const w = await open({ [TERMS]: [terms()], [ADD]: [reply] });
    await w.flow.place("add", to);
    await w.flow.press();
    return w;
  };
  it("a paused app: the words of the server", async () => {
    expect((await press(no(423, "package_paused"), ALL)).step()).toMatchObject({ phase: "refused", words: "server: package_paused", offer: null });
  });
  it("code with no approval: ask one time, and say that it waits", async () => {
    const w = await press(no(409, "approval_required", { version: 2, review_status: "auto" }));
    expect(w.step()).toMatchObject({ phase: "refused", words: approvalWords(2, "auto"), offer: "approval" });
    w.queues["POST /versions/2/approval"] = [{ status: 202, body: { review_status: "pending" } }];
    await w.flow.fix("approval");
    expect(w.step()).toMatchObject({ phase: "refused", words: askedWords(2), offer: null });
    for (const review of ["pending", "rejected"]) {
      expect((await press(no(409, "approval_required", { version: 2, review_status: review }))).step()).toMatchObject({ words: approvalWords(2, review), offer: null });
    }
  });
  it("somebody approved it meanwhile: the card comes again", async () => {
    const w = await press(no(409, "approval_required", { version: 2, review_status: "auto" }));
    w.queues["POST /versions/2/approval"] = [no(409, "review_conflict", { review_status: "approved" })];
    await w.flow.fix("approval");
    expect(w.step()).toMatchObject({ phase: "ready" });
  });
  it("each other answer", async () => {
    expect((await press(no(409, "not_published"))).step()).toMatchObject({ phase: "refused", words: PUBLISH_THEN_SHARE });
    expect((await press(no(409, "review_conflict"))).step()).toMatchObject({ phase: "refused", words: "server: review_conflict" });
    expect((await press(no(403, "unknown_group"))).step()).toMatchObject({ phase: "refused", words: TEAM_GONE_WORDS });
    expect((await press(no(403, "forbidden"))).step()).toMatchObject({ kind: "stopped", words: REFUSED_SHARE_WORDS });
    expect((await press(OFF)).step()).toMatchObject({ kind: "stopped", words: NOT_THERE_WORDS });
  });
  it("the team went between the terms and the press: the words of the team, and the window goes on", async () => {
    const w = await open({ [TERMS]: [terms(), no(403, "unknown_group")], [ADD]: [no(409, "consent_changed")] });
    await w.flow.place("add", TEAM);
    await w.flow.press();
    expect(w.step()).toMatchObject({ kind: "place", phase: "refused", words: TEAM_GONE_WORDS });
    expect(w.count(ADD)).toBe(1);
  });
  it("a refusal of the terms sends nothing", async () => {
    const w = await open({ [TERMS]: [no(403, "unknown_group")] });
    await w.flow.place("add", TEAM);
    expect(w.step()).toMatchObject({ phase: "refused", words: TEAM_GONE_WORDS });
  });
});

describe("an update", () => {
  it("reads no role, and sends the new version", async () => {
    const w = await open({ [LIST]: [list(own, { ...team, older_version: true })], [TERMS]: [terms({ installed_version: 1, widens: ["Reads `job`: list."] })], [ADD]: [{ status: 200, body: { install: { version: 2 }, created: false } }] });
    await w.flow.place("update", TEAM);
    expect(w.count(ROLES)).toBe(0);
    expect(w.step()).toMatchObject({ phase: "ready", answer: { widens: ["Reads `job`: list."] } });
    await w.flow.press();
    expect(w.flow.view().notice).toBe("The team Operations has version 2 now.");
  });
  it("a place with the newest version cannot be pressed", async () => {
    const w = await open({ [TERMS]: [terms({ installed_version: 2 })] });
    await w.flow.place("update", TEAM);
    await w.flow.press();
    expect(w.count(ADD)).toBe(0);
  });
});

describe("a removal", () => {
  it("the list reads first, and the scope is in the body and not in the path", async () => {
    const w = await open({ [LIST]: [list(own, team), list(own)], [ROLES]: [roles({ manager: ["a@b.example"] })], [DROP]: [{ status: 200, body: { removed: true } }] });
    await w.flow.place("remove", TEAM);
    expect(w.step()).toMatchObject({ phase: "ready", answer: null, ways: [{ scope: "group:operations", roles: ["manager"] }] });
    expect(w.count(DROP)).toBe(0);
    await w.flow.press();
    expect(w.calls.find((c) => c.key === DROP)).toMatchObject({ scope: null, body: { scope: "group:operations" } });
    // The tab of the roles reads when `acts` goes up. The way is out of the list by then.
    const up = w.seen.find((v) => v.acts === 1);
    expect(up?.found).toMatchObject({ kind: "ok", data: { installs: [{ scope: "private" }] } });
    expect(w.flow.view().notice).toBe("The share with the team Operations is gone.");
    // The list of before never shows with its buttons after the DELETE.
    const stale = w.seen.slice(w.seen.findIndex((v) => v.busy)).filter((v) => v.step.kind === "pick" && v.found?.kind === "ok" && v.found.data.installs.some((i) => i.kind === "group"));
    expect(stale).toEqual([]);
  });
  it("another tab took it away already: the end is the same", async () => {
    const w = await open({ [LIST]: [list(own, team), list(own)], [DROP]: [no(404, "install_not_found")] });
    await w.flow.place("remove", TEAM);
    await w.flow.press();
    expect(w.flow.view()).toMatchObject({ step: { kind: "pick" }, acts: 1 });
  });
  it("a lost removal: the list says what stands, and no DELETE goes again without a press", async () => {
    const still = await open({ [LIST]: [list(own, team)], [DROP]: ["drop"] });
    await still.flow.place("remove", TEAM);
    await still.flow.press();
    expect(still.step()).toMatchObject({ phase: "ready", words: PLACE_LOST_WORDS.remove });
    const dark = await open({ [LIST]: [list(own, team), "drop", list(own)], [DROP]: ["drop"] });
    await dark.flow.place("remove", TEAM);
    await dark.flow.press();
    expect(dark.step()).toMatchObject({ phase: "again", words: PLACE_UNSURE_WORDS });
    await dark.flow.again();
    expect(dark.flow.view()).toMatchObject({ step: { kind: "pick" }, acts: 1 });
    expect([still.count(DROP), dark.count(DROP)]).toEqual([1, 1]);
  });
  it("a list that is cut proves nothing, so the words do not say that the app is still there", async () => {
    const cut: Reply = { status: 200, body: { ...real.people.body, installs: [own], installs_more: 3 } };
    const w = await open({ [LIST]: [list(own, team), cut], [DROP]: ["drop"] });
    await w.flow.place("remove", TEAM);
    await w.flow.press();
    expect(w.step()).toMatchObject({ phase: "again", words: PLACE_UNSURE_WORDS });
  });
  it("everyone: it reads the teams that show again, and not a team that is paused", async () => {
    const w = await open({ [LIST]: [list(all, { ...own, shows_now: false, hidden_reason: "another_install_in_front" }, { ...team, shows_now: false, hidden_reason: "another_install_in_front" }, row("group:sales", { shows_now: false, hidden_reason: "ended" }))], [ROLES]: [roles({})] });
    await w.flow.place("remove", ALL);
    expect(w.calls.map((c) => c.scope).sort()).toEqual(["group:operations", "org", "private"]);
  });
});

describe("Cancel", () => {
  it("leaves the card, and a late answer changes nothing", async () => {
    const w = await open({ [TERMS]: [terms()] });
    const late = w.flow.place("add", TEAM);
    w.flow.cancel();
    await late;
    expect(w.flow.view().step).toEqual({ kind: "pick" });
  });
});
