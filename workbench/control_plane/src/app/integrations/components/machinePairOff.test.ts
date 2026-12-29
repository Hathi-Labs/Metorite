// FORGE-8d-3 (task 6932): with `FORGE_ORGS` off, the "AI agents" page draws the
// same rows and the same words as before the slice. The fixture is the markup of
// `AgentsView.tsx` at `97a3950cbe`, the commit before it. Spec:
// `metorite_forge.md` §14.2, "FORGE-8d-3, dark".
//
// The rows below are the worst case: two tokens of one machine that would pair
// at once with `quick_start` on. A wanted change of the old page writes the
// fixture again: `UPDATE_PAIR_FIXTURE=1 npx vitest run <this file>`.
import { readFileSync, writeFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { put } from "@/lib/dataCache";

import { MY_AGENTS_KEY, ORG_AGENTS_KEY, type AgentConnection, type MyAgents } from "../lib/agents";
import AgentsView from "./AgentsView";

const FIXTURE = new URL("./__fixtures__/agentsView.forgeOff.html", import.meta.url);
const NOW = Date.parse("2026-12-27T12:00:00Z");

const row = (id: string, over: Partial<AgentConnection> = {}): AgentConnection => ({
  id,
  member_email: "priya@acme.example",
  client_name: "My PC",
  client_origin: "urn:metorite:box",
  scopes: ["projects:read", "projects:write"],
  pinned_projects: ["p1"],
  include_personal: false,
  created_at: "2026-12-27T10:00:00+00:00",
  last_used_at: null,
  expires_at: "2027-01-05T10:00:00+00:00",
  credential: "box",
  last_seen_addr: null,
  addr_changed_at: null,
  ...over,
});

const ROWS = [
  row("agent"),
  row("runner", {
    scopes: ["box:runner"],
    pinned_projects: [],
    created_at: "2026-12-27T10:00:01+00:00",
    last_seen_addr: "203.0.113.7",
    addr_changed_at: "2026-12-27T11:00:00+00:00",
  }),
  row("editor", { credential: "oauth", client_name: "Claude Code", client_origin: "https://claude.ai" }),
];

const page = (mine: MyAgents) => {
  put(MY_AGENTS_KEY, mine);
  put(ORG_AGENTS_KEY, mine.connections);
  return renderToStaticMarkup(createElement(AgentsView, { canManageOrg: true }));
};

beforeEach(() => void vi.useFakeTimers({ now: NOW }));
afterEach(() => void vi.useRealTimers());

describe("the page with FORGE_ORGS off", () => {
  it("is byte-equal to the page before the slice", () => {
    const html = page({ connections: ROWS, changeAccess: true, quickStart: false });
    if (process.env.UPDATE_PAIR_FIXTURE) writeFileSync(FIXTURE, html);
    expect(html).toContain('data-agent-id="runner"');
    expect(html).toBe(readFileSync(FIXTURE, "utf8"));
  });
});
