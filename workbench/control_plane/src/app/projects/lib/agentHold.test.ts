/**
 * WS-55 EA-14a — one AI for each task: the holder line, stale, and Release.
 *
 * Mutations caught, by test:
 * - the panel line loses the client, or the time ("since", task 3913), or
 *   reads no time for a queued run where the card reads created_at;
 * - the panel line ignores a display name from `labels` or `member_name`;
 * - the panel line words the hold differently from the card (`holderLine`);
 * - the panel line drops the SW-7b session label;
 * - `canReleaseRun` offers Release to a stranger, hides it from the run's
 *   member, an assignee or an admin, or offers it on a closed run;
 * - the confirm text promises that the task is finished, or loses what stays;
 * - `AgentRunPanel` stops drawing the held-by line, the stale word, or the
 *   Release control behind a confirm (the source read at the end).
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  OPEN_RUN_STATUSES,
  RELEASE_ADMIN_PERMISSION,
  RELEASE_COPY,
  STALE_HOLD_TEXT,
  canReleaseRun,
  heldByLine,
  holderLine,
  releaseBody,
  runHolderFree,
} from "./agentRuns";

const run = {
  member_email: "Priya@Example.test",
  member_name: "Priya Rao",
  client_via: "mcp:claude.ai:claude-code",
  client_name: null,
  client_host: null,
  started_at: "2026-11-22T09:14:00Z",
};
/** The clock of the test: later on the day of the hold, in UTC. */
const NOW = Date.parse("2026-11-22T15:00:00Z");
const line = (r: Parameters<typeof heldByLine>[0], labels?: ReadonlyMap<string, string>) =>
  heldByLine(r, labels, NOW, "UTC");

describe("heldByLine", () => {
  it("names the client, the member and the time of the hold (task 3913)", () => {
    expect(line(run)).toBe("Worked by Claude Code for Priya Rao since 09:14");
  });

  it("words the hold exactly as the task card does", () => {
    const card = holderLine(
      {
        member: run.member_email,
        member_name: run.member_name,
        client_via: run.client_via,
        since: run.started_at,
      },
      undefined,
      NOW,
      "UTC",
    );
    expect(line(run)).toBe(card);
  });

  it("prefers the name from the labels, then member_name, then the address", () => {
    const labels = new Map([["priya@example.test", "Priya R."]]);
    expect(line(run, labels)).toBe("Worked by Claude Code for Priya R. since 09:14");
    expect(line({ ...run, member_name: null })).toBe(
      "Worked by Claude Code for Priya@Example.test since 09:14",
    );
  });

  it("uses the curated client name of the gateway when it sends one", () => {
    expect(line({ ...run, client_name: "Cursor" })).toContain("Worked by Cursor for");
  });

  it("keeps the SW-7b session label beside the client", () => {
    expect(line({ ...run, agent_label: "backend-worker-3" })).toBe(
      "Worked by Claude Code (backend-worker-3) for Priya Rao since 09:14",
    );
  });

  it("gives the day for a hold of another day, and drops since with no start", () => {
    expect(line({ ...run, started_at: "2026-11-20T09:14:00Z" })).toBe(
      "Worked by Claude Code for Priya Rao since 20 Nov",
    );
    expect(line({ ...run, started_at: null })).toBe("Worked by Claude Code for Priya Rao");
  });

  it("falls back to created_at as the card does, for a queued run with no start", () => {
    // held_by_of reads COALESCE(started_at, created_at) of the same run.
    expect(line({ ...run, started_at: null, created_at: "2026-11-22T08:05:00Z" })).toBe(
      "Worked by Claude Code for Priya Rao since 08:05",
    );
  });
});

describe("canReleaseRun", () => {
  const open = { member_email: "priya@example.test", status: "in_progress" as const };

  it("allows the run's member, an assignee and an admin", () => {
    expect(canReleaseRun(open, { me: "PRIYA@example.test" })).toBe(true);
    expect(canReleaseRun(open, { me: "lee@example.test", assignees: ["Lee@example.test"] })).toBe(
      true,
    );
    expect(canReleaseRun(open, { me: "root@example.test", isAdmin: true })).toBe(true);
  });

  it("refuses a stranger and a caller with no address", () => {
    expect(canReleaseRun(open, { me: "eve@example.test", assignees: ["lee@example.test"] })).toBe(
      false,
    );
    expect(canReleaseRun(open, { me: "" })).toBe(false);
    expect(canReleaseRun(open, {})).toBe(false);
  });

  it("offers nothing on a run that is closed", () => {
    for (const status of ["completed", "stopped", "failed", "abandoned", "released"] as const) {
      expect(canReleaseRun({ ...open, status }, { me: "priya@example.test", isAdmin: true })).toBe(
        false,
      );
    }
    for (const status of OPEN_RUN_STATUSES) {
      expect(canReleaseRun({ ...open, status }, { me: "priya@example.test" })).toBe(true);
    }
  });
});

describe("the words", () => {
  it("say what a release keeps and what it allows", () => {
    const text = releaseBody("Claude Code");
    expect(text).toContain("Claude Code gives this task up");
    expect(text).toContain("The assignees stay. The task moves to its lane");
    expect(text).toContain("Another AI session can then claim it");
    expect(RELEASE_COPY.confirm).toBe("Release task");
    expect(STALE_HOLD_TEXT).toBe("stale");
  });
});

describe("AgentRunPanel", () => {
  const source = readFileSync(
    fileURLToPath(new URL("../components/AgentRunPanel.tsx", import.meta.url)),
    "utf8",
  );

  it("draws the held-by line, the stale word and a Release behind a confirm", () => {
    expect(source).toContain("data-agent-held-by");
    expect(source).toContain("heldByLine(run, personLabels)");
    expect(source).toContain("runHolderFree(run)");
    expect(source).not.toContain("run.lease_expired");
    expect(source).toContain("STALE_HOLD_TEXT");
    expect(source).toContain("data-agent-release");
    expect(source).toContain("agentRunsApi.release(");
    // The control opens the confirm. It never calls the route itself.
    expect(source).toMatch(/onClick=\{\(\) => setConfirmRelease\(true\)\}/);
    expect(source).toMatch(/onConfirm=\{\(\) => void release\(\)\}/);
  });

  it("offers Release to an admin by the release permission, not is_admin (H-409 item 2)", () => {
    // `is_admin` is `admin:members:read`, which a manager holds. Ending the
    // run of another member is a write, so the panel reads the slug that the
    // gateway reads. The Python fence holds the two slugs equal.
    expect(RELEASE_ADMIN_PERMISSION).toBe("admin:members:manage");
    expect(source).toContain("isAdmin: hasCapability(access, RELEASE_ADMIN_PERMISSION)");
    expect(source).not.toContain("access.is_admin");
  });
});

describe("runHolderFree (SW-4)", () => {
  it("reads the server holder-free answer, so a dead connection reads free", () => {
    expect(runHolderFree({ holder_free: true, lease_expired: false })).toBe(true);
    expect(runHolderFree({ holder_free: false, lease_expired: true })).toBe(false);
  });
  it("falls back to lease_expired for a gateway before SW-4", () => {
    expect(runHolderFree({ lease_expired: true })).toBe(true);
    expect(runHolderFree({})).toBe(false);
  });
});
