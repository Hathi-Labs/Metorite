import { describe, expect, it } from "vitest";
import {
  ROSTER_URL,
  emptyLine,
  joinedByDomain,
  plainText,
  purgeAlternative,
  removeCopy,
  rowsFor,
  splitRoster,
  DANGER_LINES,
  suspendCopy,
} from "./rosterView";
import { rowActions } from "./selfGuard";
import type { Member } from "@/app/settings/members/types";

function member(email: string, status: Member["status"]): Member {
  return { email, display_name: "", status, roles: [] };
}

const ROWS = [
  member("ana@acme.test", "active"),
  member("ben@acme.test", "invited"),
  member("cy@acme.test", "suspended"),
  member("dee@acme.test", "removed"),
];

describe("the mark of a join by domain (SGN-4e)", () => {
  it("marks `domain` only, and no row of an older gateway", () => {
    expect(joinedByDomain({ joined_by: "domain" })).toBe(true);
    for (const joined_by of ["", "Domain", "directory", undefined]) expect(joinedByDomain({ joined_by })).toBe(false);
    expect(joinedByDomain(ROWS[0])).toBe(false);
  });
});

describe("the roster read", () => {
  it("asks for the removed rows in the same request", () => {
    expect(ROSTER_URL).toBe("/api/admin/members?include_removed=true");
  });

  it("keeps removed people out of the live roster", () => {
    const { members, removed } = splitRoster(ROWS);
    expect(members.map((m) => m.email)).toEqual([
      "ana@acme.test",
      "ben@acme.test",
      "cy@acme.test",
    ]);
    expect(removed.map((m) => m.email)).toEqual(["dee@acme.test"]);
  });
});

describe("rowsFor", () => {
  const { members, removed } = splitRoster(ROWS);

  it("All leaves the removed people out", () => {
    expect(rowsFor("all", members, removed).map((m) => m.status)).toEqual([
      "active",
      "invited",
      "suspended",
    ]);
  });

  it("Removed shows only the removed people", () => {
    expect(rowsFor("removed", members, removed).map((m) => m.email)).toEqual([
      "dee@acme.test",
    ]);
  });

  it("each status pill shows its own status", () => {
    for (const s of ["active", "invited", "suspended"] as const) {
      const rows = rowsFor(s, members, removed);
      expect(rows).toHaveLength(1);
      expect(rows[0].status).toBe(s);
    }
  });

  it("an empty Removed list does not read like a failed load", () => {
    expect(emptyLine("removed")).toBe("Nobody has been removed.");
    expect(emptyLine("all")).toBe("No members here yet.");
  });
});

describe("purgeAlternative", () => {
  const line = (status: Member["status"]) =>
    plainText(purgeAlternative(member("x@acme.test", status)));
  const named = (status: Member["status"]) =>
    purgeAlternative(member("x@acme.test", status))
      .filter((p) => p.em)
      .map((p) => p.text);

  it("a removed person is not sent to a Remove that their row lacks", () => {
    expect(named("removed")).toEqual([]);
    expect(line("removed")).not.toContain("Remove");
    expect(line("removed")).not.toContain("recoverable");
    expect(line("removed")).toContain("already removed");
  });

  it("an invited person is pointed at Revoke invite, the button their row has", () => {
    expect(named("invited")).toEqual(["Revoke invite"]);
    expect(line("invited")).not.toContain("recoverable");
  });

  it("a signed-in person is still pointed at Remove", () => {
    for (const s of ["active", "suspended"] as const) {
      expect(named(s)).toEqual(["Remove"]);
      expect(line(s)).toContain("recoverable");
    }
  });
});

describe("removeCopy", () => {
  it("an invite is revoked, with no seal preview and no Suspend advice", () => {
    const c = removeCopy(member("ben@acme.test", "invited"));
    expect(c.title).toContain("Revoke the invite");
    expect(c.confirm).toBe("Revoke invite");
    expect(c.showSeal).toBe(false);
    // Suspend is not offered on an invited row, so the dialog must not
    // send the admin to it.
    expect(plainText(c.after)).not.toContain("Suspend");
    // Review round 1: an invited person holds no Core seat yet, so the copy
    // must make no claim about a seat.
    for (const text of [c.title, c.effect, plainText(c.after), c.confirm]) {
      expect(text.toLowerCase()).not.toContain("seat");
    }
  });

  it("a joiner by domain who is not in yet has no invite to revoke (SGN-4e)", () => {
    const joiner = { ...member("joe@acme.test", "invited"), joined_by: "domain" };
    const c = removeCopy(joiner);
    expect([c.title, c.confirm, c.showSeal]).toEqual(["Remove joe@acme.test?", "Remove", false]);
    expect([c.effect, plainText(c.after), DANGER_LINES.stopJoin].join(" ")).not.toMatch(/invitation|revoke|seat/i);
    expect(rowActions("owner@acme.test", joiner).removeLabel).toBe("Remove");
    // An admin invited them since, so now there is an invite.
    const invited = { ...joiner, invited_by: "owner@acme.test" };
    expect(removeCopy(invited).confirm).toBe("Revoke invite");
    expect(rowActions("owner@acme.test", invited).removeLabel).toBe("Revoke invite");
  });

  it("each dialog emphasises the control it names (round 3)", () => {
    const em = (status: Member["status"]) =>
      removeCopy(member("x@acme.test", status))
        .after.filter((p) => p.em)
        .map((p) => p.text);
    expect(em("invited")).toEqual(["Delete permanently"]);
    expect(em("active")).toEqual(["Suspend"]);
  });

  it("a signed-in person is removed, with the seal preview", () => {
    const c = removeCopy({
      ...member("ana@acme.test", "active"),
      display_name: "Ana",
    });
    expect(c.title).toBe("Remove Ana?");
    expect(c.confirm).toBe("Remove");
    expect(c.showSeal).toBe(true);
    expect(plainText(c.after)).toContain("use Suspend instead");
  });
});

describe("the Danger zone copy (task 7049)", () => {
  it("each act says if it can be undone", () => {
    expect(DANGER_LINES.suspend).toContain("You can undo this");
    expect(DANGER_LINES.remove).toContain("To bring them back");
    expect(DANGER_LINES.revoke).toContain("invite them again");
    expect(DANGER_LINES.purge).toContain("You cannot undo this");
  });

  it("a suspended person is told of no Suspend act, because there is none", () => {
    expect(plainText(removeCopy(member("sam@acme.test", "suspended")).after)).not.toContain("Suspend");
  });

  it("a suspend says what Activate does not give back (D271)", () => {
    expect(DANGER_LINES.suspend).toContain("team chats");
    expect(suspendCopy(member("ana@acme.test", "active")).body).toContain("team chat");
  });

  it("the Suspend question names the person and the way back", () => {
    const c = suspendCopy({ ...member("ana@acme.test", "active"), display_name: "Ana" });
    expect(c.title).toBe("Suspend Ana?");
    expect(c.body).toContain("ana@acme.test");
    expect(c.body).toContain("Activate");
  });
});
