// EA-20e (external_agent_access.md §10.10): the mark on a sign-in that nobody
// used and that ends soon. The runner has no DOM, so each part is a string.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { AgentConnection } from "../lib/agents";
import { AgentRow } from "./AgentsView";
import ConnectedComputers from "./ConnectedComputers";

const noop = () => undefined;

function agent(over: Partial<AgentConnection> = {}): AgentConnection {
  return {
    id: "c1",
    member_email: "a@x.test",
    client_name: "Claude Code",
    client_origin: "https://claude.ai",
    scopes: ["projects:read"],
    pinned_projects: [],
    include_personal: false,
    created_at: "2026-11-01T10:00:00+00:00",
    last_used_at: "2026-11-02T10:00:00+00:00",
    expires_at: "2027-01-30T10:00:00+00:00",
    credential: "oauth",
    ...over,
  };
}

const end = (works: boolean) => ({ ends_at: "2027-01-05T12:00:00+00:00", works });
const card = (row: AgentConnection) =>
  renderToStaticMarkup(createElement(AgentRow, { row, showMember: false, onRevoke: noop }));
const list = (rows: AgentConnection[]) =>
  renderToStaticMarkup(
    createElement(ConnectedComputers, {
      testId: "mine",
      items: rows.map((row) => ({ row })),
      loading: false,
      error: null,
      off: false,
      renderItem: () => null,
      onRemoveAll: noop,
      onStale: noop,
      readOf: rows,
    }),
  );

describe("the card of an unused sign-in", () => {
  it("says the day, and how to keep one that still works", () => {
    const html = card(agent({ unused_end: end(true) }));
    expect(html).toMatch(/Ends on [^<]*5[^<]*/);
    expect(html).toContain("To keep it, open the tool before that day.");
    expect(html).not.toContain("Expires");
  });

  it("asks for nothing when the tool can no longer sign in", () => {
    const html = card(agent({ unused_end: end(false) }));
    expect(html).toContain("It can no longer sign in");
    expect(html).toContain("You need to do nothing.");
    expect(html).not.toContain("To keep it");
  });

  it("shows no mark on each other sign-in", () => {
    const html = card(agent());
    expect(html).not.toContain("agent-unused-end");
    expect(html).toContain("Expires");
  });
});

describe("the closed line of the list", () => {
  it("shows that a sign-in inside ends soon", () => {
    expect(list([agent(), agent({ id: "c2", unused_end: end(false) })])).toContain("Ends soon");
    expect(list([agent(), agent({ id: "c2" })])).not.toContain("Ends soon");
  });
});
