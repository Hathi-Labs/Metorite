/**
 * Projects · the GitHub repository of a project (WS-SF SF-7a, task 4380,
 * `project-docs/specs/software_factory.md` §4.2.1).
 *
 * One read per project drives three things: the menu item "GitHub
 * repository", its dialog and the Issues filter. Each rule is here, so the
 * vitest runner (no DOM) can hold it. Fence: `githubRepo.test.ts`.
 *
 * ⚠️ **Dark means absent.** With the flag off the read answers 404. Then the
 * page draws no menu item and no filter.
 */

import { type GitHubRepoList, repoFailureText, type RepoListRead } from "@/lib/githubRepos";

import { type ProjectGitHubRepo, ProjectsApiError, projectsApi } from "./api";
import type { NodeLevel } from "./tree";

/** The one label of the menu item, the command and the dialog. */
export const GITHUB_REPO_LABEL = "GitHub repository";

/** The one label of the filter, and its tip. */
export const ISSUES_FILTER_LABEL = "Issues";
export const ISSUES_FILTER_TITLE = "Tasks that came from the linked GitHub repository";
/** The empty list under the filter. */
export const ISSUES_EMPTY = "No tasks from the linked repository.";
export const ISSUES_EMPTY_HINT = "Turn off Issues to see each task here again.";

/** A project or a sub-project of the company tree. A space, a folder and a
 *  personal project take no repository. */
export function takesRepo(level: NodeLevel, node: { personal?: boolean | null }): boolean {
  return (level === "project" || level === "subproject") && node.personal !== true;
}

/** The first node of the tree that takes a repository, or null. The page reads
 *  it once, so the row menu knows that the feature is on before a member
 *  selects a project. */
export function firstRepoNode<T extends { id: string; archived_at?: string | null; children?: T[] }>(
  roots: readonly T[],
  levelFor: (id: string) => NodeLevel,
): string | null {
  for (const node of roots) {
    if (node.archived_at) continue;
    if (takesRepo(levelFor(node.id), node as { personal?: boolean })) return node.id;
    const below = firstRepoNode(node.children ?? [], levelFor);
    if (below) return below;
  }
  return null;
}

export type ProjectRepoRead =
  | { state: "loading" }
  /** The flag is off, or the read gave no answer: draw nothing new. */
  | { state: "dark" }
  | { state: "error"; text: string }
  | { state: "ready"; data: ProjectGitHubRepo };

/** The words of a refused call, from the status and the gateway's sentence. */
export function projectRepoFailure(err: unknown): string {
  if (err instanceof ProjectsApiError) return repoFailureText(err.status, err.message);
  return "The change did not save. Try again.";
}

export async function readProjectRepo(projectId: string): Promise<ProjectRepoRead> {
  try {
    const data = await projectsApi.githubRepo(projectId);
    // An answer with no `connected` is not this route: draw nothing.
    return typeof data?.connected === "boolean" ? { state: "ready", data } : { state: "dark" };
  } catch (err) {
    if (err instanceof ProjectsApiError && err.status === 404) return { state: "dark" };
    return { state: "error", text: "Could not read the repository of this project. Try again." };
  }
}

export type RepoWrite = { ok: true; data: ProjectGitHubRepo } | { ok: false; text: string };

export async function linkRepo(projectId: string, repoId: number): Promise<RepoWrite> {
  try {
    return { ok: true, data: await projectsApi.linkGithubRepo(projectId, repoId) };
  } catch (err) {
    return { ok: false, text: projectRepoFailure(err) };
  }
}

export async function unlinkRepo(projectId: string): Promise<RepoWrite> {
  try {
    return { ok: true, data: await projectsApi.unlinkGithubRepo(projectId) };
  } catch (err) {
    return { ok: false, text: projectRepoFailure(err) };
  }
}

/** The Issues filter shows only for a project with a link. */
export function hasRepoLink(read: ProjectRepoRead, projectId: string | null | undefined): boolean {
  return (
    read.state === "ready" && read.data.project_id === projectId && read.data.repository !== null
  );
}

/** The canvases that take the filter: the list and the board (§4.2.1). */
export function takesIssuesFilter(mode: string): boolean {
  return mode === "board" || mode === "list";
}

/** One option of the picker (`SelectButton`). */
export interface RepoChoice {
  /** The repository id, as the control holds it. */
  value: string;
  label: string;
  /** Why a repository cannot be picked. */
  hint?: string;
  /** A repository links to one project at most. */
  disabled: boolean;
}

export function repoChoices(list: GitHubRepoList): RepoChoice[] {
  return list.repositories.map((repo) => ({
    value: String(repo.repo_id),
    label: repo.full_name,
    ...(repo.linked ? { hint: "Linked to a project" } : {}),
    disabled: repo.linked,
  }));
}

export type RepoDialogView =
  | { kind: "loading" }
  | { kind: "error"; text: string }
  /** No installation: draw the Connect GitHub button of Integrations. */
  | { kind: "connect" }
  | { kind: "linked"; fullName: string; issuesOn: boolean; canUnlink: boolean }
  | { kind: "picker"; choices: RepoChoice[] }
  | { kind: "note"; text: string };

const NO_LINK = "No repository is linked to this project.";

/**
 * What the dialog shows. A member with no `integrations:manage` sees the
 * linked repository and no picker, so `list` matters only to an admin.
 */
export function repoDialogView(input: {
  read: ProjectRepoRead;
  canManage: boolean;
  archived: boolean;
  /** Null while the list loads. */
  list: RepoListRead | null;
}): RepoDialogView {
  const { read, canManage, archived, list } = input;
  if (read.state === "loading") return { kind: "loading" };
  if (read.state === "error") return { kind: "error", text: read.text };
  if (read.state === "dark") return { kind: "note", text: "This is not available here." };
  const { connected, repository } = read.data;
  if (repository) {
    return {
      kind: "linked",
      fullName: repository.full_name,
      issuesOn: repository.issues_enabled,
      canUnlink: canManage,
    };
  }
  if (!canManage) {
    return { kind: "note", text: `${NO_LINK} An admin of Integrations can link one.` };
  }
  if (!connected) return { kind: "connect" };
  if (archived) return { kind: "note", text: `${NO_LINK} An archived project cannot take a new link.` };
  if (list === null) return { kind: "loading" };
  if (list.state === "error") return { kind: "error", text: list.text };
  if (list.state === "hidden") return { kind: "note", text: NO_LINK };
  const choices = repoChoices(list.data);
  if (choices.every((choice) => choice.disabled)) {
    return {
      kind: "note",
      text:
        choices.length === 0
          ? `${NO_LINK} The GitHub installation lists no repository.`
          : `${NO_LINK} Each repository has a link already. Unlink one first.`,
    };
  }
  return { kind: "picker", choices };
}
