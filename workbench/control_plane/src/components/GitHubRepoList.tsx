"use client";

/**
 * The repositories of the GitHub App, below the GitHub card of Integrations
 * (WS-SF SF-7a, task 4380, `software_factory.md` §4.2 and §4.2.1).
 *
 * Each row turns the issues of one repository on or off, picks its intake
 * project and shows its project link. `src/lib/githubRepos.ts` holds each
 * decision and each word, and this file draws them. Fence:
 * `GitHubRepoList.test.tsx`.
 *
 * With the flag off, or for a member with no `integrations:manage`, the list
 * read answers 404 or 403, and this file draws nothing. It also draws nothing
 * while the first read runs, so a dark org never sees a line come and go.
 *
 * It sits beside `GitHubAccountBadge` and not inside `GitHubAppConnect`,
 * because the agent wizards mount that card too.
 */

import { useCallback, useEffect, useState } from "react";

import { projectsApi, projectsKey } from "@/app/projects/lib/api";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Select } from "@/components/ui/Input";
import { Switch } from "@/components/ui/Switch";
import {
  type GitHubRepoRow,
  INTAKE_PRIVACY,
  projectNames,
  readRepoList,
  type RepoListRead,
  repoRowView,
  saveRepoIssues,
} from "@/lib/githubRepos";
import { useCachedResource } from "@/lib/useCachedResource";

/** What a row holds beside the server's facts. */
export interface RepoRowState {
  /** The intake project that the member picked and has not saved. */
  draft?: string;
  busy?: boolean;
  saved?: boolean;
  error?: string;
}

export interface RepoSectionProps {
  /** Null while the first read runs. */
  read: RepoListRead | null;
  names: ReadonlyMap<string, string>;
  rows?: Readonly<Record<number, RepoRowState>>;
  onToggle: (repo: GitHubRepoRow, on: boolean, intake: string) => void;
  onIntake: (repo: GitHubRepoRow, intake: string) => void;
  onRetry: () => void;
}

function RepoRow({
  repo,
  names,
  state,
  onToggle,
  onIntake,
}: {
  repo: GitHubRepoRow;
  names: ReadonlyMap<string, string>;
  state: RepoRowState;
  onToggle: RepoSectionProps["onToggle"];
  onIntake: RepoSectionProps["onIntake"];
}) {
  const view = repoRowView(repo, names, state.draft ?? null);
  return (
    <li className="space-y-2 rounded-lg border border-border bg-secondary/50 px-3 py-2.5" data-repo-row={repo.repo_id}>
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <span className="min-w-0 break-all text-sm text-foreground">{repo.full_name}</span>
          {repo.private ? <Badge size="xs">Private</Badge> : null}
        </div>
        <label className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
          Issues
          <Switch
            checked={repo.issues_enabled}
            label={`Issues of ${repo.full_name}`}
            disabled={state.busy || !view.canToggle}
            title={view.canToggle ? undefined : "Pick an intake project first"}
            onChange={(next) => onToggle(repo, next, view.chosen)}
          />
        </label>
      </div>
      {view.options.length > 0 ? (
        <label className="block space-y-1 text-xs text-muted-foreground">
          <span>Intake project</span>
          <Select
            inputSize="sm"
            className="w-full"
            aria-label={`Intake project of ${repo.full_name}`}
            value={view.chosen}
            disabled={state.busy}
            onChange={(e) => onIntake(repo, e.target.value)}
          >
            <option value="" disabled>
              Pick a project
            </option>
            {view.options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </label>
      ) : null}
      {view.linkLine ? <p className="text-xs text-foreground">{view.linkLine}</p> : null}
      {view.intakeNote ? <p className="text-xs text-muted-foreground">{view.intakeNote}</p> : null}
      {state.error ? (
        <p role="alert" className="text-xs text-destructive">
          {state.error}
        </p>
      ) : state.busy ? (
        <p role="status" className="text-xs text-muted-foreground">
          Saving…
        </p>
      ) : state.saved ? (
        <p role="status" className="text-xs text-success">
          Saved.
        </p>
      ) : null}
    </li>
  );
}

/** The section, from the state it is given. Draws nothing for a dark org. */
export function RepoSection({ read, names, rows = {}, onToggle, onIntake, onRetry }: RepoSectionProps) {
  if (!read || read.state === "hidden") return null;
  // No installation: the GitHub card above offers Connect GitHub.
  if (read.state === "ready" && !read.data.connected) return null;
  return (
    <section className="space-y-2" aria-label="GitHub repositories" data-testid="github-repos">
      <h3 className="text-[10px] uppercase tracking-wider text-muted-foreground">Repositories</h3>
      {read.state === "error" ? (
        <div className="space-y-2">
          <p role="alert" className="text-xs text-destructive">
            {read.text}
          </p>
          <Button size="sm" variant="secondary" icon="RefreshCw" onClick={onRetry}>
            Try again
          </Button>
        </div>
      ) : read.data.repositories.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          The GitHub installation lists no repository. Add one with Change on GitHub.
        </p>
      ) : (
        <>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Turn the issues of a repository on to make a task for each one. {INTAKE_PRIVACY} To link a
            project to a repository, open the project and use its menu.
          </p>
          <ul className="space-y-2">
            {read.data.repositories.map((repo) => (
              <RepoRow
                key={repo.repo_id}
                repo={repo}
                names={names}
                state={rows[repo.repo_id] ?? {}}
                onToggle={onToggle}
                onIntake={onIntake}
              />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export default function GitHubRepoList() {
  const [read, setRead] = useState<RepoListRead | null>(null);
  const [rows, setRows] = useState<Record<number, RepoRowState>>({});
  const [attempt, setAttempt] = useState(0);
  const connected = read?.state === "ready" && read.data.connected;
  const tree = useCachedResource(connected ? projectsKey("tree") : null, () => projectsApi.tree());
  const names = projectNames(tree.data?.rows ?? []);

  useEffect(() => {
    let cancelled = false;
    void readRepoList().then((next) => {
      if (!cancelled) setRead(next);
    });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const save = useCallback(
    async (repo: GitHubRepoRow, setting: { issues_enabled: boolean; intake_project_id?: string }) => {
      const id = repo.repo_id;
      setRows((all) => ({ ...all, [id]: { ...all[id], busy: true, saved: false, error: undefined } }));
      const result = await saveRepoIssues(id, setting);
      if (!result.ok) {
        // A failed move of the intake shows the stored project again.
        setRows((all) => ({
          ...all,
          [id]: { draft: repo.issues_enabled ? undefined : all[id]?.draft, error: result.text },
        }));
        return;
      }
      setRead((current) =>
        current?.state === "ready"
          ? {
              state: "ready",
              data: {
                ...current.data,
                repositories: current.data.repositories.map((r) => (r.repo_id === id ? result.row : r)),
              },
            }
          : current,
      );
      setRows((all) => ({ ...all, [id]: { saved: true } }));
    },
    [],
  );

  return (
    <RepoSection
      read={read}
      names={names}
      rows={rows}
      onRetry={() => {
        setRead(null);
        setAttempt((n) => n + 1);
      }}
      onToggle={(repo, on, intake) =>
        void save(repo, on ? { issues_enabled: true, intake_project_id: intake } : { issues_enabled: false })
      }
      onIntake={(repo, intake) => {
        setRows((all) => ({
          ...all,
          [repo.repo_id]: { ...all[repo.repo_id], draft: intake, saved: false, error: undefined },
        }));
        // With the issues off, the pick waits for the switch. With them on, it
        // moves the intake at once.
        if (repo.issues_enabled) void save(repo, { issues_enabled: true, intake_project_id: intake });
      }}
    />
  );
}
