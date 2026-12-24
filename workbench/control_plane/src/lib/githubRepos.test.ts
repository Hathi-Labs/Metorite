// The words and the decisions of the repository screens (SF-7a, task 4380).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  GATEWAY_DETAILS,
  type GitHubRepoRow,
  readRepoList,
  repoFailureText,
  repoRowView,
  saveRepoIssues,
} from "./githubRepos";

const row = (over: Partial<GitHubRepoRow> = {}): GitHubRepoRow => ({
  repo_id: 7,
  full_name: "acme/api",
  private: true,
  issues_enabled: false,
  enabled_at: null,
  enabled_by: null,
  intake_project_id: null,
  linked: false,
  linked_project_id: null,
  suggested_intake_project_ids: ["p1", "p2"],
  ...over,
});

const NAMES = new Map([
  ["p1", "Support"],
  ["p2", "Website"],
]);

function stub(body: unknown, status = 200) {
  const spy = vi.fn(async (_url: string, _init?: RequestInit) =>
    new Response(JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", spy);
  return spy;
}

beforeEach(() => vi.unstubAllGlobals());

describe("the list read", () => {
  it("draws nothing with the flag off, and for a member with no right", async () => {
    for (const status of [404, 403, 401]) {
      stub({ detail: "not_available" }, status);
      expect(await readRepoList()).toEqual({ state: "hidden" });
    }
  });

  it("shares one read between two callers at one time", async () => {
    const spy = stub({ connected: true, repositories: [] });
    await Promise.all([readRepoList(), readRepoList()]);
    expect(spy).toHaveBeenCalledTimes(1);
    await readRepoList();
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("reads the list", async () => {
    stub({ connected: false, repositories: [] });
    expect(await readRepoList()).toEqual({
      state: "ready",
      data: { connected: false, repositories: [] },
    });
  });

  it("says what happened on a failure, with no sign-in words", async () => {
    for (const [body, status] of [
      [{ detail: "failed" }, 502],
      [{ detail: "rate_limited" }, 503],
      [{ nope: 1 }, 200],
    ] as const) {
      stub(body, status);
      const read = await readRepoList();
      expect(read.state).toBe("error");
      expect(JSON.stringify(read)).not.toMatch(/sign[ -]?in/i);
    }
  });
});

describe("the opt-in write", () => {
  it("sends the setting and takes the row back", async () => {
    const spy = stub(row({ issues_enabled: true, intake_project_id: "p1" }));
    const saved = await saveRepoIssues(7, { issues_enabled: true, intake_project_id: "p1" });
    expect(saved.ok).toBe(true);
    expect(spy.mock.calls[0][0]).toBe("/api/integrations/github/app/repos/7");
    expect(spy.mock.calls[0][1]?.method).toBe("PUT");
    expect(JSON.parse(String(spy.mock.calls[0][1]?.body))).toEqual({
      issues_enabled: true,
      intake_project_id: "p1",
    });
  });

  it("turns a refusal into a plain sentence", async () => {
    stub({ detail: "failed" }, 500);
    expect(await saveRepoIssues(7, { issues_enabled: false })).toEqual({
      ok: false,
      text: "The change did not save. Try again.",
    });
  });
});

describe("the failure words", () => {
  it("keeps the sentences of the gateway and names a 409", () => {
    expect(repoFailureText(422, "Pick an intake project.")).toBe("Pick an intake project.");
    expect(repoFailureText(409, "")).toMatch(/has a link already/);
    expect(repoFailureText(403, "Missing permission")).toBe(
      "Only an admin of Integrations can change this.",
    );
    for (const status of [400, 401, 403, 404, 409, 422, 502, 503]) {
      expect(repoFailureText(status, "failed")).not.toMatch(/sign[ -]?in/i);
    }
  });

  it("each pass-through sentence is one that the gateway sends", () => {
    const root = join(__dirname, "../../../../apps/services/gateway/gateway");
    const source = [
      "github_issues.py",
      "routes/github/connect.py",
      "routes/projects/github_repo.py",
      "routes/projects/core.py",
    ]
      .map((file) => readFileSync(join(root, file), "utf-8"))
      .join("\n");
    for (const sentence of GATEWAY_DETAILS) {
      expect(source, sentence).toContain(`"${sentence}"`);
    }
  });
});

describe("one repository row", () => {
  it("never picks a project for the member", () => {
    const view = repoRowView(row(), NAMES);
    expect(view.chosen).toBe("");
    expect(view.canToggle).toBe(false);
    expect(view.options).toEqual([
      { value: "p1", label: "Support" },
      { value: "p2", label: "Website" },
    ]);
  });

  it("starts with the linked project, as the server does", () => {
    const view = repoRowView(row({ linked: true, linked_project_id: "p1" }), NAMES);
    expect(view.chosen).toBe("p1");
    expect(view.canToggle).toBe(true);
    expect(view.linkLine).toBe("Linked to Support.");
  });

  it("starts with the stored intake, and takes the pick of the member", () => {
    const stored = row({ intake_project_id: "p2", linked: true, linked_project_id: "p1" });
    expect(repoRowView(stored, NAMES).chosen).toBe("p2");
    expect(repoRowView(stored, NAMES, "p1").chosen).toBe("p1");
  });

  it("names no project that the member cannot open", () => {
    const view = repoRowView(row({ linked: true, linked_project_id: null }), NAMES);
    expect(view.linkLine).toBe("Linked to a project that you cannot open.");
  });

  it("shows an on row whose intake is hidden, and lets it turn off", () => {
    const view = repoRowView(row({ issues_enabled: true }), NAMES);
    expect(view.chosen).toBe("");
    expect(view.canToggle).toBe(true);
    expect(view.intakeNote).toMatch(/cannot open/);
  });

  it("says why no project can take issues", () => {
    const view = repoRowView(row({ suggested_intake_project_ids: [] }), NAMES);
    expect(view.options).toEqual([]);
    expect(view.intakeNote).toMatch(/Ticket type/);
  });
});
