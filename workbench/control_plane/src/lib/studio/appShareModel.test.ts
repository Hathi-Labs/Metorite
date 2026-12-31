/**
 * The words of the tab "Who can open it" (SHARE-3a-2a, task 6861).
 *
 * `__fixtures__/appShare.json` holds real answers of the gateway from the local stack. The people are the made-up ones of
 * the demo seed: a member, a guest, a person with no AI Studio, and a person of a team that has the app.
 *
 * Mutation 1: read a null fact as false. "a paused app" turns red.
 * Mutation 2: say the way of now with no word that the share changes nothing. "another way" turns red.
 * Mutation 3: drop the filter of `back` from `lost`. "a removal" turns red.
 * Mutation 4: draw a name with no `shown`. "a name of another person" turns red.
 * Mutation 5: give `rightsWords` the sentence of all people, `CORE_CARD_LINE`. "one person" turns red.
 */
import { describe, expect, it } from "vitest";

import real from "./__fixtures__/appShare.json";
import { parseAudience, personHits } from "./appAccessModel";
import {
  CORE_CARD_LINE, CORE_PERSON_LINE, READS_APPS_LINE, type Card, type CardPerson, approvalWords, archivedWords, blockOf, cardFacts, cardNotes, cardTitle, endsWords, parseCheck, personName, personWords, removedWords,
  buttonShows, mayShareApp, rolesKnown, shareHits, sharedAlready, sharedWords, showsRolesTab,
} from "./appShareModel";
import { NO_ACCESS } from "../access";

const card = (key: "shareNew" | "nobody" | "noStudio" | "guest" | "already" | "shareRole" | "unshareRole" | "teamFront" | "teamKeeps" | "paused" | "pausedShared" | "pausedUnshare"): Card =>
  parseCheck(real[key].body, real[key].body.act as Card["act"])!;
const say = (c: Card, on: boolean | null = true) => cardFacts(c, on).map((f) => f.words);
const person = (c: Card, over: Partial<CardPerson>): Card => ({ ...c, person: { ...c.person!, ...over } });
const page = (key: "people" | "teamPeople" | "notKeptAudience" | "archivedAudience" | "pausedAudience") => parseAudience(real[key].body)!;
const NO_ROLE = 'This person has no role, so cannot add, change or delete records. Some records can stay hidden too. You give a role under "What they can do".';

describe("a card of a share", () => {
  it("a new person: what the share gives, and that no message goes out", () => {
    expect(say(card("shareNew"))).toEqual(["This person does not have the app now. Your share gives it.", NO_ROLE]);
    expect(cardNotes(card("shareNew"))).toEqual([
      "This person gets each new version when you publish it. If a new version holds program code, somebody must approve it first. The app may not run for this person until then.",
      "This person sees real records only, and not your sample rows.",
      "Metorite sends no message about this. Tell this person yourself."]);
  });
  it("the roles off, or not known: no word about a role", () => {
    expect(say(card("shareRole"), false)).toEqual(["This person does not have the app now. Your share gives it.",
      "This person can look at the app. Only you can add, change or delete its records."]);
    expect(say(card("shareRole"), null)).toEqual(["This person does not have the app now. Your share gives it."]);
    for (const key of ["shareNew", "shareRole", "noStudio", "teamFront"] as const) expect(say(card(key), false).join(" ")).not.toMatch(/role/i);
  });
  it("an app where no role changes a record: the card asks for no role to change one", () => {
    const body = (over: object, one: object) => parseCheck({ ...real.shareRole.body, ...over, asked: [{ ...real.shareRole.body.asked[0], people: [{ ...real.shareRole.body.people[0], ...one }] }] }, "share")!;
    const core = body({ reads_apps: true }, { core: true, can_save: false });
    expect(say(core)).toContain(CORE_PERSON_LINE);
    expect(say(core).join(" ")).not.toContain("this person cannot add, change or delete records");
    expect(cardNotes(core)).toContain(READS_APPS_LINE);
    expect(say(body({}, { core: true, roles: [], can_save: false })).join(" ")).toContain("so some records can stay hidden");
    // An older gateway sends neither key.
    for (const line of [CORE_CARD_LINE, CORE_PERSON_LINE]) expect(say(card("shareRole"))).not.toContain(line);
    expect(cardNotes(card("shareRole"))).not.toContain(READS_APPS_LINE);
  });
  it("one person is closed and the next one can write: each card speaks of its own person only (SHARE-3a-2e)", () => {
    // With an older version of another app, `core` is true for one person and false for the next one, in the same app.
    const closed = person(card("shareRole"), { roles: ["manager"], core: true, canSave: false, canDelete: false });
    const open = person(card("shareRole"), { roles: ["manager"], core: false, canSave: true, canDelete: false });
    expect(say(open)).toContain("With the role Manager, this person can add or change some records, but cannot delete any.");
    for (const c of [closed, person(closed, { roles: [] }), person(closed, { hasStudio: false })]) {
      expect(say(c).join(" ")).not.toMatch(/nobody|only you/i);
      expect(say(c)).toContain("This person cannot add, change or delete records in this app, because it reads CRM records, tasks or the records of another app.");
    }
  });
  it("a role that the person gets, with each right", () => {
    const with_ = (canSave: boolean, canDelete: boolean) => say(person(card("shareRole"), { roles: ["manager", "site_crew"], canSave, canDelete }))[1];
    expect(say(card("shareRole"))[1]).toBe("With the role Accountant, this person cannot add, change or delete records.");
    expect(with_(true, true)).toBe("With the roles Manager and Site crew, this person can add, change and delete some records.");
    expect(with_(true, false)).toContain("can add or change some records, but cannot delete any.");
    expect(with_(false, true)).toContain("can delete some records, but cannot add or change any.");
  });
  it("a person with no AI Studio, and a guest", () => {
    expect(say(card("noStudio")).slice(0, 2)).toEqual(["This person has no AI Studio, so cannot open the app yet. An admin of your company can give it.",
      "Your share waits. It opens the app when this person has AI Studio."]);
    expect(say(card("guest"))).toContain("This person is a guest in your company.");
    expect(sharedWords(card("noStudio").person!)).toBe("Vikram Das has your share now. Metorite sent no message. An admin of your company must still give this person AI Studio.");
  });
  it("no fact says that a person with no AI Studio opens the app now", () => {
    const FIRST = "This person has no AI Studio, so cannot open the app yet. An admin of your company can give it.";
    expect(say(card("noStudio"), false)).toEqual([FIRST, "Your share waits. It opens the app when this person has AI Studio.",
      "With AI Studio, this person can look at the app. Only you can add, change or delete its records."]);
    const team = person(card("teamFront"), { hasStudio: false });
    expect(say(team, false)).toEqual([FIRST, "When this person has AI Studio, the app opens through the team Operations.",
      "Your share changes nothing now, because that way comes first.", "With AI Studio, this person can look at the app. Only you can add, change or delete its records."]);
    const everyone = person(team, { opens: { through: "org", team: null, version: 1 }, gets: { through: "share", team: null, version: 1 }, roles: ["manager"], canSave: true, canDelete: false });
    expect(say(everyone)).toEqual([FIRST, "When this person has AI Studio, the app opens with everyone in the company.", "After this, it opens from your share.",
      "With AI Studio and the role Manager, this person can add or change some records, but cannot delete any."]);
    for (const c of [card("noStudio"), team, everyone]) for (const on of [true, false, null]) for (const words of [...say(c, on), ...cardNotes(c)]) {
      if (/ has the app| can (look|add|delete)|gets each|sees /.test(words)) expect(words).toMatch(/^(With|When this person has) AI Studio/);
    }
  });
  it("a person who has the app in another way", () => {
    expect(say(card("teamFront")).slice(0, 2)).toEqual(["This person has the app already, through the team Operations.", "Your share changes nothing now, because that way comes first."]);
    // The version of the team stays, so the card promises no new version from the share.
    expect(cardNotes(card("teamFront")).join(" ")).not.toContain("each new version");
    const old = person(card("teamFront"), { opens: { through: "org", team: null, version: 1 }, gets: { through: "share", team: null, version: 3 } });
    expect(say({ ...old, version: 3 }).slice(0, 2)).toEqual(["This person has the app already, with everyone in the company, at version 1. The newest version is 3.", "After this, the person has the app from you."]);
  });
  it("a paused app: not known, and never a no", () => {
    expect(say(card("paused"))).toEqual(["The app is paused, so nobody can use it now. What this person can do after the pause is not known yet."]);
    expect(say(card("pausedUnshare"))).toEqual(["The app is paused, so nobody can use it now. If this person keeps it after the pause is not known yet."]);
    // If the share comes first after the pause is not known, so no note promises a version.
    expect(cardNotes(card("paused")).join(" ")).not.toContain("new version");
    expect(card("paused").person).toMatchObject({ roles: null, canSave: null, canDelete: null, opens: null, gets: null });
  });
  it("a share that is there already has nothing to press", () => {
    expect(sharedAlready(card("already"))).toBe(true);
    expect(sharedAlready(card("pausedShared"))).toBe(true);
    expect(sharedAlready(card("shareNew"))).toBe(false);
    expect(say(card("already"))).toEqual(["You share the app with this person already, so nothing changes."]);
    expect(cardNotes(card("already"))).toEqual([]);
  });
});

describe("a card of a removal", () => {
  it("says what the person loses, what comes back and what does not", () => {
    expect(say(card("unshareRole"))).toEqual(["This person cannot open the app any more.", "This person loses the roles Accountant and Manager.",
      "If you share the app again, this person gets the role Accountant back.", "A new share does not bring back the role Manager."]);
    expect(say(card("unshareRole"), false)).toEqual(["This person cannot open the app any more."]);
    expect(cardNotes(card("unshareRole"))).toEqual(["Metorite sends no message about this."]);
  });
  it("a person who keeps the app through a team", () => {
    expect(say(card("teamKeeps"))[0]).toBe("This person keeps the app through the team Operations.");
    expect(removedWords(card("teamKeeps").person!)).toBe("Your share with Arjun Pillai is gone. This person still has the app in another way.");
  });
  it("a role by name that also comes from a team or from everyone: the card says that it comes back, and nothing against that", () => {
    const both = say(person(card("unshareRole"), { lost: ["accountant"], back: ["accountant"], namedRole: true }));
    expect(both).toEqual(["This person cannot open the app any more.", "This person loses the role Accountant.", "If you share the app again, this person gets the role Accountant back."]);
    // The person keeps each role now, and still loses the entry by name.
    const NAMED = "You gave this person a role by name. It goes too, and a new share does not bring it back.";
    expect(say(person(card("unshareRole"), { lost: [], back: [], namedRole: true }))).toContain(NAMED);
    expect(say(person(card("pausedUnshare"), { namedRole: true }))).toContain(NAMED);
  });
  it("a person who keeps the app, or loses it, with no AI Studio cannot open it now", () => {
    const NOW = "This person has no AI Studio, so cannot open the app now.";
    const keeps = person(card("teamKeeps"), { hasStudio: false });
    expect(say(keeps)).toEqual(["This person keeps the app through the team Operations.", NOW]);
    expect(removedWords(keeps.person!)).toBe("Your share with Arjun Pillai is gone. This person still has the app in another way, but has no AI Studio, so cannot open it now.");
    expect(say(person(card("unshareRole"), { hasStudio: false, lost: [], back: [], namedRole: false }))).toEqual([NOW, "Your share goes."]);
  });
  it("an account that is not active", () => {
    expect(say(person(card("unshareRole"), { active: false }))[0]).toBe("This account is not active now. Your share goes.");
  });
});

describe("reading an answer", () => {
  it("nobody gives a card with no person", () => expect(card("nobody")).toEqual({ act: "share", version: 1, paused: false, hash: null, readsApps: false, person: null }));
  it("a paused answer with a fact that nobody can know gives no card", () => {
    const p = real.paused.body;
    for (const over of [{ roles: [] }, { can_save: false }, { can_delete: false }]) {
      expect(parseCheck({ ...p, asked: [{ ...p.asked[0], people: [{ ...p.asked[0].people[0], ...over }] }] }, "share"), JSON.stringify(over)).toBeNull();
    }
  });
  it("a body that does not read gives no card", () => {
    const good = real.shareNew.body;
    const one = good.asked[0].people[0];
    const bad = (over: object) => parseCheck({ ...good, asked: [{ ...good.asked[0], people: [{ ...one, ...over }] }] }, "share");
    expect(bad({})).not.toBeNull();
    for (const over of [{ roles: null }, { can_save: null }, { gets: null }, { gets: { through: "x" } }, { shared: undefined }, { guest: "no" }, { email: "" }]) expect(bad(over), JSON.stringify(over)).toBeNull();
    expect(parseCheck({ ...good, share_hash: "x" }, "share")).toBeNull();
    expect(parseCheck(good, "unshare")).toBeNull();
    expect(parseCheck({ ...good, asked: [...good.asked, ...good.asked] }, "share")).toBeNull();
    expect(parseCheck({ ...good, asked: [{ ...good.asked[0], result: "many", people: [one, one] }] }, "share")).toBeNull();
  });
  it("a removal that does not say which roles go gives no card", () => {
    const good = real.unshareRole.body;
    const bad = (over: object) => parseCheck({ ...good, asked: [{ ...good.asked[0], people: [{ ...good.asked[0].people[0], ...over }] }] }, "unshare");
    expect(bad({})).not.toBeNull();
    for (const over of [{ roles_lost: null }, { roles_lost: undefined }, { roles_back: null }, { roles_back: "clerk" }]) expect(bad(over), JSON.stringify(over)).toBeNull();
  });
});

describe("the window", () => {
  const who = (over: object) => ({ ...NO_ACCESS, authenticated: true, ...over });
  it("only a member with the right to publish may share", () => {
    expect(mayShareApp(who({ capabilities: ["studio:publish"] }))).toBe(true);
    expect(mayShareApp(who({ capabilities: ["studio"], role: "admin" }))).toBe(false);
    // Before the session answers, no word says that the right is missing.
    expect(mayShareApp(NO_ACCESS)).toBe(true);
  });
  it("the tab of the roles needs the right, the roles on and an audience", () => {
    const data = page("people");
    expect(showsRolesTab(true, "on", data)).toBe(true);
    for (const roles of ["off", "failed", "loading"] as const) expect(showsRolesTab(true, roles, data)).toBe(false);
    expect([showsRolesTab(false, "on", data), showsRolesTab(true, "on", null)]).toEqual([false, false]);
    expect((["on", "off", "failed", "loading"] as const).map(rolesKnown)).toEqual([true, false, null, null]);
  });
  it("the field leaves out the reader, and each person that the reader shares with", () => {
    const entry = (subject: string) => ({ subject, displayName: subject, kind: "person" as const });
    const data = page("people");
    const theirs = { ...data, people: data.people.map((p, i) => (i === 0 ? { ...p, mine: false } : p)) };
    const entries = ["asha@x.test", "new@x.test", ...data.people.map((p) => p.email)].map(entry);
    expect(shareHits(entries, data, " Asha@X.test ").map((h) => h.id)).toEqual(["new@x.test"]);
    // The share of somebody else stays in the field, and the card says why the reader cannot add one.
    expect(shareHits(entries, theirs, "asha@x.test").map((h) => h.id)).toEqual(["new@x.test", data.people[0].email]);
    expect(shareHits(entries, null, "asha@x.test")).toHaveLength(4);
  });
  it("the button shows for the sharing at once, and without it only when the roles are on", () => {
    expect([null, false, true].map((on) => buttonShows(true, on))).toEqual([true, true, true]);
    expect([null, false, true].map((on) => buttonShows(false, on))).toEqual([false, false, true]);
  });
});

describe("the list and the field", () => {
  it("the line under a name", () => {
    expect(page("people").people.map((p) => [p.name, p.mine, personWords(p)])).toEqual([
      ["Karthik Iyer", true, null], ["Rohan Mehta", true, null], ["Vikram Das", true, "Has no AI Studio, so cannot open the app."]]);
    expect(personWords(page("teamPeople").people[0])).toBe("Has the app through the team Operations too.");
    expect(personWords({ ...page("people").people[0], mine: false })).toBe("Somebody else shared the app with this person, so you cannot take it back.");
    expect(personWords({ ...page("people").people[0], through: "copy" })).toBe("Uses a private copy of the app.");
  });
  it("the field offers people only, and nobody who has the share already", () => {
    const entries = [{ subject: "a@x.test", displayName: "Ana", kind: "person" as const }, { subject: "b@x.test", displayName: "Ben", kind: "person" as const }, { subject: "group:sales", displayName: "Sales", kind: "group" as const, memberCount: 2 }];
    expect(personHits(entries, ["b@x.test"]).map((h) => h.id)).toEqual(["a@x.test"]);
  });
  it("what stands in front of a share", () => {
    expect(blockOf(page("people"), null)).toBeNull();
    expect(blockOf(page("notKeptAudience"), null)).toMatchObject({ offer: "keep", words: expect.stringMatching(/^This app ends on .+\. Keep it first\. Then you can share it\.$/) });
    expect(blockOf(page("archivedAudience"), { until: null })).toEqual({ offer: "restore", words: "This app is archived, so nobody can open it." });
    expect(blockOf(page("archivedAudience"), null)).toMatchObject({ offer: null });
    expect(blockOf(page("archivedAudience"), "unknown")).toEqual({ offer: "read", words: "We could not read if your own copy of this app is archived. Try again." });
    expect(blockOf({ ...page("people"), liveVersion: null, installs: [] }, null)).toEqual({ offer: null, words: "Publish the app first. Then you can share it." });
    expect(blockOf(page("pausedAudience"), null)).toBeNull();
    expect(endsWords("2026-12-05T10:00:00Z", false, true)).toMatch(/^This app ended on /);
    expect(endsWords("x")).toBe("This app has an end date. Keep it first. Then you can share it.");
    expect(archivedWords("2026-12-05T10:00:00Z")).toMatch(/You can restore it until .*2026\.$/);
  });
  it.each(["org", "group"])("with a %s install too, the words speak of the own copy, and never of the app", (kind) => {
    const team = page("teamPeople").installs.find((i) => i.kind === "group")!;
    const wide = { ...team, kind, scope: kind === "org" ? "org" : team.scope } as typeof team;
    const own = page("notKeptAudience").installs[0];
    const ends = blockOf({ ...page("notKeptAudience"), installs: [wide, own] }, null)!;
    expect(ends).toMatchObject({ offer: "keep", words: expect.stringMatching(/^Your own copy of this app ends on /) });
    const old = blockOf({ ...page("archivedAudience"), installs: [wide] }, { until: "2027-01-25T10:00:00Z" })!;
    expect(old).toMatchObject({ offer: "restore", words: expect.stringMatching(/^Your own copy of this app is archived, so you cannot share it\. You can restore it until /) });
    for (const b of [ends, old]) expect(b.words).not.toMatch(/nobody|^This app/);
  });
  it("somebody with a private copy still opens the app, so the words do not say that nobody can", () => {
    expect(blockOf({ ...page("archivedAudience"), copies: 1 }, { until: null })!.words).not.toContain("nobody");
  });
  it("the words of an approval, in each state of the review", () => {
    expect(approvalWords(2, "auto")).toBe("Version 2 holds program code, so another person with the right to publish apps must approve it first. Then you can share the app.");
    expect(approvalWords(2, "pending")).toContain("waits for an approval");
    expect(approvalWords(null, "rejected")).toContain("somebody refused it");
  });
  it("a name of another person is shown with its hidden characters, and a person with no name has an address", () => {
    expect(cardTitle("share", personName({ name: "\u202Enna", email: "a@x.test" }))).toBe("Share the app with [U+202E]nna?");
    expect(personName({ name: " ", email: "a@x.test" })).toBe("a@x.test");
  });
});
