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

// Task 6066: a mail that nothing proves has no body, and the pane says why.
describe("a mail whose text cannot be read", () => {
  it("carries the words of the gateway beside the body, never in it", () => {
    const moved = mapEmail({ id: "m1", body_text: "", body_notice: "This mail moved." });
    expect(moved.bodyNotice).toBe("This mail moved.");
    expect(moved.bodyText).toBe("");
    expect(mapEmail({ id: "m2", body_notice: null }).bodyNotice).toBeUndefined();
  });
});
