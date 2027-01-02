/**
 * The words of the dialog "Who can use this app" (SHARE-1g-2, task 6601).
 *
 * `__fixtures__/appAccess.json` holds real answers of the gateway: two apps with three roles, one with a team install on
 * an older version, one that reads CRM records. The people are the made-up ones of the demo seed.
 *
 * Mutation 1: give the key and not the label in `objectWords`. "says what a role opens" turns red.
 * Mutation 2: drop the row rule from `objectWords`. The same test turns red.
 * Mutation 3: show the reserved role with no test of `writes`. "a CRM app" turns red.
 * Mutation 4: draw a name with no `visibleText`. "a name of another person" turns red.
 * Mutation 5: drop the lower case of `serverForm`. "the form of the server" turns red.
 * Mutation 6: send the roles of `gone`. "a save leaves out a role that is gone" turns red.
 */
import { describe, expect, it } from "vitest";

import real from "./__fixtures__/appAccess.json";
import {
  CORE_LINE, EDITOR, EVERYONE_LABEL, HIDDEN_OTHER, NOT_SHARED, PUBLISH_FIRST, type Reach, type RolesAnswer,
  entriesOf, installHiddenWords, mapToSend, openChanges, parseAudience, parseRoles, reachWords, readLabels, roleHits, roleName,
  roleWords, sameMap, sectionWords, serverForm, shownRoles, subjectName,
} from "./appAccessModel";

const roles = (key: "save" | "empty" | "crm" | "teamRoles" | "goneRoles"): RolesAnswer => parseRoles(real[key].body)!;
const LABELS = readLabels(real.version.body.version.manifest);
const say = (role: string, answer = roles("save")) => {
  const w = roleWords(role, answer, LABELS)!;
  return [...w.rows.map((r) => `${r.label}: ${r.words}`), ...(w.note ? [w.note] : [])];
};
const reach = (over: Partial<Reach>): Reach => ({ name: null, opens: false, reason: null, studio: null, gets: null, people: null, ...over });
const K = "@kiteandco.example";

describe("what a role opens", () => {
  // Mutation: drop `within` -> "cannot change records" of records that the role writes -> red.
  it("says that a role writes the lines of a record, and not that it cannot", () => {
    const raw = JSON.parse(JSON.stringify(real.save.body));
    const words = (verbs: string[], unread: string[], inside?: unknown) => {
      raw.can.manager = { visit: { verbs, closed: [], unread, no_new: [], where: null, ...(inside ? { inside } : {}) } };
      return roleWords("manager", parseRoles(raw)!, LABELS);
    };
    const job = { object: "job", verbs: ["create", "update"] };
    expect(words(["list"], [], job)!.rows[0].words).toBe("Can see. Can add and change these records inside Job.");
    expect(words(["list"], [])!.rows[0].words).toBe("Can see. This role alone cannot change records.");
    expect(words(["list", "create", "update"], [], job)!.rows[0].words).toBe("Can see, add and change.");
    expect(words(["list"], [], { object: "job", verbs: ["create"] })!.rows[0].words).toBe("Can see. Can add these records inside Job.");
  });

  // Mutation: drop `changed` in `readObject` -> "This role alone cannot change records" -> red.
  it("says that a newer version stops the changes, as the card of the chat does", () => {
    const raw = JSON.parse(JSON.stringify(real.save.body));
    const words = (changed: unknown, unread: string[] = []) => {
      raw.can.manager = { visit: { verbs: ["list"], closed: [], unread, no_new: [], where: null, changed } };
      return roleWords("manager", parseRoles(raw)!, LABELS)!.rows[0].words;
    };
    expect(words("write")).toBe("Can see. A newer version of the app stops the changes now.");
    expect(words("write", ["cost"])).toBe("Can see. A newer version of the app stops the changes now. This role alone does not show Cost.");
    for (const other of [null, undefined, "later"]) expect(words(other)).toBe("Can see. This role alone cannot change records.");
  });

  it("says what a role opens, with labels and never a key", () => {
    expect(say("manager")).toEqual(["Job: Can see, add, change and delete."]);
    expect(say("site_crew")).toEqual([
      "Job: Can see, add, change and delete. This role alone does not show Margin and Price, and opens only the records where Site lead is the person with the role."]);
    expect(say("accountant")).toEqual(["Job: Can see. This role alone cannot change records."]);
    expect(say(EDITOR)).toEqual(["Material: Can see, add, change and delete."]);
    expect([roleName("site_crew"), roleName(EDITOR)]).toEqual(["Site crew", "App editor"]);
  });
  it("says who sees records with no role", () => {
    expect(sectionWords(roles("save"), LABELS)).toEqual([
      "People with no role here do not see these records: Job.",
      "Everyone who has the app sees these records: Material. To add or change them, a person needs the role App editor."]);
    const open = readLabels({ objects: [{ name: "sample", label: "Sample", fields: [] }] });
    expect(sectionWords(roles("save"), open)).toEqual([
      "Everyone who has the app sees its records. To add or change them, a person needs the role App editor."]);
  });
  it("a CRM app says that nobody but the owner changes records, and offers no role that changes nothing", () => {
    const crm = roles("crm");
    expect(crm.core).toBe(true);
    // `core` is true for CRM records, tasks, another app and a connected service (CONN-1). So the reason names none of them.
    expect(CORE_LINE).toBe("Nobody but you can change records in this app, because it reads, or has read, records from outside the app.");
    expect(sectionWords(crm, LABELS)).toEqual([CORE_LINE, "People with no role here do not see these records: Job. A role still decides what a person sees.",
      "Everyone who has the app sees these records: Material."]);
    expect(shownRoles(crm)).toEqual(["manager", "site_crew", "accountant"]);
    // Mutation: do not read `core` in `objectWords` -> "This role alone cannot change records" hints at a role that can -> red.
    expect(say("manager", crm)).toEqual(["Job: Can see."]);
    expect(say("site_crew", crm)).toEqual([
      "Job: Can see. This role alone does not show Margin and Price, and opens only the records where Site lead is the person with the role."]);
    for (const core of [false, null]) expect(say("manager", { ...crm, core })).toEqual(["Job: Can see. This role alone cannot change records."]);
    const moved = { ...crm, can: { manager: { job: { ...crm.can!.manager.job, changed: "write" as const } } } };
    expect(say("manager", moved)).toEqual(["Job: Can see. A newer version of the app stops the changes now."]);
    // A person who holds the role still shows, so the owner can take it back.
    expect(shownRoles({ ...crm, map: { [EDITOR]: ["org"] } })).toContain(EDITOR);
  });
  it("an object in `changed` stops, and no role says something else of it", () => {
    const team = roles("teamRoles");
    expect(sectionWords(team, LABELS)).toEqual([
      "Everyone who has the app sees these records: Material. To add or change them, a person needs the role App editor.",
      "Nobody but you can open these records now: Job. A newer version of the app has other rules for them, and the people here do not have that version yet."]);
    expect(say("manager", team)).toEqual(["This role does nothing in the app now."]);
    // Beside a record type that still opens, the role does not say "does not open" for the one that stopped.
    const two = { ...team, can: { manager: { ...team.can!.manager, visit: { verbs: ["list"], closed: [], unread: [], noNew: [], where: null } } } };
    expect(roleWords("manager", two, LABELS)).toEqual({ rows: [{ object: "visit", label: "Visit", words: "Can see. This role alone cannot change records." }], note: null });
  });
  it("names what a role cannot see, and a role that only adds", () => {
    const can = { manager: {
      job: { verbs: ["create"], closed: [], unread: ["title"], noNew: [], where: null },
      pay: { verbs: [], closed: [], unread: ["sum"], noNew: [], where: null } } };
    const labels = readLabels({ objects: [
      { name: "job", label: "Job", access: [], fields: [{ key: "title" }] }, { name: "pay", label: "Pay slip", access: [], fields: [{ key: "sum" }] }] });
    expect(roleWords("manager", { ...roles("save"), can }, labels)).toEqual({
      rows: [{ object: "job", label: "Job", words: "Can add." }], note: "This role alone does not open Pay slip." });
  });
  it("draws no right when the facts did not load, and says a key in words when the labels did not", () => {
    const bare = { ...roles("save"), can: null, core: null, changed: null, reach: null };
    expect(roleWords("manager", bare, LABELS)).toBeNull();
    expect(sectionWords(bare, LABELS)).toEqual([]);
    expect(roleWords("site_crew", roles("save"), new Map())!.rows[0].words).toContain("where Site lead is the person with the role");
  });
  it("an app with no published version asks for a publish", () => {
    expect(sectionWords({ ...roles("empty"), version: null }, new Map())).toEqual([PUBLISH_FIRST]);
    expect(NOT_SHARED).not.toMatch(/install/);
  });
});

describe("who gets a role", () => {
  const all = roles("save").reach!;
  it("says nothing for a person who gets the role, and why for one who does not", () => {
    expect(reachWords(`rohan${K}`, all[`rohan${K}`])).toBeNull();
    expect(reachWords(`meera${K}`, all[`meera${K}`])).toEqual({ good: false,
      words: "You have not shared the app with this person, so the role does nothing now. It starts when you share it." });
    expect(reachWords("a@b.c", reach({ reason: "no_share", studio: false }))!.words).toMatch(/This person also has no AI Studio, and needs it to open the app\.$/);
    expect(reachWords("a@b.c", reach({ reason: "no_studio", studio: false }))!.words).toBe("Has no AI Studio, so this person cannot open the app.");
  });
  it("counts the people of a team and of the company, and says why at zero", () => {
    expect(reachWords("group:operations", all["group:operations"])).toEqual({ words: "1 of 3 people gets this role. It does nothing for the others now.", good: true });
    expect(reachWords("org", all.org)).toEqual({ words: "3 of 7 people get this role. It does nothing for the others now.", good: true });
    expect(reachWords("group:sales", roles("teamRoles").reach!["group:sales"])).toEqual({ words: "0 of 2 people get this role. Most of them are not in the team that has the app here.", good: false });
    expect(reachWords("group:people", all["group:people"])!.words).toBe("Nobody else in this team has an active account.");
    expect(reachWords("org", reach({ reason: "no_people", gets: 0, people: 0 }))!.words).toBe("Nobody else in the company has an active account.");
  });
  it("says `most` only over half, and speaks of one person in a team of one", () => {
    // `role_reach` picks `another_install_in_front` at exactly half, and the two others only over half.
    const say = (reason: string, people: number) => reachWords("group:x", reach({ reason, gets: 0, people }))!.words;
    expect(say("another_install_in_front", 2)).toBe("0 of 2 people get this role. At least half of them get the app in another way that comes first, and the roles there count.");
    expect(say("no_share", 3)).toBe("0 of 3 people get this role. You have not shared the app with most of them. The role starts for a person when you share it with that person.");
    expect(say("no_share", 1)).toBe("0 of 1 person gets this role. You have not shared the app with that person. The role starts when you share it.");
    for (const reason of ["no_share", "not_in_team", "another_install_in_front", "no_studio"]) expect(say(reason, 1)).not.toMatch(/them|they/);
    // A person with a private copy has the app, so no sentence says that a person does not have it.
    for (const subject of ["a@b.c", "group:x"]) expect(reachWords(subject, reach({ reason: "no_share", gets: 0, people: 4 }))!.words).not.toMatch(/not have (this|the) app/);
  });
  it("has words for each reason of the server, and never shows a raw one", () => {
    const reasons = ["no_share", "not_in_team", "no_people", "another_install_in_front", "no_studio", "not_active", "owner",
      "app_paused", "install_paused", "ended", "not_live", "team_gone", "a_new_reason"];
    for (const reason of reasons) for (const subject of ["a@b.c", "group:x", "org"]) {
      const said = reachWords(subject, reach({ reason, gets: 0, people: 4 }))!;
      expect(said.good).toBe(false);
      expect(said.words, reason).not.toMatch(/_|install|null/);
      expect(said.words.length).toBeGreaterThan(15);
    }
    for (const reason of [...reasons, "constructor"]) expect(installHiddenWords(reason)).not.toMatch(/_|install|function/);
    expect(installHiddenWords("constructor")).toBe(HIDDEN_OTHER);
  });
  it("no sentence promises a button that this dialog does not have", () => {
    for (const reason of ["no_share", "not_in_team", "another_install_in_front"]) {
      expect(reachWords("a@b.c", reach({ reason }))!.words).not.toMatch(/press|click|button/i);
    }
  });
});

describe("a name of another person", () => {
  it("shows a hidden character as a mark, with the address beside it", () => {
    expect(subjectName("ana@x.test", "Ana\u202Etset <b>")).toEqual({ name: "Ana[U+202E]tset <b>", detail: "ana@x.test" });
    expect(subjectName("ana@x.test", null)).toEqual({ name: "ana@x.test", detail: null });
    expect(subjectName("ana@x.test", "Ana@X.test")).toEqual({ name: "ana@x.test", detail: null });
    expect(subjectName("group:site_ops", "Site\u200Bops")).toEqual({ name: "Site[U+200B]ops", detail: "Team: site_ops" });
    expect(subjectName("group:site_ops", null).name).toBe("Site ops");
    expect(subjectName("org", "x").name).toBe(EVERYONE_LABEL);
  });
  it("the audience sentences and the hits go through the same rule", () => {
    const got = parseAudience({ installs: [], words: ["Ana\u200B can use this app."] })!;
    expect(got.words).toEqual(["Ana[U+200B] can use this app."]);
    const hits = roleHits([{ subject: "Ana@x.test", displayName: "A\u200Bna", kind: "person" },
      { subject: "group:ops", displayName: "Operations", kind: "group", memberCount: 1 }, { subject: "ben@x.test", displayName: "Ben", kind: "person" }], "", ["ben@x.test"]);
    expect(hits).toEqual([
      { id: "org", name: EVERYONE_LABEL, hint: "Each person who has the app now or gets it later" },
      { id: "ana@x.test", name: "A[U+200B]na", hint: "ana@x.test" },
      { id: "group:ops", name: "Operations", hint: "Team: ops, 1 person" }]);
    expect(roleHits([], "zed", [])).toEqual([]);
    expect(roleHits([], "every", ["org"])).toEqual([]);
  });
});

describe("the answers", () => {
  it("reads the audience, with the installs that count first", () => {
    const got = parseAudience(real.teamAudience.body)!;
    expect(got.installs.map((i) => [i.kind, i.scope, i.version, i.older, i.hidden])).toEqual([
      ["private", "private", 2, false, null], ["group", "group:operations", 1, true, null]]);
    const org = { scope_kind: "org", scope: "org", version: 1, shows_now: true, hidden_reason: null };
    const team = { ...org, scope_kind: "group", scope: "group:a", shows_now: false, hidden_reason: "another_install_in_front" };
    expect(parseAudience({ installs: [team, org] })!.installs.map((i) => i.scope)).toEqual(["org", "group:a"]);
    expect(parseAudience({ people: [] })).toBeNull();
  });
  it("a body with no hash or no map does not read, and one null fact makes the four null", () => {
    expect(parseRoles({ ...real.save.body, map_hash: "x" })).toBeNull();
    expect(parseRoles({ ...real.save.body, role_map: null })).toBeNull();
    expect(parseRoles({ ...real.save.body, reach: null })).toMatchObject({ can: null, core: null, changed: null, reach: null, map: real.save.body.role_map });
  });
});

describe("a change of the list", () => {
  it("the form of the server: lower case, sorted, once, and no empty role", () => {
    expect(serverForm({ b: ["Zed@X.test", "ana@x.test", "ANA@x.test "], a: [] })).toEqual({ b: ["ana@x.test", "zed@x.test"] });
    expect(sameMap({ b: ["Ana@X.test"], a: [] }, { b: ["ana@x.test"] })).toBe(true);
    expect(sameMap({ b: ["ana@x.test"] }, { c: ["ana@x.test"] })).toBe(false);
  });
  it("a save leaves out a role that is gone, and a role with nobody", () => {
    const answer = roles("goneRoles");
    expect(answer.gone).toEqual(["accountant"]);
    expect(mapToSend(answer, [{ act: "add", role: "manager", subject: "org" }])).toEqual({ manager: ["org"] });
    expect(mapToSend(roles("save"), [{ act: "remove", role: "accountant", subject: "org" }, { act: "remove", role: "accountant", subject: "group:people" }]))
      .toEqual({ manager: ["group:operations", `rohan${K}`], site_crew: [`karthik${K}`, `meera${K}`] });
  });
  it("shows a name that waits, and drops a change that the list holds", () => {
    const answer = roles("save");
    const changes = [{ act: "add", role: "manager", subject: `priya${K}` }, { act: "remove", role: "manager", subject: `rohan${K}` },
      { act: "add", role: "manager", subject: "group:operations" }] as const;
    expect(entriesOf("manager", answer, changes)).toEqual([
      { subject: "group:operations", change: null }, { subject: `rohan${K}`, change: "remove" }, { subject: `priya${K}`, change: "add" }]);
    expect(openChanges(answer, changes)).toHaveLength(2);
    // A role that the app does not have: no save takes the change, so it is no open one, and it is never sent.
    const old = [{ act: "add", role: "accountant", subject: "org" }, { act: "remove", role: "accountant", subject: `rohan${K}` }] as const;
    expect(openChanges(roles("goneRoles"), old)).toEqual([]);
    expect(mapToSend(roles("goneRoles"), old)).toEqual({});
  });
});
