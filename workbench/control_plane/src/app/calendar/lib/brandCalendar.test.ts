/** AROH-3b (task 4244): the quoted calendar name takes the right article. */
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the calendar line", () => {
  it.each([
    ["", "Your tasks go to a 'Metorite' calendar when you schedule one."],
    ["aroh", "Your tasks go to an 'Aroh' calendar when you schedule one."],
  ])("with BRAND=%j", async (raw, want) => {
    vi.resetModules();
    vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
    const { connectedLine } = await import("@/app/calendar/lib/calendarConnections");
    const row = { account_email: "a@b.c", entry_count: 1, push_tasks: true, metorite_calendar: false };
    expect(connectedLine(row as never)).toContain(want);
  });
});
