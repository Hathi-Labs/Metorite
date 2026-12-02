import { describe, expect, it } from "vitest";

import { countsSentence } from "./startOver";

describe("countsSentence with a Salesforce copy (MIR-1b)", () => {
  it("is as before for a Zoho-only org", () => {
    expect(countsSentence(0)).toBe("This CRM holds no records. The change removes the setup only.");
    expect(countsSentence(5, 0)).toBe("This change removes every record below. You cannot undo it.");
  });

  it("names the copy when it is the only thing the CRM holds", () => {
    const text = countsSentence(0, 4);
    expect(text).not.toContain("holds no records.");
    expect(text).toContain("Salesforce copy");
  });

  it("keeps the record sentence when both kinds exist", () => {
    expect(countsSentence(5, 4)).toBe("This change removes every record below. You cannot undo it.");
  });
});
