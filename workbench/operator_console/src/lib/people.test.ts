import { describe, expect, it } from "vitest";

import type { MemberRow } from "./format";
import { findPeople, peopleFoot, personState, roleWords, STATE_TIP } from "./people";

const m = (email: string, status: string, seats: string[] = [], role = "member"): MemberRow => ({ email, role, status, seats });

describe("the state of a person", () => {
  it("🔴 says that it is the billing record, and not the app", () => {
    expect(STATE_TIP).toContain("From billing");
    expect(personState("active").text).toBe("Joined");
    // A held seat does not make an invited person joined.
    expect(personState("invited").text).toBe("Invited");
    expect(personState("").text).toBe("Not known");
  });
  it("says the role in a word", () => {
    expect([roleWords("owner"), roleWords("")]).toEqual(["Owner", "Not known"]);
  });
});

describe("the list", () => {
  const all = [m("ana@a.test", "active", ["core"], "owner"), m("bo@a.test", "invited"), m("cy@a.test", "removed")];
  it("filters by address, role and state", () => {
    const f = (q: string) => findPeople(all, q).map((r) => r.email[0]);
    expect([f(" ANA "), f("owner"), f("invited"), f(""), f("zz")]).toEqual([["a"], ["a"], ["b"], ["a", "b", "c"], []]);
  });
  it("never counts a removed person as one who waits for a seat", () => {
    expect(peopleFoot(3, all)).toEqual(["3 / 3", "1 with no seat"]);
    expect(peopleFoot(1, [all[0]])).toEqual(["1 / 1"]);
  });
});
