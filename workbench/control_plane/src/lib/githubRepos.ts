/**
 * The repositories of the GitHub App, for the connection page and the project
 * dialog (WS-SF SF-7a, task 4380, `project-docs/specs/software_factory.md`
 * §4.2 and §4.2.1).
 *
 * The decisions and the words live here, so the vitest runner (no DOM) can
 * hold them. `components/GitHubRepoList.tsx` draws the connection page, and
 * `app/projects/components/GitHubRepoDialog.tsx` draws the project dialog.
 * Fence: `githubRepos.test.ts`.
 *
 * ⚠️ A dark route answers 404. Both screens then draw nothing new. No word
 * here ever says that a sign-in is needed.
 */

/**
 * Does the connection page read the repositories? Only when the account read
 * says that the App is there (SF-7a repair 1). `app_available` is false while
 * `GITHUB_APP_ENABLED` or `GITHUB_APP_ORGS` is off, and the list route then
 * answers 404. So a dark org sends no list read when it opens the tile.
 */
export function repoListReads(account: { app_available?: boolean } | null): boolean {
  return account?.app_available === true;
}

/** One repository of the installation (`RepoOut`, `routes/github/connect.py`). */
export interface GitHubRepoRow {
  repo_id: number;
  full_name: string;
  private: boolean;
  issues_enabled: boolean;
  enabled_at: string | null;
  enabled_by: string | null;
  /** Null when no intake is set, or when the member cannot open it. */
  intake_project_id: string | null;
  linked: boolean;
  /** Null when the member cannot open the linked project. Never name it. */
  linked_project_id: string | null;
  suggested_intake_project_ids: string[];
}

export interface GitHubRepoList {
  connected: boolean;
  repositories: GitHubRepoRow[];
}

/** The gateway sentences that say what happened. The BFF passes these on, and
 *  `githubRepos.test.ts` reads the Python source for each of them. */
export const GATEWAY_DETAILS: readonly string[] = [
  "Repository not found",
  "Project not found",
  "Pick an intake project.",
  "A personal project cannot take GitHub issues.",
  "That project is archived. Pick an active project.",
  "That project is sealed. Pick another project.",
  "That node holds no tasks. Pick a project inside it.",
  "That repository or that project has a link already. Unlink it first.",
  "GitHub did not answer.",
];

/** One plain sentence for a refused or failed call. */
export function repoFailureText(status: number, detail: unknown): string {
  const text = typeof detail === "string" ? detail : "";
  if (text === "Repository not found") {
    return "GitHub no longer lists that repository. Reload the page.";
  }
  if (text === "Project not found") return "You cannot open that project. Pick another project.";
  if (text === "GitHub did not answer.") return "GitHub did not answer. Try again.";
  if (text === "rate_limited") return "GitHub is busy. Wait a minute and try again.";
  if (text === "not_configured") return "The GitHub App is not set up on this server yet.";
  if (GATEWAY_DETAILS.includes(text)) return text;
  if (status === 409) return "That repository or that project has a link already. Unlink it first.";
  if (status === 403) return "Only an admin of Integrations can change this.";
  if (status === 404) return "That is not available any more. Reload the page.";
  if (status === 503) return "GitHub did not answer. Try again.";
  return "The change did not save. Try again.";
}

/** The answer of the list read, or null when the body is not one. */
export function asRepoList(body: unknown): GitHubRepoList | null {
  const value = body as Partial<GitHubRepoList> | null;
  if (!value || typeof value.connected !== "boolean" || !Array.isArray(value.repositories)) return null;
  return value as GitHubRepoList;
}

export type RepoListRead =
  /** Dark, or not for this member: draw nothing. */
  | { state: "hidden" }
  | { state: "error"; text: string }
  | { state: "ready"; data: GitHubRepoList };

const READ_FAILED = "Could not read the repositories from GitHub. Try again.";

let reading: Promise<RepoListRead> | null = null;

/**
 * Read the list. Two callers at one time share one read, because the API keys
 * view draws its side panel twice (phone and desktop) and each read asks
 * GitHub.
 */
export function readRepoList(): Promise<RepoListRead> {
  reading ??= fetchRepoList().finally(() => {
    reading = null;
  });
  return reading;
}

async function fetchRepoList(): Promise<RepoListRead> {
  let res: Response;
  try {
    res = await fetch("/api/integrations/github/app/repos", { cache: "no-store" });
  } catch {
    return { state: "error", text: READ_FAILED };
  }
  if (res.status === 404 || res.status === 403 || res.status === 401) return { state: "hidden" };
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    if (detail === "rate_limited" || detail === "not_configured") {
      return { state: "error", text: repoFailureText(res.status, detail) };
    }
    return { state: "error", text: READ_FAILED };
  }
  const data = asRepoList(body);
  return data ? { state: "ready", data } : { state: "error", text: READ_FAILED };
}

export type RepoSave = { ok: true; row: GitHubRepoRow } | { ok: false; text: string };

/** Turn the issues of one repository on or off, or move its intake project. */
export async function saveRepoIssues(
  repoId: number,
  setting: { issues_enabled: boolean; intake_project_id?: string },
): Promise<RepoSave> {
  try {
    const res = await fetch(`/api/integrations/github/app/repos/${repoId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(setting),
    });
    const body = (await res.json().catch(() => null)) as (GitHubRepoRow & { detail?: unknown }) | null;
    if (!res.ok || !body || body.repo_id !== repoId) {
      return { ok: false, text: repoFailureText(res.status, body?.detail) };
    }
    return { ok: true, row: body };
  } catch {
    return { ok: false, text: "The change did not save. Try again." };
  }
}

/** A node of the project tree: the fields that a name needs. */
export interface NamedNode {
  id: string;
  name: string;
  children?: readonly NamedNode[];
}

/** Each project id of the tree, with the words a member reads: "Space / Project". */
export function projectNames(
  roots: readonly NamedNode[],
  above = "",
  out: Map<string, string> = new Map(),
): Map<string, string> {
  for (const node of roots) {
    const path = above ? `${above} / ${node.name}` : node.name;
    out.set(node.id, path);
    projectNames(node.children ?? [], path, out);
  }
  return out;
}

// ── What one row of the connection page shows ──────────────────────────────

export interface IntakeOption {
  value: string;
  label: string;
}

export interface RepoRowView {
  /** The intake projects that the member can pick: the stored one, then the
   *  suggested ones. */
  options: IntakeOption[];
  /** The project that the picker shows, or "" for none. */
  chosen: string;
  /** The switch can move. A turn-on needs a project. */
  canToggle: boolean;
  /** The project link of the repository, or null for none. */
  linkLine: string | null;
  /** What the member must know about the intake, or null. */
  intakeNote: string | null;
}

/** Said in the card: who reads the issue text. */
export const INTAKE_PRIVACY =
  "Each person who can open the intake project can read the issue text.";

const UNNAMED = "A project";

/**
 * The view of one row. `names` maps a project id to the words a member reads.
 * `draft` is what the member picked and has not saved.
 *
 * ⚠️ The picker never chooses a project for the member. It starts with the
 * stored intake project, or the linked one, because the server takes that one
 * too. It never starts with the first suggestion, because the pick says who
 * reads the issue text.
 */
export function repoRowView(
  row: GitHubRepoRow,
  names: ReadonlyMap<string, string>,
  draft: string | null = null,
): RepoRowView {
  const ids = [row.intake_project_id, ...row.suggested_intake_project_ids].filter(
    (id, i, all): id is string => Boolean(id) && all.indexOf(id) === i,
  );
  const options = ids.map((value) => ({ value, label: names.get(value) ?? UNNAMED }));
  const linkedChoice =
    row.linked_project_id && row.suggested_intake_project_ids.includes(row.linked_project_id)
      ? row.linked_project_id
      : null;
  const chosen =
    draft !== null && ids.includes(draft)
      ? draft
      : (row.intake_project_id ?? (row.issues_enabled ? null : linkedChoice) ?? "");
  const linkLine = !row.linked
    ? null
    : row.linked_project_id
      ? `Linked to ${names.get(row.linked_project_id) ?? "a project"}.`
      : "Linked to a project that you cannot open.";
  let intakeNote: string | null = null;
  if (row.issues_enabled && !row.intake_project_id) {
    intakeNote = "The intake project is one that you cannot open, or it is gone.";
  } else if (options.length === 0) {
    intakeNote = "No project can take issues yet. Add a Ticket type to a project, or link one.";
  }
  return {
    options,
    chosen,
    canToggle: row.issues_enabled || chosen !== "",
    linkLine,
    intakeNote,
  };
}
