// The repository list of the connection page, drawn (SF-7a, task 4380). The
// runner has no DOM, so the section renders to a string. The reads and the
// writes are fenced in `lib/githubRepos.test.ts`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  type GitHubRepoRow,
  INTAKE_PRIVACY,
  projectNames,
  type RepoListRead,
  repoListReads,
} from "@/lib/githubRepos";
import { RepoSection, type RepoSectionProps } from "./GitHubRepoList";

const repo = (over: Partial<GitHubRepoRow> = {}): GitHubRepoRow => ({
  repo_id: 7,
  full_name: "acme/api",
  private: true,
  issues_enabled: false,
  enabled_at: null,
  enabled_by: null,
  intake_project_id: null,
  linked: false,
  linked_project_id: null,
  suggested_intake_project_ids: ["p1"],
  ...over,
});

const names = projectNames([{ id: "s", name: "Eng", children: [{ id: "p1", name: "Support" }] }]);

const draw = (read: RepoListRead | null, over: Partial<RepoSectionProps> = {}) =>
  renderToStaticMarkup(
    createElement(RepoSection, {
      read,
      names,
      onToggle: () => undefined,
      onIntake: () => undefined,
      onRetry: () => undefined,
      ...over,
    }),
  );

const ready = (rows: GitHubRepoRow[], connected = true): RepoListRead => ({
  state: "ready",
  data: { connected, repositories: rows },
});

describe("the repository section", () => {
  it("draws nothing while it reads, with the flag off, and with no installation", () => {
    expect(draw(null)).toBe("");
    expect(draw({ state: "hidden" })).toBe("");
    expect(draw(ready([], false))).toBe("");
  });

  it("says who can read the issue text", () => {
    expect(draw(ready([repo()]))).toContain(INTAKE_PRIVACY);
  });

  it("locks the switch until the member picks a project", () => {
    const html = draw(ready([repo()]));
    expect(html).toContain("Pick an intake project first");
    expect(html).toMatch(/role="switch"[^>]* disabled=""/);
    expect(html).toContain("Pick a project");
    expect(html).toContain(">Private<");
  });

  it("opens the switch for a picked project", () => {
    const html = draw(ready([repo()]), { rows: { 7: { draft: "p1" } } });
    expect(html).not.toContain("Pick an intake project first");
    expect(html).not.toMatch(/role="switch"[^>]* disabled=""/);
    expect(html).toContain("Eng / Support");
  });

  it("shows an on row and its link", () => {
    const html = draw(
      ready([repo({ issues_enabled: true, intake_project_id: "p1", linked: true, linked_project_id: "p1" })]),
    );
    expect(html).toContain('aria-checked="true"');
    expect(html).toContain("Linked to Eng / Support.");
  });

  it("names no project that the member cannot open", () => {
    const html = draw(ready([repo({ linked: true })]));
    expect(html).toContain("Linked to a project that you cannot open.");
  });

  it("shows the sentence of a failed save, and the saving and saved words", () => {
    expect(draw(ready([repo()]), { rows: { 7: { error: "Pick an intake project." } } })).toContain(
      'role="alert"',
    );
    expect(draw(ready([repo()]), { rows: { 7: { busy: true } } })).toContain("Saving…");
    expect(draw(ready([repo()]), { rows: { 7: { saved: true } } })).toContain("Saved.");
  });

  it("offers a retry on a failed read, and says what an empty list means", () => {
    expect(draw({ state: "error", text: "Could not read." })).toContain("Try again");
    expect(draw(ready([]))).toContain("lists no repository");
  });

  it("sits in the GitHub tile and not in the card that the wizards mount", () => {
    const src = (file: string) => readFileSync(join(__dirname, file), "utf-8");
    expect(src("../app/integrations/components/ApiKeysView.tsx")).toContain("<GitHubRepoList");
    expect(src("GitHubAppConnect.tsx")).not.toContain("GitHubRepoList");
  });

  // SF-7a repair 1 (F2). With the flag off, each open of the GitHub tile sent
  // a repo read that answered 404. The account read already says whether the
  // App is there, so the list reads only when it is.
  it("reads the repositories only when the account read says the App is there", () => {
    expect(repoListReads(null)).toBe(false);
    expect(repoListReads({ app_available: false })).toBe(false);
    expect(repoListReads({})).toBe(false);
    expect(repoListReads({ app_available: true })).toBe(true);
    const src = (file: string) => readFileSync(join(__dirname, file), "utf-8");
    expect(src("../app/integrations/components/ApiKeysView.tsx")).toContain(
      "{repoListReads(githubAccount) ? <GitHubRepoList key={repoRead} /> : null}",
    );
    expect(src("GitHubAccountBadge.tsx")).toContain("<GitHubAppConnect onChange={onRefresh} onAccount={onAccount} />");
    expect(src("GitHubAppConnect.tsx")).toMatch(/const next = await readAccount\(\);\s*setInfo\(next\);\s*onAccount\?\.\(next\);/);
  });
});
