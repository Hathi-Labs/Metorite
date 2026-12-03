// The repository of a project and the Issues filter (SF-7a, task 4380).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { exportTitle } from "@/components/ExportMenu";
import type { RepoListRead } from "@/lib/githubRepos";

import type { ProjectRow } from "./api";
import { type CommandContext, COMMANDS } from "./commands";
import { activeChips } from "./compactChrome";
import { exportPath } from "./export";
import {
  firstRepoNode,
  GITHUB_REPO_LABEL,
  hasRepoLink,
  exportNote,
  ISSUES_EXPORT_NOTE,
  ISSUES_FILTER_LABEL,
  type ProjectRepoRead,
  repoDialogView,
  takesIssuesFilter,
  takesRepo,
} from "./githubRepo";
import { linkRepo, readProjectRepo, unlinkRepo } from "./githubRepoCalls";
import { EMPTY_FILTERS } from "./grouping";
import { boardReadParams } from "./paging";
import { projectMenuItems } from "./projectMenu";
import { DEFAULT_SHOWN } from "./shownFields";

const LINK = { repo_id: 11, full_name: "acme/api", issues_enabled: false };
const ready = (repository: typeof LINK | null, connected = true): ProjectRepoRead => ({
  state: "ready",
  data: { project_id: "p1", connected, repository },
});
const list = (linked: boolean[]): RepoListRead => ({
  state: "ready",
  data: {
    connected: true,
    repositories: linked.map((on, i) => ({
      repo_id: i + 1,
      full_name: `acme/r${i + 1}`,
      private: false,
      issues_enabled: false,
      enabled_at: null,
      enabled_by: null,
      intake_project_id: null,
      linked: on,
      linked_project_id: null,
      suggested_intake_project_ids: [],
    })),
  },
});

function stub(body: unknown, status = 200) {
  const spy = vi.fn(async (_url: string, _init?: RequestInit) =>
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }),
  );
  vi.stubGlobal("fetch", spy);
  return spy;
}

beforeEach(() => vi.unstubAllGlobals());

describe("which node takes a repository", () => {
  it("takes a company project and a sub-project, and nothing else", () => {
    expect(takesRepo("project", {})).toBe(true);
    expect(takesRepo("subproject", { personal: false })).toBe(true);
    expect(takesRepo("space", {})).toBe(false);
    expect(takesRepo("folder", {})).toBe(false);
    expect(takesRepo("project", { personal: true })).toBe(false);
  });

  it("finds the first one, and skips an archived tree", () => {
    const tree = [
      {
        id: "s",
        children: [
          { id: "gone", archived_at: "2026-01-01", children: [] },
          { id: "p", children: [] },
        ],
      },
    ];
    expect(firstRepoNode(tree, (id) => (id === "s" ? "space" : "project"))).toBe("p");
    expect(firstRepoNode([{ id: "s" }], () => "space")).toBeNull();
  });
});

describe("the read of the link", () => {
  it("is dark with the flag off", async () => {
    stub({ detail: "Not Found" }, 404);
    expect(await readProjectRepo("p1")).toEqual({ state: "dark" });
  });

  it("is dark for an answer that is not this route", async () => {
    stub({ rows: [] });
    expect(await readProjectRepo("p1")).toEqual({ state: "dark" });
  });

  it("reads the link of the project", async () => {
    const spy = stub({ project_id: "p1", connected: true, repository: LINK });
    expect(await readProjectRepo("p1")).toEqual(ready(LINK));
    expect(spy.mock.calls[0][0]).toBe("/api/projects/nodes/p1/github-repo");
  });

  it("says a plain sentence on a failure", async () => {
    stub({ detail: "boom" }, 502);
    const read = await readProjectRepo("p1");
    expect(read.state).toBe("error");
    expect(JSON.stringify(read)).not.toMatch(/boom|sign[ -]?in/i);
  });
});

describe("the writes of the picker", () => {
  it("links with the repository id", async () => {
    const spy = stub({ project_id: "p1", connected: true, repository: LINK });
    expect((await linkRepo("p1", 11)).ok).toBe(true);
    const [url, init] = spy.mock.calls[0];
    expect(url).toBe("/api/projects/nodes/p1/github-repo");
    expect(init?.method).toBe("PUT");
    expect(JSON.parse(String(init?.body))).toEqual({ repo_id: 11 });
  });

  it("turns a 409 into the plain sentence", async () => {
    stub({ detail: "That repository or that project has a link already. Unlink it first." }, 409);
    expect(await linkRepo("p1", 11)).toEqual({
      ok: false,
      text: "That repository or that project has a link already. Unlink it first.",
    });
  });

  it("unlinks with DELETE", async () => {
    const spy = stub({ project_id: "p1", connected: true, repository: null });
    expect((await unlinkRepo("p1")).ok).toBe(true);
    expect(spy.mock.calls[0][1]?.method).toBe("DELETE");
  });
});

describe("what the dialog shows", () => {
  const view = (over: Partial<Parameters<typeof repoDialogView>[0]>) =>
    repoDialogView({
      read: ready(null),
      canManage: true,
      archived: false,
      list: list([false, true]),
      ...over,
    });

  it("offers Connect GitHub with no installation, to an admin only", () => {
    expect(view({ read: ready(null, false) })).toEqual({ kind: "connect" });
    const member = view({ read: ready(null, false), canManage: false });
    expect(member.kind).toBe("note");
    expect(JSON.stringify(member)).not.toMatch(/sign[ -]?in/i);
  });

  it("shows a member with no integrations:manage the link and no picker", () => {
    expect(view({ read: ready(LINK), canManage: false })).toEqual({
      kind: "linked",
      fullName: "acme/api",
      issuesOn: false,
      canUnlink: false,
    });
    expect(view({ canManage: false }).kind).toBe("note");
  });

  it("gives an admin the picker, with a linked repository locked", () => {
    expect(view({})).toEqual({
      kind: "picker",
      choices: [
        { value: "1", label: "acme/r1", disabled: false },
        { value: "2", label: "acme/r2", hint: "Linked to a project", disabled: true },
      ],
    });
  });

  it("lets an admin unlink an archived project, and link it never", () => {
    expect(view({ read: ready(LINK), archived: true })).toMatchObject({ canUnlink: true });
    expect(view({ archived: true }).kind).toBe("note");
  });

  it("says why no picker can help", () => {
    expect(view({ list: list([true]) })).toMatchObject({ kind: "note" });
    expect(view({ list: list([]) })).toMatchObject({ kind: "note" });
    expect(view({ list: null })).toEqual({ kind: "loading" });
    expect(view({ list: { state: "error", text: "x" } })).toEqual({ kind: "error", text: "x" });
  });
});

describe("the Issues filter", () => {
  it("shows only for a project with a link, on the list and the board", () => {
    expect(hasRepoLink(ready(LINK), "p1")).toBe(true);
    expect(hasRepoLink(ready(LINK), "p2")).toBe(false);
    expect(hasRepoLink(ready(null), "p1")).toBe(false);
    expect(hasRepoLink({ state: "dark" }, "p1")).toBe(false);
    expect(["board", "list", "table", "calendar", "timeline", "overview"].filter(takesIssuesFilter))
      .toEqual(["board", "list"]);
  });

  const input = {
    projectId: "p1",
    filters: EMPTY_FILTERS,
    sort: null,
    viewId: null,
    subtasks: null,
    waitingOnMe: false,
    agentFocus: null,
    agentWork: false,
  };

  it("sends from_issues when on, and leaves the key out when off", () => {
    expect(boardReadParams({ ...input, fromIssues: true }).from_issues).toBe(true);
    expect("from_issues" in boardReadParams(input)).toBe(false);
    expect("from_issues" in boardReadParams({ ...input, fromIssues: false })).toBe(false);
  });

  it("never reaches the export", () => {
    const path = exportPath({
      projectId: "p1",
      filters: EMPTY_FILTERS,
      shownFields: DEFAULT_SHOWN,
      sort: null,
      subtasks: null,
      ...({ fromIssues: true } as object),
    } as Parameters<typeof exportPath>[0]);
    expect(path).not.toContain("from_issues");
  });

  // SF-7a repair 1 (F3). The export does not take the filter (§4.2.1), so
  // the Export menu says so while the filter is on.
  it("the export says that it does not apply the filter, while the filter is on", () => {
    expect(ISSUES_EXPORT_NOTE).toBe("The file does not apply the Issues filter.");
    expect(exportNote(true)).toBe(ISSUES_EXPORT_NOTE);
    expect(exportNote(false)).toBeUndefined();
    expect(exportTitle("these filters and columns", exportNote(true))).toBe(
      "Export these filters and columns as Excel or CSV. The file does not apply the Issues filter.",
    );
    // With the filter off, the words stay as they were.
    expect(exportTitle("these filters and columns", exportNote(false))).toBe(
      "Export these filters and columns as Excel or CSV",
    );
  });

  it("both export doors of the page pass the note", () => {
    const read = (file: string) => readFileSync(join(__dirname, file), "utf-8");
    expect(read("../components/FilterBar.tsx")).toContain("note={exportNote(Boolean(onFromIssues) && fromIssues)}");
    expect(read("../components/ViewSheet.tsx")).toContain("note={exportNote(fromIssues)}");
    expect(read("../components/CompactFilterBar.tsx")).toContain("fromIssues={Boolean(onFromIssues) && fromIssues}");
    const menu = readFileSync(join(__dirname, "../../../components/ExportMenu.tsx"), "utf-8");
    expect(menu).toContain('"aria-describedby": note ? noteId : undefined');
  });

  it("draws one chip that clears itself", () => {
    const chips = activeChips({
      filters: EMPTY_FILTERS,
      waitingOnMe: false,
      agentWork: false,
      me: "a@x.test",
      fromIssues: true,
    });
    expect(chips).toEqual([{ key: "issues", label: ISSUES_FILTER_LABEL, clear: { kind: "fromIssues" } }]);
  });

  it("keeps the module of the menu and the chips free of the API client", () => {
    const pure = readFileSync(join(__dirname, "githubRepo.ts"), "utf-8");
    expect(pure).not.toMatch(/^import \{[^}]*\} from "\.\/api"/m);
    expect(pure).not.toContain("projectsApi");
  });

  it("is the list read of the page, and never a saved-view key", () => {
    const read = (file: string) => readFileSync(join(__dirname, file), "utf-8");
    expect(read("../page.tsx")).toContain("fromIssues: fromIssues && project.id === selected?.id");
    expect(read("grouping.ts")).not.toContain("from_issues");
    expect(read("export.ts")).not.toContain("from_issues");
  });
});

describe("the menu entries", () => {
  const project = (over: Partial<ProjectRow> = {}) =>
    ({ id: "p1", name: "API", parent_project_id: "s", ...over }) as ProjectRow;
  const handlers = {
    onSetState: () => undefined,
    onArchive: () => undefined,
    onUnarchive: () => undefined,
    onRename: () => undefined,
  };
  const ui = { onBeginRename: () => undefined };
  const labels = (...args: Parameters<typeof projectMenuItems>) =>
    projectMenuItems(...args).map((item) => (item.kind === "item" ? item.label : ""));

  it("has the row entry only while the page passes the handler", () => {
    expect(labels(project(), handlers, ui, "project")).not.toContain(GITHUB_REPO_LABEL);
    const on = { ...handlers, onGitHubRepo: () => undefined };
    expect(labels(project(), on, ui, "project")).toContain(GITHUB_REPO_LABEL);
    expect(labels(project(), on, ui, "subproject")).toContain(GITHUB_REPO_LABEL);
    expect(labels(project(), on, ui, "space")).not.toContain(GITHUB_REPO_LABEL);
    expect(labels(project(), on, ui, "folder")).not.toContain(GITHUB_REPO_LABEL);
    expect(labels(project({ personal: true }), on, ui, "project")).not.toContain(GITHUB_REPO_LABEL);
  });

  it("offers the command only with the feature on", () => {
    const command = COMMANDS.find((c) => c.id === "project.github")!;
    const ctx = { hasProject: true } as CommandContext;
    expect(command.when!(ctx)).toBe(false);
    expect(command.when!({ ...ctx, githubRepo: true })).toBe(true);
    const manage = vi.fn();
    command.run({ manage } as never, ctx);
    expect(manage).toHaveBeenCalledWith("github");
  });
});
