import { describe, expect, it } from "vitest";

import { confirmLabel, countsSentence } from "./startOver";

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

describe("confirmLabel with a Salesforce copy (MIR-1b)", () => {
  it("is as before with no copy", () => {
    expect(confirmLabel(0)).toBe("Remove 0 records and continue");
    expect(confirmLabel(1, 0)).toBe("Remove 1 record and continue");
    expect(confirmLabel(1500)).toBe("Remove 1,500 records and continue");
  });

  it("names the copy when it is all there is", () => {
    expect(confirmLabel(0, 12)).toBe("Remove 12 Salesforce records and continue");
    expect(confirmLabel(0, 1)).toBe("Remove 1 Salesforce record and continue");
  });

  it("counts both kinds", () => {
    expect(confirmLabel(5, 12)).toBe("Remove 5 records and 12 Salesforce records and continue");
  });
});
