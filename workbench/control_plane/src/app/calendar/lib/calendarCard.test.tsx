/**
 * IN-9d: the result card on the calendar return (`?calendar_connected=`).
 *
 * Mutations caught, by test:
 * - the card draws with the flag off;
 * - the card draws on an error return;
 * - the card offers a build step for a calendar, or uses the wrong row.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { resultCardEnabled } from "../../integrations/lib/connectResult";
import { ConnectedCalendarsView } from "../components/CalendarConnections";
import { calendarResultCard, returnNotice } from "./calendarConnections";

const noop = () => undefined;
const LIST = { enabled: true, providers: { google: { available: true }, outlook: { available: true } }, connections: [] };

function draw(search: string, flag: "1" | "0"): string {
  vi.stubEnv("NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD", flag);
  try {
    return renderToStaticMarkup(
      createElement(ConnectedCalendarsView, {
        list: LIST,
        notice: returnNotice(new URLSearchParams(search)),
        connectError: null,
        connecting: null,
        syncingId: null,
        syncLines: {},
        now: Date.parse("2026-12-04T12:00:00Z"),
        onConnect: noop,
        onSync: noop,
        onAskDisconnect: noop,
        onDismissNotice: noop,
      }),
    );
  } finally {
    vi.unstubAllEnvs();
  }
}

describe("the calendar return result card", () => {
  it("shows the Google card with the unlocks line and no build offer", () => {
    const out = draw("calendar_connected=google", "1");
    expect(out).toContain('data-result-card="google_calendar"');
    expect(out).toContain("Show your Google events in Calendar and send tasks to it.");
    expect(out).not.toContain("Build an app");
    expect(out).not.toContain("Start from the template");
    expect(out).not.toContain("/integrations");
  });

  it("shows the Outlook card for an Outlook return", () => {
    expect(draw("calendar_connected=outlook", "1")).toContain('data-result-card="outlook_calendar"');
  });

  it("draws no card for an error return", () => {
    expect(draw("calendar_error=access_denied", "1")).not.toContain("data-result-card");
  });

  it("draws no card with the flag off, and the one line stays", () => {
    const out = draw("calendar_connected=google", "0");
    expect(out).not.toContain("data-result-card");
    expect(out).toContain("Connected. Your events appear in about a minute.");
    expect(calendarResultCard({ kind: "connected", provider: "google" }, {})).toBeNull();
    expect(resultCardEnabled({})).toBe(false);
  });
});
