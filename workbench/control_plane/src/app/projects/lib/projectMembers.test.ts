/**
 * WS-64 PJM-2 (D-OP-18) — the words and the rules of the Members dialog.
 * Spec: project-docs/specs/one_projects_app.md §9g.3 rules 6 and 7.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  type MembersRead,
  type ProjectMember,
  askBeforeAudience,
  askBeforeRemove,
  askBeforeRole,
  askLine,
  audienceOf,
  canChange,
  canLeave,
  canShare,
  memberHint,
  memberName,
  memberSections,
  openAboveNote,
  readOnlyNote,
  shareFaces,
  shareLabel,
} from "./projectMembers";

const row = (over: Partial<ProjectMember> = {}): ProjectMember => ({
  grant_id: "g1",
  subject: "riya@acme.test",
  kind: "person",
  name: "Riya",
  role: "member",
  lead: false,
  you: false,
  active: true,
  people: null,
  source: null,
  ...over,
});
const read = (over: Partial<MembersRead> = {}): MembersRead => ({
  members_on: true,
  personal: false,
  company: "Acme",
  rows: [row()],
  open_here: null,
  open_above: null,
  may_write: true,
  refusal: "",
  admins: [],
  ...over,
});

describe("the Share button", () => {
  it("shows only where projects have members, and never on a personal project", () => {
    expect(canShare(null)).toBe(false);
    expect(canShare({ members_on: false })).toBe(false);
    expect(canShare(read({ personal: true }))).toBe(false);
    expect(canShare(read())).toBe(true);
  });
  it("puts the admins first, and leaves out groups and people who left", () => {
    const rows = [
      row({ subject: "a", name: "A" }),
      row({ subject: "gone", active: false }),
      row({ subject: "group:crew", kind: "group" }),
      row({ subject: "b", name: "B", role: "admin" }),
    ];
    expect(shareFaces(rows).map((r) => r.subject)).toEqual(["b", "a"]);
  });
  it("counts people and groups in its name", () => {
    expect(shareLabel(read())).toBe("Share: 1 person");
    expect(shareLabel(read({ rows: [row(), row({ kind: "group", subject: "group:crew" }), row({ subject: "sam@acme.test" })] }))).toBe(
      "Share: 2 people and 1 group",
    );
    expect(shareLabel(read({ rows: [] }))).toBe("Share: no members yet");
  });
});

describe("the rows", () => {
  it("lists this project first, then each project above", () => {
    const up = { id: "s", name: "Marketing", hidden: false };
    const hidden = { id: null, name: null, hidden: true };
    const got = memberSections([
      row({ subject: "x", source: up }),
      row({ subject: "y" }),
      row({ subject: "z", source: hidden }),
      row({ subject: "w", source: up }),
    ]);
    expect(got.map((s) => [s.title, s.rows.map((r) => r.subject)])).toEqual([
      [null, ["y"]],
      ["From Marketing", ["x", "w"]],
      ["From a space you cannot see", ["z"]],
    ]);
  });
  it("changes only a grant of this project, and only for a person who may", () => {
    expect(canChange(read(), row())).toBe(true);
    expect(canChange(read(), row({ grant_id: null }))).toBe(false);
    expect(canChange(read({ may_write: false }), row())).toBe(false);
    expect(canChange(read(), row({ lead: true }))).toBe(false);
    expect(canLeave(row({ you: true }))).toBe(true);
    expect(canLeave(row({ you: true, lead: true }))).toBe(false);
  });
  it("names a person with no directory name by the address", () => {
    expect(memberName(row({ name: null }))).toBe("riya@acme.test");
    expect(memberName(row({ name: null, subject: "group:crew" }))).toBe("crew");
    expect(memberHint(row({ kind: "group", people: 1 }))).toBe("1 person");
    expect(memberHint(row({ active: false }))).toBe("riya@acme.test · cannot sign in");
  });
});

describe("the words", () => {
  it("says who can see the project", () => {
    expect(audienceOf(read())).toBe("members");
    expect(audienceOf(read({ open_here: "g" }))).toBe("company");
    const up = { id: "s", name: "Marketing", hidden: false };
    expect(audienceOf(read({ open_above: up }))).toBe("company");
    expect(openAboveNote(read({ open_above: up }))).toBe(
      "Marketing is open to everyone, so this project is too. Change it there.",
    );
    expect(openAboveNote(read())).toBeNull();
  });
  it("names three people to ask, and never a permission", () => {
    const admins = ["Asha", "Ravi", "Sam", "Tara"].map((name) => ({ address: `${name}@x`, name }));
    expect(askLine(read({ admins }))).toBe("Ask Asha, Ravi or Sam.");
    expect(askLine(read({ admins: admins.slice(0, 1) }))).toBe("Ask Asha.");
    expect(askLine(read())).toBe("Ask an organization admin.");
    expect(readOnlyNote(read({ admins }))).not.toMatch(/\w+:\w+/);
  });
});

describe("the product words (§9g.7)", () => {
  // A comment may name the permission. A sentence for a person may not.
  const code = (text: string) =>
    text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|\s)\/\/.*$/gm, "$1");
  it("names no permission in Projects, or in the guidance settings", () => {
    const src = fileURLToPath(new URL("../../..", import.meta.url));
    const found: string[] = [];
    for (const dir of ["app/projects", "app/settings/agents"]) {
      for (const rel of readdirSync(join(src, dir), { recursive: true }) as string[]) {
        if (!/\.tsx?$/.test(rel) || /\.test\.tsx?$/.test(rel)) continue;
        const text = code(readFileSync(join(src, dir, rel), "utf8"));
        if (text.includes("projects:settings:write")) found.push(`${dir}/${rel}`);
      }
    }
    expect(found).toEqual([]);
  });
});

describe("a person with two rows", () => {
  it("has one face and counts once", () => {
    const above = { id: "s", name: "Marketing", hidden: false };
    const rows = [row(), row({ role: "admin", grant_id: null, source: above })];
    expect(shareFaces(rows)).toHaveLength(1);
    expect(shareFaces(rows)[0].role).toBe("admin");
    expect(shareLabel(read({ rows }))).toBe("Share: 1 person");
  });
});

describe("the question before a write that takes your own access", () => {
  it("asks for your own row, your last way in and your admin role, and for nobody else", () => {
    expect(askBeforeRemove(row(), "Launch")).toBeNull();
    expect(askBeforeRemove(row({ you: true }), "Launch")?.title).toBe("Leave Launch?");
    // Nothing is deleted, and nothing happened yet.
    expect(askBeforeRemove(row({ you: true }), "Launch")).toMatchObject({
      icon: "LogOut", body: "You will no longer be a member by name. You can still open it.",
    });
    const group = row({ kind: "group", subject: "group:crew", name: "Crew", last_sight: true });
    expect(askBeforeRemove(group, "Launch")?.body).toContain("no longer see this project");
    expect(askBeforeRemove(row({ last_admin: true }), "Launch")?.body).toContain("no longer be a project admin");
  });
  it("asks before you give up your own admin role", () => {
    const me = row({ you: true, role: "admin", last_admin: true });
    expect(askBeforeRole(me, "member", "Launch")).not.toBeNull();
    expect(askBeforeRole(me, "admin", "Launch")).toBeNull();
    expect(askBeforeRole(row({ role: "admin" }), "member", "Launch")).toBeNull();
  });
  it("asks before Only members when only the company lets you in", () => {
    expect(askBeforeAudience(read({ open_last_sight: true }), "members", "Launch")).not.toBeNull();
    expect(askBeforeAudience(read({ open_last_sight: true }), "company", "Launch")).toBeNull();
    expect(askBeforeAudience(read(), "members", "Launch")).toBeNull();
  });
});
