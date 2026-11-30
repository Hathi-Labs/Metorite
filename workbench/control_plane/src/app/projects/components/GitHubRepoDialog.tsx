"use client";

/**
 * Projects · "GitHub repository", the dialog of the Manage menu (WS-SF SF-7a,
 * task 4380, `software_factory.md` §4.2.1).
 *
 * An admin with `integrations:manage` links the project to one repository of
 * the installation, or unlinks it. With no installation the dialog draws the
 * Connect GitHub button of Integrations. Any other member sees the linked
 * repository and no picker. `lib/githubRepo.ts` decides what shows. Fence:
 * `GitHubRepoDialog.test.tsx`.
 */

import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import GitHubAppConnect from "@/components/GitHubAppConnect";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Select } from "@/components/ui/Input";
import { hasCapability } from "@/lib/access";
import { readRepoList, type RepoListRead } from "@/lib/githubRepos";

import type { ProjectRow } from "../lib/api";
import {
  GITHUB_REPO_LABEL,
  linkRepo,
  type ProjectRepoRead,
  readProjectRepo,
  type RepoDialogView,
  repoDialogView,
  unlinkRepo,
} from "../lib/githubRepo";
import { displayNodeName } from "../lib/tree";
import ManagerFrame from "./ManagerFrame";

export interface RepoDialogBodyProps {
  view: RepoDialogView;
  /** The repository id that the picker holds, or "". */
  picked: string;
  busy: boolean;
  /** The sentence of a refused write. */
  error: string | null;
  onPick: (value: string) => void;
  onLink: () => void;
  onUnlink: () => void;
  onRetry: () => void;
  onClose: () => void;
  /** The Connect GitHub card, for the view with no installation. */
  connect: ReactNode;
}

export function RepoDialogBody({
  view,
  picked,
  busy,
  error,
  onPick,
  onLink,
  onUnlink,
  onRetry,
  onClose,
  connect,
}: RepoDialogBodyProps) {
  return (
    <>
      <div className="min-h-0 space-y-3 overflow-y-auto p-3" data-repo-dialog={view.kind}>
        {error ? (
          <p role="alert" className="text-xs text-destructive">
            {error}
          </p>
        ) : null}
        {view.kind === "loading" ? (
          <p role="status" className="text-xs text-muted-foreground">
            Reading the repository…
          </p>
        ) : view.kind === "error" ? (
          <div className="space-y-2">
            <p role="alert" className="text-xs text-destructive">
              {view.text}
            </p>
            <Button size="sm" variant="secondary" icon="RefreshCw" onClick={onRetry}>
              Try again
            </Button>
          </div>
        ) : view.kind === "connect" ? (
          connect
        ) : view.kind === "note" ? (
          <p className="text-xs leading-relaxed text-muted-foreground">{view.text}</p>
        ) : view.kind === "linked" ? (
          <>
            <div className="flex items-start gap-2 rounded-lg border border-border bg-secondary/50 px-3 py-2.5">
              <Icon name="GitBranch" className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
              <div className="min-w-0">
                <p className="break-all text-sm text-foreground">{view.fullName}</p>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {view.issuesOn
                    ? "Its issues make tasks."
                    : "Its issues are off, so they make no tasks yet."}
                </p>
              </div>
            </div>
            {view.canUnlink ? (
              <p className="text-xs leading-relaxed text-muted-foreground">
                An unlink keeps each task. Turn the issues on or off in{" "}
                <Link href="/integrations?view=keys" className="text-primary underline">
                  Integrations
                </Link>
                .
              </p>
            ) : null}
          </>
        ) : (
          <>
            <label className="block space-y-1 text-xs text-muted-foreground">
              <span>Repository</span>
              <Select
                inputSize="sm"
                className="w-full"
                aria-label="Repository"
                value={picked}
                disabled={busy}
                onChange={(e) => onPick(e.target.value)}
              >
                <option value="" disabled>
                  Pick a repository
                </option>
                {view.choices.map((choice) => (
                  <option key={choice.value} value={String(choice.value)} disabled={choice.disabled}>
                    {choice.label}
                  </option>
                ))}
              </Select>
            </label>
            <p className="text-xs leading-relaxed text-muted-foreground">
              A link turns no issues on. While the issues are off, a repository with no intake project
              takes this one. Each person who can open the intake project can read the issue text.
            </p>
          </>
        )}
      </div>
      <footer className="flex justify-end gap-2 border-t border-border px-3 py-2">
        <Button variant="ghost" size="sm" onClick={onClose} disabled={busy}>
          Close
        </Button>
        {view.kind === "picker" ? (
          <Button size="sm" icon="Link" onClick={onLink} loading={busy} disabled={busy || !picked}>
            Link repository
          </Button>
        ) : null}
        {view.kind === "linked" && view.canUnlink ? (
          <Button variant="secondary" size="sm" icon="Unlink" onClick={onUnlink} loading={busy} disabled={busy}>
            Unlink repository
          </Button>
        ) : null}
      </footer>
    </>
  );
}

interface Props {
  project: ProjectRow;
  onClose: () => void;
  /** A write landed, so the menu and the Issues filter read again. */
  onChanged: () => void;
}

export function GitHubRepoDialog({ project, onClose, onChanged }: Props) {
  const { access } = useAccess();
  const canManage = hasCapability(access, "integrations:manage");
  const archived = Boolean(project.archived_at);
  const [read, setRead] = useState<ProjectRepoRead>({ state: "loading" });
  const [list, setList] = useState<RepoListRead | null>(null);
  const [picked, setPicked] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    void readProjectRepo(project.id).then((next) => {
      if (!cancelled) setRead(next);
    });
    return () => {
      cancelled = true;
    };
  }, [project.id, attempt]);

  // The list needs `integrations:manage`, so only the picker asks for it.
  const wantsList =
    canManage && !archived && read.state === "ready" && read.data.connected && !read.data.repository;
  useEffect(() => {
    if (!wantsList) return;
    let cancelled = false;
    void readRepoList().then((next) => {
      if (!cancelled) setList(next);
    });
    return () => {
      cancelled = true;
    };
  }, [wantsList, attempt]);

  const readAgain = () => {
    setList(null);
    setPicked("");
    setAttempt((n) => n + 1);
  };

  async function write(act: () => ReturnType<typeof linkRepo>) {
    setBusy(true);
    setError(null);
    const result = await act();
    setBusy(false);
    if (result.ok) {
      setRead({ state: "ready", data: result.data });
      setList(null);
      setPicked("");
      onChanged();
      return;
    }
    // Somebody else may have changed the link, so read the facts again.
    setError(result.text);
    readAgain();
  }

  return (
    <ManagerFrame
      onClose={onClose}
      title={GITHUB_REPO_LABEL}
      description={displayNodeName(project)}
      icon="GitBranch"
      size="md"
    >
      <RepoDialogBody
        view={repoDialogView({ read, canManage, archived, list })}
        picked={picked}
        busy={busy}
        error={error}
        onPick={setPicked}
        onLink={() => void write(() => linkRepo(project.id, Number(picked)))}
        onUnlink={() => void write(() => unlinkRepo(project.id))}
        onRetry={() => {
          setError(null);
          setRead({ state: "loading" });
          readAgain();
        }}
        onClose={onClose}
        connect={<GitHubAppConnect tokenFold={false} onChange={readAgain} />}
      />
    </ManagerFrame>
  );
}

export default GitHubRepoDialog;
