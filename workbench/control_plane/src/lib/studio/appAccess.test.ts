/**
 * The client and the flow of the dialog "Who can use this app" (SHARE-1g-2, task 6601). A small gateway in memory holds
 * the list, checks `based_on` and stores the form of the server. Its answers have the shapes of the real one
 * (`__fixtures__/appAccess.json`, from the gateway of a local stack).
 *
 * Mutation 1: send no `based_on`. "a save sends the hash" turns red.
 * Mutation 2: treat a lost answer as a failed save, with no second read. "a lost answer of a save that worked" turns red.
 * Mutation 3: compare the maps as sent. The same test turns red for the address with a capital letter.
 * Mutation 4: drop the changes on a 409. "a 409" turns red.
 * Mutation 5: read a null fact as a wrong answer. "null facts" turns red.
 * Mutation 6: answer true for a plain 404. "the flag off" turns red.
 */
import { beforeEach, describe, expect, it } from "vitest";

import { clearAll } from "@/lib/dataCache";

import real from "./__fixtures__/appAccess.json";
import {
  CHANGED_WORDS, FULL_WORDS, GONE_WORDS, LOAD_WORDS, MARKED_WORDS, OWN_CHANGE_WORDS, NOT_SAVED_WORDS, REFUSED_WORDS, SAME_CHANGE_WORDS,
  SAVED_WORDS, SIGNED_OUT_WORDS, UNSURE_WORDS, WAITS_WORDS, createRolesFlow, markKey, readAudience, rolesState,
} from "./appAccess";
import { serverForm } from "./appAccessModel";

const PKG = "c34f44e6-3c02-49d5-906c-e13e63879dc3";
const K = "@kiteandco.example";
type Reply = { status: number; body: unknown } | "drop";
const hashOf = (map: unknown) => Array.from(JSON.stringify(map)).reduce((h, c) => (h * 33 + c.charCodeAt(0)) % 0xffffffff, 7).toString(16).padStart(64, "0");

/** A gateway with one list. `next` answers the next call of a verb in the place of the real rule. */
function gateway(start: Record<string, string[]> = {}, facts: { body: object } = real.empty) {
  const state = { map: serverForm(start), calls: [] as { method: string; url: string; body?: Record<string, unknown> }[],
    next: { GET: [] as Reply[], PUT: [] as Reply[] }, afterPut: null as Reply | null };
  const answer = () => ({ status: 200, body: { ...facts.body, role_map: state.map, map_hash: hashOf(state.map) } });
  const fetchImpl = (async (input: string, init?: RequestInit) => {
    const url = String(input), method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : undefined;
    state.calls.push({ method, url: url.replace(/^\/api\/studio\/packages\/[^/]+/, ""), body });
    const give = (r: Reply) => { if (r === "drop") throw new TypeError("Failed to fetch"); return new Response(JSON.stringify(r.body), { status: r.status }); };
    if (url.includes("/versions/")) return give(real.version);
    const forced = state.next[method as "GET" | "PUT"].shift();
    if (forced) return give(forced);
    if (method === "PUT") {
      if (body!.based_on !== hashOf(state.map)) return give(real.stale);
      state.map = serverForm(body!.role_map as Record<string, string[]>);
      if (state.afterPut) { const r = state.afterPut; state.afterPut = null; return give(r); }
    }
    return give(answer());
  }) as unknown as typeof fetch;
  return { state, fetchImpl };
}

async function open(start: Record<string, string[]> = {}, facts?: { body: object }) {
  const g = gateway(start, facts);
  const flow = createRolesFlow(PKG, "private", { onChange: () => {}, fetchImpl: g.fetchImpl });
  await flow.load();
  return { ...g, flow };
}
const puts = (g: { state: ReturnType<typeof gateway>["state"] }) => g.state.calls.filter((c) => c.method === "PUT");

beforeEach(() => clearAll());

describe("a save", () => {
  it("gives a person and a team a role, and takes it back. A save sends the hash and the whole list", async () => {
    const g = await open({ accountant: ["org"] });
    expect(g.state.calls.map((c) => c.url)).toEqual(["/install/roles?scope=private", "/versions/1"]);
    const hash = g.flow.view().answer!.hash;
    await g.flow.add("manager", `rohan${K}`, "Rohan Mehta");
    expect(puts(g)[0].body).toEqual({ scope: "private", role_map: { accountant: ["org"], manager: [`rohan${K}`] }, based_on: hash });
    expect(g.flow.view()).toMatchObject({ busy: false, changes: [], problem: null, notice: SAVED_WORDS });
    await g.flow.add("manager", "group:operations", "Operations");
    expect(g.flow.view().answer!.map).toEqual({ accountant: ["org"], manager: ["group:operations", `rohan${K}`] });
    await g.flow.remove("manager", "group:operations");
    await g.flow.remove("manager", `rohan${K}`);
    expect(g.state.map).toEqual({ accountant: ["org"] });
    // The labels stay for the version, so no save reads them again.
    expect(g.state.calls.filter((c) => c.url.startsWith("/versions")).length).toBe(1);
  });
  it("one press saves once", async () => {
    const g = await open();
    await Promise.all([g.flow.add("manager", "org", "x"), g.flow.add("manager", "org", "x"), g.flow.retry()]);
    expect(puts(g)).toHaveLength(1);
  });
  it("the next save leaves out a role that is gone", async () => {
    const g = await open(real.goneRoles.body.role_map, real.goneRoles);
    await g.flow.add("manager", `rohan${K}`, "Rohan Mehta");
    expect(puts(g)[0].body!.role_map).toEqual({ manager: [`rohan${K}`] });
  });
  it("a 409 reads again, says that the list changed, and keeps the choice", async () => {
    const g = await open();
    g.state.map = { accountant: ["org"] };
    await g.flow.add("manager", `rohan${K}`, "Rohan Mehta");
    expect(g.flow.view()).toMatchObject({ busy: false, problem: { words: CHANGED_WORDS, next: "retry" }, notice: null });
    expect(g.flow.view().answer!.map).toEqual({ accountant: ["org"] });
    expect(g.flow.view().changes).toHaveLength(1);
    await g.flow.retry();
    expect(g.state.map).toEqual({ accountant: ["org"], manager: [`rohan${K}`] });
    expect(g.flow.view()).toMatchObject({ changes: [], problem: null, notice: SAVED_WORDS });
  });
  it("a 409 with the same change is no problem", async () => {
    const g = await open();
    g.state.map = { manager: [`rohan${K}`] };
    await g.flow.add("manager", `rohan${K}`, "Rohan Mehta");
    expect(g.flow.view()).toMatchObject({ changes: [], problem: null, notice: SAME_CHANGE_WORDS });
  });
  it("a 409 with a role that the new version dropped: the change goes, the words say so, and the next save works", async () => {
    const g = await open({ accountant: [`rohan${K}`] });
    // Another tab took version 2, which has no accountant.
    const two = { ...real.goneRoles.body, role_map: { accountant: [`rohan${K}`] } };
    g.state.next.PUT.push(real.stale);
    g.state.next.GET.push({ status: 200, body: { ...two, map_hash: hashOf(g.state.map) } });
    await g.flow.add("accountant", `priya${K}`, "Priya Nair");
    expect(g.flow.view()).toMatchObject({ changes: [], busy: false, notice: null,
      problem: { words: "The role Accountant is no longer in the app, so this change is not saved.", next: null } });
    await g.flow.add("manager", `priya${K}`, "Priya Nair");
    expect(puts(g)[1].body!.role_map).toEqual({ manager: [`priya${K}`] });
    expect(g.flow.view()).toMatchObject({ changes: [], problem: null, notice: SAVED_WORDS });
  });
  it("a role that writes nothing any more goes in the same way: the reserved role has no card then", async () => {
    const g = await open();
    g.state.next.PUT.push(real.stale);
    g.state.next.GET.push({ status: 200, body: { ...real.crm.body, role_map: {}, map_hash: hashOf(g.state.map) } });
    await g.flow.add("+editor", `priya${K}`, "Priya Nair");
    expect(g.flow.view()).toMatchObject({ changes: [], notice: null,
      problem: { words: "The role App editor does nothing in the app now, so this change is not saved.", next: null } });
    await g.flow.add("manager", `priya${K}`, "Priya Nair");
    expect(puts(g)[1].body!.role_map).toEqual({ manager: [`priya${K}`] });
  });
  it("after a lost answer, the words are true for a failed save and for a name that somebody took out again", async () => {
    const say = async (act: "add" | "remove") => {
      const g = await open({ manager: [`rohan${K}`] });
      g.state.next.PUT.push("drop");
      if (act === "add") await g.flow.add("manager", "org", "x"); else await g.flow.remove("manager", `rohan${K}`);
      return g;
    };
    const g = await say("add");
    expect(g.flow.view().problem!.words).toBe("This name is not in the list now. Try again to add it.");
    expect((await say("remove")).flow.view().problem!.words).toBe("This name is still in the list. Try again to remove it.");
    g.state.next.PUT.push("drop");
    await g.flow.add("accountant", "org", "x");
    expect(g.flow.view().problem!.words).toBe("Your changes are not in the list now. Try again to save them.");
  });
  it("a remove that failed can be taken back, so the next save does not send it", async () => {
    const g = await open({ manager: [`rohan${K}`, `karthik${K}`] });
    g.state.next.PUT.push({ status: 503, body: {} });
    await g.flow.remove("manager", `rohan${K}`);
    expect(g.flow.view().changes).toHaveLength(1);
    g.flow.cancel("manager", `rohan${K}`);
    expect(g.flow.view()).toMatchObject({ changes: [], problem: null });
    await g.flow.add("site_crew", "org", "x");
    expect(g.state.map).toEqual({ manager: [`karthik${K}`, `rohan${K}`], site_crew: ["org"] });
  });
  it("with two changes, one that is taken back leaves the other with its next step", async () => {
    const g = await open({ manager: [`rohan${K}`] });
    g.state.next.PUT.push({ status: 503, body: {} }, { status: 503, body: {} });
    await g.flow.remove("manager", `rohan${K}`);
    await g.flow.add("site_crew", "org", "x");
    g.flow.cancel("manager", `rohan${K}`);
    expect(g.flow.view()).toMatchObject({ problem: { words: WAITS_WORDS, next: "retry" } });
    expect(g.flow.view().changes).toEqual([{ act: "add", role: "site_crew", subject: "org" }]);
  });
  it("a 422 marks the name in its place, and Remove takes it off with no call", async () => {
    const g = await open({ manager: [`rohan${K}`] });
    g.state.next.PUT.push(real.refused);
    await g.flow.add("manager", `gone${K}`, "Gone");
    expect(g.flow.view()).toMatchObject({ marks: { [markKey("manager", `gone${K}`)]: "This person is not in your company. Remove the name." }, problem: { words: MARKED_WORDS, next: null } });
    await g.flow.remove("manager", `gone${K}`);
    expect(g.flow.view()).toMatchObject({ marks: {}, problem: null, changes: [] });
    expect(puts(g)).toHaveLength(1);
  });
  it("a 422 on an old name marks that one, and its Remove saves both changes", async () => {
    const g = await open({ manager: ["group:nobody"] });
    g.state.next.PUT.push(real.refusedNoTeam);
    await g.flow.add("manager", `rohan${K}`, "Rohan Mehta");
    expect(g.flow.view().marks).toEqual({ [markKey("manager", "group:nobody")]: "This team does not exist any more. Remove it." });
    await g.flow.remove("manager", "group:nobody");
    expect(g.state.map).toEqual({ manager: [`rohan${K}`] });
  });
  it("a full list says so, and another 422 offers one more try", async () => {
    const g = await open({ manager: Array.from({ length: 200 }, (_, i) => `p${i}@x.test`) });
    const full = { status: 422, body: { detail: { code: "bad_role_map", message: "A role map holds at most 200 subjects." } } };
    g.state.next.PUT.push(full);
    await g.flow.add("manager", "org", "x");
    expect(g.flow.view().problem).toEqual({ words: FULL_WORDS, next: null });
    const h = await open();
    h.state.next.PUT.push(full);
    await h.flow.add("manager", "org", "x");
    expect(h.flow.view().problem).toEqual({ words: NOT_SAVED_WORDS, next: "retry" });
  });
});

describe("a lost answer", () => {
  const lost: [string, Reply][] = [["a 502", { status: 502, body: { error: "x" } }], ["no answer", "drop"], ["a 200 that does not read", { status: 200, body: {} }]];
  it.each(lost)("a lost answer of a save that worked is a save (%s)", async (_name, reply) => {
    const g = await open();
    g.state.afterPut = reply;
    await g.flow.add("manager", `Rohan${K}`, "Rohan Mehta");
    expect(puts(g)[0].body!.role_map).toEqual({ manager: [`Rohan${K}`] });
    expect(g.flow.view()).toMatchObject({ changes: [], problem: null, notice: SAVED_WORDS });
    expect(g.flow.view().answer!.map).toEqual({ manager: [`rohan${K}`] });
  });
  it("a save that stands, and then a change of somebody else before the second read, says Saved", async () => {
    const g = await open();
    g.state.afterPut = "drop";
    g.state.next.GET.push({ status: 200, body: { ...real.empty.body, role_map: { manager: ["org"], accountant: [`priya${K}`] } } });
    await g.flow.add("manager", "org", "x");
    expect(g.flow.view()).toMatchObject({ changes: [], problem: null, notice: SAVED_WORDS });
  });
  it("a save that did not work says so, and keeps the choice", async () => {
    const g = await open();
    g.state.next.PUT.push({ status: 503, body: {} });
    await g.flow.add("manager", "org", "x");
    expect(g.flow.view()).toMatchObject({ busy: false, problem: { words: "This name is not in the list now. Try again to add it.", next: "retry" }, notice: null });
    await g.flow.retry();
    expect(g.state.map).toEqual({ manager: ["org"] });
  });
  it("with no second read the words do not guess, and no new save goes out before the read", async () => {
    const g = await open();
    g.state.afterPut = "drop";
    g.state.next.GET.push("drop");
    await g.flow.add("manager", "org", "x");
    expect(g.flow.view().problem).toEqual({ words: UNSURE_WORDS, next: "read" });
    await g.flow.retry();
    await g.flow.add("site_crew", "org", "x");
    expect(puts(g)).toHaveLength(1);
    await g.flow.readAgain();
    expect(g.flow.view()).toMatchObject({ busy: false, changes: [], problem: null, notice: SAVED_WORDS });
  });
});

describe("null facts", () => {
  it("null facts of a save keep the list and the names, and Read again loads them", async () => {
    const g = await open({ manager: [`rohan${K}`] }, real.save);
    const map = serverForm({ manager: [`rohan${K}`], accountant: ["org"] });
    g.state.next.PUT.push({ status: 200, body: { ...real.save.body, role_map: map, map_hash: hashOf(map), can: null, core: null, changed: null, reach: null } });
    await g.flow.add("accountant", "org", "Everyone who has this app");
    g.state.map = map;
    expect(g.flow.view()).toMatchObject({ noDetails: true, changes: [], problem: null });
    expect(g.flow.view().answer).toMatchObject({ map, can: null, core: null, reach: null });
    expect(g.flow.view().names[`rohan${K}`]).toBe("Rohan Mehta");
    await g.flow.readAgain();
    expect(g.flow.view()).toMatchObject({ noDetails: false, busy: false });
    expect(g.flow.view().answer!.can).not.toBeNull();
  });
});

describe("who reads", () => {
  it("the flag off: a plain 404 shows no button, and the page asks once", async () => {
    const g = gateway();
    g.state.next.GET.push(real.off);
    expect(await Promise.all([rolesState(PKG, g.fetchImpl), rolesState(PKG, g.fetchImpl)])).toEqual([false, false]);
    expect(await rolesState(PKG, g.fetchImpl)).toBe(false);
    expect(g.state.calls).toHaveLength(1);
  });
  it("an answer, an app with no private install and a 403 show the button", async () => {
    for (const reply of [real.empty, real.noinstall, { status: 403, body: { detail: { code: "forbidden", message: "x" } } }]) {
      clearAll();
      const g = gateway();
      g.state.next.GET.push(reply);
      expect(await rolesState(PKG, g.fetchImpl)).toBe(true);
    }
  });
  it("a failed read shows no button, and the next page asks again. A wrong id asks nothing", async () => {
    const g = gateway();
    g.state.next.GET.push("drop");
    await expect(rolesState(PKG, g.fetchImpl)).rejects.toThrow();
    expect(await rolesState(PKG, g.fetchImpl)).toBe(true);
    expect(await rolesState("../x", g.fetchImpl)).toBe(false);
    expect(g.state.calls).toHaveLength(2);
  });
  it("a 403 says whom to ask, a 404 says that the way is gone, and a failed read offers a new try", async () => {
    const said = async (reply: Reply) => {
      const g = gateway();
      g.state.next.GET.push(reply);
      const flow = createRolesFlow(PKG, "org", { onChange: () => {}, fetchImpl: g.fetchImpl });
      await flow.load();
      const first = flow.view();
      await flow.load();
      return [first.phase, first.words, flow.view().phase];
    };
    expect(await said({ status: 403, body: { detail: { code: "forbidden", message: "Only a holder of studio:publish" } } })).toEqual(["stopped", REFUSED_WORDS, "ready"]);
    expect(await said(real.signedOut)).toEqual(["stopped", SIGNED_OUT_WORDS, "ready"]);
    expect(await said(real.noinstall)).toEqual(["stopped", GONE_WORDS, "ready"]);
    expect(await said({ status: 500, body: {} })).toEqual(["error", LOAD_WORDS, "ready"]);
  });
  it("a session that ends in a save says so, and offers no second read", async () => {
    const g = await open();
    g.state.next.PUT.push(real.signedOut);
    await g.flow.add("manager", "org", "x");
    expect(g.flow.view()).toMatchObject({ phase: "stopped", words: SIGNED_OUT_WORDS, problem: null, busy: false });
    // Also when the answer of the save is lost first.
    const h = await open();
    h.state.next.PUT.push("drop");
    h.state.next.GET.push(real.signedOut);
    await h.flow.add("manager", "org", "x");
    expect(h.flow.view()).toMatchObject({ phase: "stopped", words: SIGNED_OUT_WORDS });
  });
  it("reads the audience once for each call, and a closed dialog gets no answer", async () => {
    const g = gateway();
    g.state.next.GET.push(real.audience);
    expect(await readAudience(PKG, g.fetchImpl)).toMatchObject({ kind: "ok", data: { words: ["Karthik Iyer, Priya Nair and Rohan Mehta can use this app."] } });
    let drawn = 0;
    const flow = createRolesFlow(PKG, "private", { onChange: () => { drawn += 1; }, fetchImpl: g.fetchImpl });
    const going = flow.load();
    flow.dispose();
    const before = drawn;
    await going;
    expect(drawn).toBe(before);
  });
});

/** Mutation 11: drop `old` from `createRolesFlow`. "a read that fails leaves a mark" turns red.
 *  Mutation 12: let a save start with no new number of `reads`. "a late read" turns red. */
describe("the owner changes who has the app in the other tab", () => {
  const change = (g: Awaited<ReturnType<typeof open>>) => { g.state.map = { accountant: ["org"] }; };
  it("the list reads again, says nothing about somebody else, and the next save meets no 409", async () => {
    const g = await open({ manager: [`rohan${K}`], accountant: ["org"] });
    change(g);
    await g.flow.refresh();
    expect(g.flow.view()).toMatchObject({ problem: null, notice: null, busy: false });
    expect(g.flow.view().answer!.map).toEqual({ accountant: ["org"] });
    await g.flow.add("manager", "org", "x");
    expect(puts(g)).toHaveLength(1);
    expect(g.flow.view().notice).toBe(SAVED_WORDS);
  });
  it("a read that fails leaves a mark, so the next save reads first", async () => {
    const g = await open({ manager: [`rohan${K}`], accountant: ["org"] });
    change(g);
    g.state.next.GET.push("drop");
    await g.flow.refresh();
    await g.flow.add("manager", "org", "x");
    expect(puts(g)).toHaveLength(1);
    expect(g.flow.view()).toMatchObject({ problem: null, notice: SAVED_WORDS });
  });
  it("a refresh while a save runs reads after the save", async () => {
    const g = await open();
    const save = g.flow.add("manager", "org", "x");
    await g.flow.refresh();
    const n = g.state.calls.length;
    await save;
    expect(g.state.calls.slice(n).filter((c) => c.method === "GET").length).toBeGreaterThan(0);
    await g.flow.add("accountant", "org", "x");
    expect(g.flow.view()).toMatchObject({ problem: null, notice: SAVED_WORDS });
  });
  it("a late read never covers the list of a newer save", async () => {
    const g = await open();
    let release = () => {};
    const gate = new Promise<void>((ok) => { release = ok; });
    let first = true;
    const flow = createRolesFlow(PKG, "private", { onChange: () => {}, fetchImpl: (async (input: string, init?: RequestInit) => {
      const answer = await g.fetchImpl(input, init);
      if (armed && first && !init?.method) { first = false; await gate; }
      return answer;
    }) as unknown as typeof fetch });
    let armed = false;
    await flow.load();
    armed = true;
    const late = flow.refresh();
    await flow.add("manager", "org", "x");
    release();
    await late;
    expect(flow.view().answer!.map).toEqual({ manager: ["org"] });
  });
  it("a change that waits stays in the list", async () => {
    const g = await open();
    g.state.next.PUT.push({ status: 503, body: {} });
    await g.flow.add("manager", "org", "x");
    await g.flow.refresh();
    expect(g.flow.view().changes).toHaveLength(1);
  });
  it("a change of the audience during the first read of a save is not lost, so the save meets no 409", async () => {
    const g = await open({ manager: [`rohan${K}`], accountant: ["org"] });
    g.state.next.GET.push("drop");
    await g.flow.refresh();
    // The answer of the first read is older than the act in the other tab.
    g.state.next.GET.push({ status: 200, body: { ...real.empty.body, role_map: g.state.map, map_hash: hashOf(g.state.map) } });
    const save = g.flow.add("manager", "org", "x");
    change(g);
    await g.flow.refresh();
    await save;
    expect(puts(g)).toHaveLength(1);
    expect(g.flow.view()).toMatchObject({ problem: null, notice: SAVED_WORDS });
  });
  it("a 409 after the own act names that act, also when the act ends during the read after the 409", async () => {
    const during = await open({ manager: [`rohan${K}`], accountant: ["org"] });
    const save = during.flow.add("manager", "org", "x");
    change(during);
    await during.flow.refresh();
    during.state.next.PUT.push(real.stale);
    await save;
    // The PUT of this save went out before the act, so its answer is the 200 or the 409 of the server.
    expect(during.flow.view().problem?.words ?? OWN_CHANGE_WORDS).toBe(OWN_CHANGE_WORDS);

    const g = gateway({ manager: [`rohan${K}`], accountant: ["org"] });
    let act: (() => Promise<void>) | null = null;
    let put = false;
    const flow = createRolesFlow(PKG, "private", { onChange: () => {}, share: true, fetchImpl: (async (input: string, init?: RequestInit) => {
      if (init?.method === "PUT") put = true;
      else if (put && act) { const run = act; act = null; await run(); }
      return g.fetchImpl(input, init);
    }) as unknown as typeof fetch });
    await flow.load();
    act = () => flow.refresh();
    g.state.next.PUT.push(real.stale);
    await flow.add("manager", "org", "x");
    expect(flow.view().problem).toEqual({ words: OWN_CHANGE_WORDS, next: "retry" });
    await flow.retry();
    expect(flow.view()).toMatchObject({ problem: null, notice: SAVED_WORDS });
  });
});
