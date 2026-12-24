/**
 * Projects · the calls of the repository link (WS-SF SF-7a, task 4380). The
 * rules and the words are in `githubRepo.ts`, which stays pure. Fence:
 * `githubRepo.test.ts`.
 */

import { repoFailureText } from "@/lib/githubRepos";

import { type ProjectGitHubRepo, ProjectsApiError, projectsApi } from "./api";
import type { ProjectRepoRead } from "./githubRepo";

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
