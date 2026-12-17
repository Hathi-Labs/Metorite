// MEET-2: my own events on the grid, before and after the answer of the gateway.
import { describe, expect, it } from "vitest";

import { readExternal, type ExternalView } from "./externalEntries";
import { draftView, mergeCreated, STUCK_AFTER_MS, stuckIds } from "./useCreatedEvents";

const body = {
  title: "Plan",
  tz: "UTC",
  starts_at: "2026-12-14T14:30:00+00:00",
  ends_at: "2026-12-14T15:30:00+00:00",
  connection_id: "11111111-1111-4111-8111-111111111111",
  call: "meet" as const,
  guests: [{ email: "a@b.co" }],
};

const row = (over: Record<string, unknown> = {}) =>
  readExternal({
    id: "e1",
    kind: "event",
    source: "metorite",
    is_mine: true,
    title: "Plan",
    all_day: false,
    starts_at: "2026-12-14T14:30:00Z",
    ends_at: "2026-12-14T15:30:00Z",
    status: "confirmed",
    busy: true,
    invite_state: "sent",
    call: "meet",
    conference_url: "https://meet.google.com/abc-defg-hij",
    ...over,
  }) as ExternalView;

describe("the drawn event", () => {
  it("shows at once, as sending", () => {
    const v = draftView("local-1", body);
    expect(v).toMatchObject({ id: "local-1", source: "metorite", title: "Plan", pending: true });
    expect(v?.meeting).toEqual({ state: "pending", error: null, call: "meet", guests: [], sendFrom: null });
  });

  it("is a plain event when no account is named", () => {
    const v = draftView("local-2", { title: "Lunch", tz: "UTC", starts_at: body.starts_at, ends_at: body.ends_at });
    expect(v?.meeting).toBeNull();
    expect(v?.pending).toBe(false);
  });

  it("draws an all-day event", () => {
    const v = draftView("local-3", { title: "Away", tz: "UTC", start_date: "2026-12-14", end_date: "2026-12-15" });
    expect(v).toMatchObject({ allDay: true, startDate: "2026-12-14", endDate: "2026-12-15" });
  });
});

describe("a send that takes long", () => {
  it("is stuck only 2 minutes after this page first saw it, and never while it is tried again (review P1)", () => {
    const t0 = 1_000_000;
    // A row first seen now, on a page open for an hour, is not stuck.
    expect(stuckIds(["e1"], { e1: t0 }, t0 + 4000, new Set())).toEqual(new Set());
    expect(stuckIds(["e1"], {}, t0 + STUCK_AFTER_MS * 30, new Set())).toEqual(new Set());
    expect(stuckIds(["e1"], { e1: t0 }, t0 + STUCK_AFTER_MS, new Set())).toEqual(new Set(["e1"]));
    expect(stuckIds(["e1"], { e1: t0 }, t0 + STUCK_AFTER_MS, new Set(["e1"]))).toEqual(new Set());
  });
});

describe("the merge with the read", () => {
  it("keeps a local row that the read does not hold yet", () => {
    const merged = mergeCreated([], { e1: row() });
    expect(merged.map((v) => v.id)).toEqual(["e1"]);
  });

  it("lets the read win once it holds the same state", () => {
    const server = row({ title: "From the read" });
    expect(mergeCreated([server], { e1: row() })).toEqual([server]);
  });

  it("keeps the local state while its Try again is in flight", () => {
    const old = row({ invite_state: "failed", invite_error: "no_teams", conference_url: null });
    const merged = mergeCreated([old], { e1: row() }, new Set(["e1"]));
    expect(merged).toHaveLength(1);
    expect(merged[0].meeting?.state).toBe("sent");
  });

  it("lets the read win once nothing is in flight: a stale failed row never hides a sent one (review P1)", () => {
    const sent = row();
    const stale = row({ invite_state: "failed", invite_error: "server_error", conference_url: null });
    const merged = mergeCreated([sent], { e1: stale });
    expect(merged).toEqual([sent]);
    expect(merged[0].meeting?.state).toBe("sent");
  });
});
