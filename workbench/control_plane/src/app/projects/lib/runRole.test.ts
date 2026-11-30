import { describe, expect, it } from "vitest";

import { RUN_ROLES } from "./agentMap";
import { keepVerifiedBy, roleChip, verifiedByOf, verifiedByText } from "./runRole";

const run = (id: string, role: string | null, extra: Record<string, unknown> = {}) =>
  ({
    id,
    role: role as never,
    client_via: "mcp:claude.ai:claude-code",
    client_name: "Claude Code",
    client_host: "claude.ai",
    agent_label: null,
    started_at: "2026-11-29T10:00:00Z",
    ...extra,
  }) as Parameters<typeof verifiedByOf>[0][number];

describe("roleChip", () => {
  it("gives a word for each role of the spec", () => {
    expect(RUN_ROLES.map((r) => roleChip(r)?.label)).toEqual(["Orchestrator", "Builder", "Verifier", "Reviewer", "Merger"]);
    expect(roleChip("builder")?.title).toBe("Role: Builder");
  });
  it("gives no chip for no role or an unknown word", () => {
    expect(roleChip(null)).toBeNull();
    expect(roleChip(undefined)).toBeNull();
    expect(roleChip("")).toBeNull();
    expect(roleChip("admin")).toBeNull();
    expect(roleChip("toString")).toBeNull();
  });
});

describe("verifiedByOf", () => {
  it("gives nothing when no run has the role", () => {
    expect(verifiedByOf([])).toBeNull();
    expect(verifiedByOf([run("a", null), run("b", "builder"), run("c", "reviewer")])).toBeNull();
  });
  it("names the agent label of the verifier, open or ended", () => {
    const got = verifiedByOf([run("a", "builder"), run("v", "verifier", { agent_label: "qa-1", status: "completed" })]);
    expect(got).toEqual({ runId: "v", label: "Claude Code (qa-1) · claude.ai" });
    expect(verifiedByText(got!)).toBe("Verified by Claude Code (qa-1) · claude.ai");
  });
  it("takes the newest verifier run", () => {
    const got = verifiedByOf([
      run("old", "verifier", { agent_label: "qa-1", started_at: "2026-11-28T10:00:00Z" }),
      run("new", "verifier", { agent_label: "qa-2", started_at: "2026-11-29T10:00:00Z" }),
    ]);
    expect(got?.runId).toBe("new");
  });
});

describe("a reopen of the verifier run", () => {
  it("keeps the line when the re-read has no verifier", () => {
    const held = verifiedByOf([run("v", "verifier", { agent_label: "qa-1" })]);
    // A member prompt reopens run v. The server clears its role.
    const after = verifiedByOf([run("v", null, { agent_label: null })]);
    expect(after).toBeNull();
    expect(keepVerifiedBy(held, after)).toEqual(held);
  });
  it("takes a newer verifier over the kept one", () => {
    const held = verifiedByOf([run("v", "verifier", { agent_label: "qa-1" })]);
    const read = verifiedByOf([run("w", "verifier", { agent_label: "qa-2" })]);
    expect(keepVerifiedBy(held, read)?.runId).toBe("w");
  });
  it("shows nothing when none was ever read", () => {
    expect(keepVerifiedBy(null, null)).toBeNull();
  });
});
