/**
 * The words of a share with a team or with everyone (SHARE-3a-2b, task 6862).
 *
 * Mutation 1: drop the sentence of the roles that stop. "before Everyone" turns red.
 * Mutation 2: name the teams that show again with no role. "before the removal of Everyone" turns red.
 * Mutation 3: offer Update for a team that is gone. "the list" turns red.
 * Mutation 4: drop the publish that moves the data from `laterWords`. "a publish that moves the data" turns red.
 */
import { describe, expect, it } from "vitest";

import real from "./__fixtures__/appShare.json";
import { type Audience, type Install, parseAudience, placeHits } from "./appAccessModel";
import { type PlaceFacts, mayUpdate, pendingWords, placeFacts, placeLabel, placeNotes, placeRowWords, placeTitle, placesOf, waysToRead } from "./appPlaceModel";
import { READS_APPS_LINE } from "./appShareModel";
import type { ConsentAnswer } from "./installConsent";

const install = (scope: string, over: Partial<Install> = {}): Install => ({ kind: scope === "org" ? "org" : scope === "private" ? "private" : "group", scope, name: "Operations", version: 1, older: false, hidden: null, endsAt: null, ...over });
const base = parseAudience(real.people.body)!;
const aud = (installs: Install[], over: Partial<Audience> = {}): Audience => ({ ...base, installs, people: [], ...over });
const answer = (over: Partial<ConsentAnswer> = {}): ConsentAnswer => ({ scope_kind: "group", scope: "group:operations", version: 2, installed_version: null, consent: {}, consent_hash: "h", widens: null, copy_blocked: [], files_sha256: null, ...over });
const facts = (over: Partial<PlaceFacts> = {}): PlaceFacts => ({ rolesOn: true, ways: [], core: false, answer: answer(), ...over });
const TEAM = { scope: "group:operations", name: "Operations" }, ALL = { scope: "org", name: null };
const say = (list: { words: string }[]) => list.map((f) => f.words).join(" ");
const FRONT = "another_install_in_front";

describe("an add", () => {
  it("before Everyone, it names each way that has roles, and says that these stop", () => {
    const words = say(placeFacts("add", ALL, aud([install("private"), install("group:operations")]), facts({ ways: [{ scope: "private", name: "You", roles: ["manager"] }, { scope: "group:operations", name: "Operations", roles: ["site_crew", "+editor"] }, { scope: "group:sales", name: "Sales", roles: [] }] })));
    expect(words).toContain("The people you share with have the role Manager.");
    expect(words).toContain("The team Operations has the roles Site crew and App editor.");
    expect(words).toContain("These roles stop for people who get the app through Everyone. Give the roles again.");
    expect(words).not.toContain("Sales");
  });
  it("a new team starts with no roles", () => {
    const words = say(placeFacts("add", TEAM, aud([install("private")]), facts()));
    expect(words).toContain("A new team starts with no roles, so the team cannot add, change or delete records yet.");
    expect(words).not.toContain("stop");
  });
  it("behind Everyone a team changes nothing, and no word speaks of a role", () => {
    const words = say(placeFacts("add", TEAM, aud([install("org")]), facts()));
    expect(words).toContain("this changes nothing for the team now");
    expect(words).not.toContain("role");
  });
  it("in a paused app Everyone still comes first, so a team stops no role", () => {
    const off = { hidden: "app_paused" };
    const words = say(placeFacts("add", TEAM, aud([install("org", off), install("private", off)], { paused: true }), facts({ ways: [{ scope: "private", name: "You", roles: ["manager"] }] })));
    expect(words).toContain("The app is paused, so nobody can use it now.");
    expect(words).toContain("this changes nothing for the team now");
    expect(words).not.toContain("role");
    const ended = say(placeFacts("add", TEAM, aud([install("org", { ...off, endsAt: "2020-01-01T00:00:00Z" })], { paused: true }), facts()));
    expect(ended).toContain("A new team starts with no roles");
  });
  it("with the roles off or not known, no sentence speaks of a role", () => {
    for (const rolesOn of [false, null]) expect(say(placeFacts("add", ALL, aud([]), facts({ rolesOn })))).not.toContain("role");
  });
  it("in an app where no role writes, no sentence sends the reader to a role", () => {
    const words = say(placeFacts("add", TEAM, aud([]), facts({ core: true })));
    expect(words).toContain("Nobody but you can change records in this app, because it reads, or has read, records from outside the app.");
    expect(words).not.toContain("You give a role");
  });
  it("the place has the newest version already", () => {
    expect(say(placeFacts("add", TEAM, aud([]), facts({ answer: answer({ installed_version: 2 }) })))).toBe("The team Operations has version 2 already, which is the newest one. Nothing changes.");
  });
  it("it names the other app that the records come from, and that a version stays", () => {
    const notes = placeNotes("add", TEAM, answer({ consent: { app_reads: [{ app: "another app" }] } }));
    expect(notes).toContain(READS_APPS_LINE);
    expect(notes[0]).toContain("When you publish a new version, the team Operations stays on version 2 until you press Update here.");
    expect(placeNotes("add", TEAM, answer())).not.toContain(READS_APPS_LINE);
  });
  it("a publish that moves the data gives the place the new version at once, and so does a restore (SHARE-3a-2e)", () => {
    for (const [place, who] of [[TEAM, "the team Operations"], [ALL, "everyone in the company"]] as const) {
      const said = placeNotes("add", place, answer()).find((n) => n.includes("until you press Update"))!;
      expect(said).toContain(`But a publish that also moves the data of the app gives ${who} the new version at once.`);
      expect(said).toContain("A restore of a backup from an older version does this too.");
    }
  });
});

describe("a removal", () => {
  it("before the removal of Everyone, it names the teams that show again, with their roles", () => {
    const a = aud([install("org"), install("group:operations", { hidden: FRONT, older: true }), install("group:sales", { hidden: FRONT, name: "Sales" }), install("group:gone", { hidden: "team_gone", name: null }), install("private", { hidden: FRONT })], { people: base.people });
    const words = say(placeFacts("remove", ALL, a, facts({ answer: null, ways: [{ scope: "org", name: null, roles: ["manager"] }, { scope: "group:operations", name: "Operations", roles: ["manager"] }, { scope: "group:sales", name: "Sales", roles: [] }] })));
    expect(words).toContain("The team Operations has the app in its own way again, at version 1, with the role Manager.");
    expect(words).toContain("The team Sales has the app in its own way again, with no roles.");
    // A team comes before a share (`resolve.SCOPE_RANK`), so a person of a team keeps no role of the share.
    expect(words).toContain("The people you share with who are in no team with the app keep it from your share. The others get the app through their team, with the roles of the team only.");
    expect(words).toContain("The list of the role Manager here goes too.");
    expect(words).not.toContain("a team with no name");
  });
  it("with no team behind Everyone, each share counts again, and a share that ended does not", () => {
    const card = (hidden: string) => say(placeFacts("remove", ALL, aud([install("org"), install("private", { hidden })], { people: base.people }), facts({ answer: null, ways: [{ scope: "private", name: "You", roles: ["manager"] }] })));
    expect(card(FRONT)).toContain("The people you share with keep the app from your share, with the role Manager.");
    expect(card("ended")).not.toContain("your share");
  });
  it("in a paused app, it names the same ways, for after the pause", () => {
    const off = { hidden: "app_paused" };
    const a = aud([install("org", off), install("group:operations", off), install("group:old", { ...off, name: "Old", endsAt: "2020-01-01T00:00:00Z" }), install("private", off)], { paused: true, people: base.people });
    expect(waysToRead("remove", ALL, a).map((i) => i.scope)).toEqual(["org", "group:operations", "private"]);
    const words = say(placeFacts("remove", ALL, a, facts({ answer: null, ways: [{ scope: "group:operations", name: "Operations", roles: ["manager"] }] })));
    expect(words).toContain("The team Operations has the app in its own way again after the pause, with the role Manager.");
    expect(words).not.toContain("Old");
  });
  it("a team: who loses the app, and never a count", () => {
    const words = say(placeFacts("remove", TEAM, aud([install("group:operations")]), facts({ answer: null })));
    expect(words).toContain("People of this team who have the app in no other way cannot open it any more.");
    expect(words).toContain("The records of the app stay.");
    expect(words).not.toMatch(/\d/);
  });
  it("a team that is gone, and a team behind Everyone: nobody loses the app", () => {
    expect(say(placeFacts("remove", TEAM, aud([install("group:operations", { hidden: "team_gone" })]), facts({ answer: null })))).toContain("nobody loses the app");
    expect(say(placeFacts("remove", TEAM, aud([install("org"), install("group:operations", { hidden: FRONT })]), facts({ answer: null })))).toContain("the people of this team keep it");
  });
});

describe("an update", () => {
  it("names both versions, and says when nothing more is asked", () => {
    const words = say(placeFacts("update", TEAM, aud([]), facts({ answer: answer({ installed_version: 1, widens: [] }) })));
    expect(words).toBe("The team Operations goes from version 1 to version 2. The new version asks for nothing more.");
    expect(say(placeFacts("update", TEAM, aud([]), facts({ answer: answer({ installed_version: 1, widens: ["x"] }) })))).not.toContain("nothing more");
  });
});

describe("the list", () => {
  it("everyone is first, and the own copy is no row", () => {
    expect(placesOf(aud([install("private"), install("group:operations"), install("org")])).map((i) => i.scope)).toEqual(["org", "group:operations"]);
  });
  it("a team that is gone can only go", () => {
    expect([mayUpdate(install("group:x", { older: true })), mayUpdate(install("group:x", { older: true, hidden: "team_gone" })), mayUpdate(install("group:x"))]).toEqual([true, false, false]);
  });
  it("the line under a row", () => {
    expect(placeRowWords(install("group:x", { older: true, hidden: FRONT }), 3)).toBe("Everyone in the company has the app, so this way does not count now. Has version 1. The newest version is 3.");
    expect(placeRowWords(install("group:x"), 1)).toBeNull();
    expect(placeRowWords(install("group:x", { hidden: "toString" }), 1)).toBe("Does not count now.");
  });
  it("the field gives everyone and the teams, never a person, and never a place that has the app", () => {
    const dir = [{ kind: "person", subject: "a@b.example", displayName: "Ana" }, { kind: "group", subject: "group:operations", displayName: "Operations", memberCount: 3 }] as never;
    expect(placeHits(dir, "", []).map((h) => h.id)).toEqual(["org", "group:operations"]);
    expect(placeHits(dir, "oper", ["org"]).map((h) => h.id)).toEqual(["group:operations"]);
    expect(placeHits(dir, "", ["org", "group:operations"])).toEqual([]);
  });
  it("a team that is gone reads as a sentence, and its roles stop for nobody", () => {
    const gone = install("group:x", { name: "A team that is gone", hidden: "team_gone" });
    expect(placeTitle("remove", gone)).toBe("Remove the app from a team that is gone?");
    expect(placeLabel(gone)).toBe("A team that is gone");
    expect(waysToRead("add", ALL, aud([install("private"), gone])).map((i) => i.scope)).toEqual(["private"]);
  });
  it("a name of another person is text with its marks", () => {
    expect(placeTitle("add", { scope: "group:x", name: "Sa\u202eles" })).not.toContain("\u202e");
  });
  it("the words of a wait do not say that the approval shares the app", () => {
    expect(pendingWords("add", ALL, 2)).toContain("After that, come back here and share the app with everyone in the company again.");
  });
});
