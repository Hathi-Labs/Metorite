/**
 * WS-61 KB-2r1: the words and the grants mapping of "Who can see". Each case
 * is written so the obvious wrong build fails it.
 */
import { describe, expect, it } from "vitest";

import {
  accessError,
  accessSummary,
  draftOf,
  grantsOf,
  hasAccessPanel,
  joinNames,
  levelChoices,
  orgLabel,
  peopleOptions,
  removeOrgCopy,
  removesOrg,
  sameDraft,
  STALE_PERSON,
  STALE_TEAM,
  teamOptions,
  toggleSubject,
  type SpaceAccessRead,
} from "./spaceAccess";

const read = (over: Partial<SpaceAccessRead> = {}): SpaceAccessRead => ({
  space_id: "s1",
  grants: [],
  groups: [
    { slug: "sales", display_name: "Sales" },
    { slug: "hr", display_name: "HR" },
  ],
  members: [
    { email: "asha@x.test", display_name: "Asha Rao" },
    { email: "ravi@x.test", display_name: "ravi@x.test" },
  ],
  org_name: "Acme",
  owner_email: null,
  can_change_org: true,
  ...over,
});

describe("hasAccessPanel", () => {
  it("is for a manager of a space that is not a me space", () => {
    expect(hasAccessPanel({ kind: "team", level: "manage" })).toBe(true);
    expect(hasAccessPanel({ kind: "company", level: "manage" })).toBe(true);
    expect(hasAccessPanel({ kind: "me", level: "manage" })).toBe(false);
    expect(hasAccessPanel({ kind: "team", level: "write" })).toBe(false);
    expect(hasAccessPanel({ kind: "team", level: "read" })).toBe(false);
  });
});

describe("draftOf and grantsOf", () => {
  it("splits the grants by kind and puts them back in a fixed order", () => {
    const draft = draftOf(read({
      grants: [
        { subject: "ravi@x.test", level: "manage" },
        { subject: "group:sales", level: "write" },
        { subject: "org", level: "read" },
      ],
    }));
    expect(draft).toEqual({ org: "read", groups: { sales: "write" }, people: { "ravi@x.test": "manage" } });
    expect(grantsOf(draft)).toEqual([
      { subject: "org", level: "read" },
      { subject: "group:sales", level: "write" },
      { subject: "ravi@x.test", level: "manage" },
    ]);
  });

  it("sends no org grant when Everyone has no access", () => {
    expect(grantsOf({ org: null, groups: {}, people: {} })).toEqual([]);
  });

  it("compares two drafts by the grants they send", () => {
    const a = { org: "read" as const, groups: { hr: "read" as const, sales: "write" as const }, people: {} };
    const b = { org: "read" as const, groups: { sales: "write" as const, hr: "read" as const }, people: {} };
    expect(sameDraft(a, b)).toBe(true);
    expect(sameDraft(a, { ...b, org: null })).toBe(false);
  });
});

describe("accessSummary", () => {
  it("says the effect in plain words, one sentence for each level", () => {
    const draft = { org: "read" as const, groups: { sales: "write" as const }, people: {} };
    expect(accessSummary(draft, read())).toBe("Everyone in Acme can read. Sales can edit.");
  });

  it("names the people and joins the names", () => {
    const draft = {
      org: null,
      groups: { hr: "read" as const },
      people: { "asha@x.test": "read" as const, "ravi@x.test": "manage" as const },
    };
    expect(accessSummary(draft, read())).toBe("HR and Asha Rao can read. ravi@x.test can manage.");
  });

  it("says who still sees a space with no grant", () => {
    expect(accessSummary({ org: null, groups: {}, people: {} }, read())).toBe(
      "Only the space owner and Knowledge admins can see this space.",
    );
  });

  it("names the org even when its name is not known", () => {
    expect(orgLabel(null)).toBe("Everyone in your organization");
    expect(orgLabel("  ")).toBe("Everyone in your organization");
    expect(orgLabel("Acme")).toBe("Everyone in Acme");
  });

  it("joins one, two and three names", () => {
    expect(joinNames(["A"])).toBe("A");
    expect(joinNames(["A", "B"])).toBe("A and B");
    expect(joinNames(["A", "B", "C"])).toBe("A, B and C");
  });
});

describe("the picker rows", () => {
  it("keeps a picked team that no longer exists, with words that say so", () => {
    const draft = { org: null, groups: { temp: "write" as const }, people: {} };
    const rows = teamOptions(read(), draft);
    expect(rows[0]).toEqual({ value: "temp", label: "temp", hint: STALE_TEAM });
    expect(rows.map((r) => r.value)).toEqual(["temp", "sales", "hr"]);
  });

  it("keeps a picked person who left, and shows an email under a name", () => {
    const draft = { org: null, groups: {}, people: { "gone@x.test": "read" as const } };
    const rows = peopleOptions(read(), draft);
    expect(rows[0]).toEqual({ value: "gone@x.test", label: "gone@x.test", hint: STALE_PERSON });
    expect(rows[1]).toEqual({ value: "asha@x.test", label: "Asha Rao", hint: "asha@x.test" });
    expect(rows[2].hint).toBe("");
  });

  it("adds a subject at read and takes it away again", () => {
    const added = toggleSubject({}, "sales");
    expect(added).toEqual({ sales: "read" });
    expect(toggleSubject(added, "sales")).toEqual({});
  });

  it("never offers a raise for a subject that no longer exists", () => {
    expect(levelChoices("write", true)).toEqual(["read", "write"]);
    expect(levelChoices("read", true)).toEqual(["read"]);
    expect(levelChoices("write", false)).toEqual(["read", "write", "manage"]);
    expect(levelChoices(undefined, false)).toEqual(["read", "write", "manage"]);
  });
});

describe("the confirm and the errors", () => {
  it("asks only when a save takes away the org grant", () => {
    const withOrg = { org: "read" as const, groups: {}, people: {} };
    const without = { org: null, groups: {}, people: {} };
    expect(removesOrg(withOrg, without)).toBe(true);
    expect(removesOrg(withOrg, { ...withOrg, org: "write" })).toBe(false);
    expect(removesOrg(without, without)).toBe(false);
  });

  it("names what the confirm removes", () => {
    const copy = removeOrgCopy(read(), "HR policies");
    expect(copy.body).toContain("Everyone in Acme loses access to \"HR policies\"");
    expect(copy.confirmLabel).toBe("Remove access for everyone");
  });

  it("shows the gateway's words for a 422 and a 403, and ours for the rest", () => {
    expect(accessError(422, "There is no group called x.", "fallback")).toBe("There is no group called x.");
    expect(accessError(403, "Granting 'org' on a space needs knowledge:manage.", "fallback")).toContain("knowledge:manage");
    expect(accessError(404, "Not found", "fallback")).toContain("can no longer open it");
    expect(accessError(500, "Knowledge answered 500", "fallback")).toBe("fallback");
    expect(accessError(null, "", "fallback")).toBe("fallback");
  });
});
