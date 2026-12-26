import { describe, expect, it } from "vitest";

import { joinedNames, joinedNotice } from "./joinedNotice";

const bo = { subject: "bo@x.io", name: "Bo Rao" };

describe("PJM-8: a message names the people who joined", () => {
  it("uses the name, and the left half of the address with no name", () => {
    expect(joinedNotice([bo])).toBe("Added Bo Rao to the project. Remove them in Share.");
    expect(joinedNotice([{ subject: "al@x.io" }])).toContain("Added al to");
  });

  it("names a person once, and two people with one name twice", () => {
    expect(joinedNames([bo, bo])).toBe("Bo Rao");
    expect(joinedNames([bo, { subject: "bo2@x.io", name: "Bo Rao" }])).toBe("Bo Rao, Bo Rao");
  });

  it("is silent when nobody joined", () => {
    expect(joinedNotice([])).toBeNull();
    expect(joinedNotice(null)).toBeNull();
  });
});
