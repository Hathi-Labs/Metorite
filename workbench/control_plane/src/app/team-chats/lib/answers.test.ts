/** What the page of Mira's answers says (FO-71b part 5, task 6753). */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import {
  NOTHING_SHARED,
  REMOVE_LINE,
  SILENT_LINES,
  answersNotice,
  peopleLine,
  personLabel,
  personLine,
  shareLine,
  toggled,
  toggledKind,
  unknownFirst,
  withinChoices,
} from "./answers";
import type { GroupPerson, PeopleOfGroup } from "./api";

const ADMIN = { email: "asha@x.test", name: "Asha Rao" };
const person = (over: Partial<GroupPerson> = {}): GroupPerson => ({
  id: "3f2a9c1e-0000-4000-8000-000000000001", name: "Arun", phone: "910000000001",
  member: null, how: null, guest: false, ...over,
});
const group = (people: GroupPerson[], over: Partial<PeopleOfGroup> = {}): PeopleOfGroup => ({
  chat_id: "c1", title: "Dispatch", known: true, asked_at: null, people,
  unmatched: people.filter((p) => !p.member && !p.guest).length, ...over,
});
const dialog = readFileSync(path.join(__dirname, "../components/AnswersDialog.tsx"), "utf-8").replace(/\r\n/g, "\n");
const list = readFileSync(path.join(__dirname, "../components/GroupPeople.tsx"), "utf-8").replace(/\r\n/g, "\n");

describe("the notice of the group", () => {
  it("says that Mira reads and answers, whom she answers, and who sees it", () => {
    const words = answersNotice(ADMIN);
    for (const part of ["reads this group", "she can answer here", "If you work with us, tag Mira", "everyone here sees the answer", "Ask Asha Rao"]) {
      expect(words).toContain(part);
    }
  });

  it("stays true after an admin shares more, and promises no time and no right", () => {
    expect(answersNotice(ADMIN)).toContain("work that we choose to share with this group");
    expect(answersNotice(ADMIN)).not.toMatch(/only what|24|hours|can open/i);
  });
});

describe("what Mira shares", () => {
  it("is nothing more than the group by default", () => {
    expect(shareLine(NOTHING_SHARED)).toBe("Mira uses only what people said in this group.");
  });

  it("names the projects and the records", () => {
    expect(shareLine({ projects: ["p1"], records: { leads: [], deals: ["amount"] } })).toBe(
      "Mira uses what people said in this group, and also: 1 project, deals and leads.",
    );
    expect(shareLine({ projects: ["p1", "p2"], records: {} })).toContain("also: 2 projects.");
  });

  it("a new kind of record shares its name and no detail", () => {
    const on = toggledKind(NOTHING_SHARED, "deals");
    expect(on.records).toEqual({ deals: [] });
    expect(toggledKind(on, "deals")).toEqual(NOTHING_SHARED);
    expect(NOTHING_SHARED.records).toEqual({});
    expect(toggled(["a"], "b")).toEqual(["a", "b"]);
    expect(toggled(["a", "b"], "a")).toEqual(["b"]);
  });

  it("another team keeps only what it can open", () => {
    const share = { projects: ["p1", "p2"], records: { deals: ["amount"] } };
    const projects = [{ id: "p2", name: "Two", parent: null }];
    expect(withinChoices(share, { team: "ops", projects, records: false })).toEqual({ projects: ["p2"], records: {} });
    expect(withinChoices(share, { team: "ops", projects, records: true }).records).toEqual(share.records);
  });
});

describe("the people of the group", () => {
  it("shows the name, or the phone, and never an id", () => {
    expect(personLabel(person())).toBe("Arun");
    expect(personLabel(person({ name: " " }))).toBe("+910000000001");
    const nobody = person({ name: null, phone: null });
    expect(personLabel(nobody)).toBe("Someone with no name and no phone");
    expect(`${personLabel(nobody)} ${personLine(nobody)}`).not.toContain(nobody.id);
  });

  it("says who each person is", () => {
    expect(personLine(person())).toBe("+910000000001 · Mira does not know this person");
    expect(personLine(person({ guest: true }))).toContain("Guest");
    expect(personLine(person({ member: "meena.iyer@x.test", how: "matched" }))).toMatch(/· .+ in your company$/);
  });

  it("says why Mira is silent", () => {
    const known = person({ member: "a@x.test", how: "verified" });
    expect(peopleLine(undefined)).toBeNull();
    expect(peopleLine(group([known]))).toEqual({ bad: false, words: "Mira knows everyone in this group." });
    expect(peopleLine(group([known, person()]))).toMatchObject({ bad: true, words: expect.stringContaining("1 person here, so she stays silent") });
    expect(peopleLine(group([], { known: false }))).toMatchObject({ bad: true, words: expect.stringContaining("did not tell us") });
    expect(peopleLine(group([known, person({ guest: true })]))).toMatchObject({ bad: false, words: expect.stringContaining("no projects and no records") });
  });

  it("puts the unknown people first", () => {
    const known = person({ id: "k", member: "a@x.test" });
    expect(unknownFirst([known, person({ id: "g", guest: true }), person({ id: "u" })]).map((p) => p.id)).toEqual(["u", "g", "k"]);
  });
});

describe("the page", () => {
  it("sends no save for a turn-on before the tick, and lets off always go", () => {
    expect(dialog).toContain("on ? Boolean(team) && !loadingTeam && (!turnsOn || posted) : settings?.on === true;");
    expect(dialog).toContain("disabled={!maySave}");
  });

  it("shows what is saved after another admin changed it, and never saves over it", () => {
    expect(dialog).toMatch(/refused\.code === "changed"[\s\S]{0,140}show\(await readAnswers\(chat\.id\)\)/);
    // The second read failed: an old page never stays as "what is saved now".
    expect(dialog).toMatch(/catch \(again\) \{\s+setSettings\(null\);/);
  });

  it("takes the WhatsApp name as no proof: no search starts from it", () => {
    expect(list).not.toMatch(/fetchDirectory\((?!query\))/);
    expect(list).toContain("search={findMember}");
    expect(list).toContain("A person can write any name in WhatsApp.");
  });

  it("holds no flag, and no word of our own system", () => {
    const shown = [...Object.values(SILENT_LINES), REMOVE_LINE, answersNotice(ADMIN)].join(" ");
    expect(`${dialog}${list}${shown}`).not.toMatch(/_ORGS|FO-43b policy|\bscope\b|CRM/);
  });
});
