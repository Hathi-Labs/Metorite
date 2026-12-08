// DIG-3 (task 5254, incident 5248): a mail with no date reads "No date" in
// the list, the thread view and the reading pane. It never shows the time now.
import { describe, expect, it } from "vitest";

import { mapEmail } from "./api";
import { NO_DATE, fullDateLabel, timeLabel } from "./utils";

describe("a mail with no date", () => {
  it("maps to a null receivedAt, never the time now", () => {
    expect(mapEmail({ id: "m1", received_at: null }).receivedAt).toBeNull();
    expect(mapEmail({ id: "m2" }).receivedAt).toBeNull();
    expect(mapEmail({ id: "m3", received_at: "2026-06-17T14:30:00Z" }).receivedAt).toBe(
      "2026-06-17T14:30:00Z",
    );
  });

  it("reads No date in the list and the reading pane", () => {
    for (const value of [null, undefined, "", "not a date"]) {
      expect(timeLabel(value)).toBe(NO_DATE);
      expect(fullDateLabel(value)).toBe(NO_DATE);
    }
    expect(NO_DATE).toBe("No date");
  });

  it("still formats a real date", () => {
    const iso = "2020-06-17T14:30:00Z";
    expect(timeLabel(iso)).not.toBe(NO_DATE);
    expect(fullDateLabel(iso)).toContain("2020");
  });
});
