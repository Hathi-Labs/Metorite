import { describe, expect, it } from "vitest";

import type { AgentConnection } from "@/app/integrations/lib/agents";

import { offeredPlaces, placeLine, placeOf, signInDay } from "./agentPlaces";

function conn(over: Partial<AgentConnection> = {}): AgentConnection {
  return {
    id: "c1",
    member_email: "you@example.com",
    client_name: "Claude Code (claude.ai)",
    client_origin: "https://claude.ai",
    scopes: ["projects:read", "projects:write"],
    pinned_projects: [],
    include_personal: false,
    created_at: "2026-11-21T09:00:00Z",
    last_used_at: null,
    expires_at: "2027-01-10T09:00:00Z",
    ...over,
  };
}

describe("the place of a connection", () => {
  it("prints the name, the detail and the start of the server", () => {
    const row = conn({
      place: { name: "metorite-home", detail: "Server", starts: "now", starts_text: "Starts right away", offer: true, order: 0 },
    });
    expect(placeOf(row)).toEqual({ id: "c1", name: "metorite-home", detail: "Server", startsText: "Starts right away" });
    expect(placeLine(placeOf(row))).toBe("metorite-home · Server · Starts right away");
  });

  it("falls back to the client and the day of an old gateway", () => {
    expect(placeOf(conn())).toEqual({
      id: "c1",
      name: "claude.ai, signed in 21 Nov 2026",
      detail: null,
      startsText: null,
    });
    expect(signInDay("not a date")).toBe("");
  });

  it("sorts by the order of the server and drops a row that is not offered", () => {
    const place = (order: number, offer = true) => ({
      name: "x", detail: null, starts: "offline", starts_text: "Not connected since 8 Dec", offer, order,
    });
    const rows = [conn({ id: "b", place: place(1) }), conn({ id: "gone", place: place(0, false) }), conn({ id: "a", place: place(0) })];
    expect(offeredPlaces(rows).map((r) => r.id)).toEqual(["a", "b"]);
    expect(offeredPlaces(null)).toEqual([]);
  });
});
