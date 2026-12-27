"use client";

/**
 * Projects · Browse projects: the open projects that I am not in, each with
 * Join (WS-64 PJM-3, D-OP-18).
 *
 * Spec: `project-docs/specs/one_projects_app.md` §9g.3 rule 9. Join is my own
 * grant through the one grant route, and the server decides
 * (`authority.assert_may_add_grant`). A refusal shows in the words of the
 * server. A press on the name opens the project without a join, because the
 * reader can see it already.
 *
 * `BrowseView` draws one state from props and calls nothing, so a test draws
 * each state. Drawn from the house primitives (`DESIGN_SYSTEM.md`).
 */

import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { accentForSlot } from "@/lib/categorical";

import type { ProjectRow } from "../lib/api";
import {
  BROWSE_LABEL,
  type JoinableProject,
  NOTHING_TO_JOIN,
  joinHint,
  matching,
} from "../lib/myProjects";
import { isTrueRoot, nodeKind, spaceMarker } from "../lib/tree";

/** The icon that the sidebar draws for this row, so a space looks the same. */
function RowGlyph({ node }: { node: ProjectRow }) {
  if (isTrueRoot(node)) {
    const marker = spaceMarker(node);
    return (
      <Icon name={marker.icon} className={`h-4 w-4 shrink-0 ${accentForSlot(marker.slot).text}`} />
    );
  }
  return (
    <Icon
      name={nodeKind(node) === "folder" ? "Folder" : "FolderKanban"}
      className="h-4 w-4 shrink-0 text-muted-foreground"
    />
  );
}

export function BrowseView({
  rows,
  joiningId,
  error,
  onOpen,
  onJoin,
}: {
  rows: readonly JoinableProject[];
  joiningId: string | null;
  error: string | null;
  onOpen: (node: ProjectRow) => void;
  onJoin: (node: ProjectRow) => void;
}) {
  const [query, setQuery] = useState("");
  const shown = matching(rows, query);
  return (
    <div className="space-y-3 p-3">
      <p className="text-xs text-muted-foreground">
        These projects are open to everyone. Join one to keep it in your sidebar.
      </p>
      {rows.length > 0 ? (
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Find a project"
          aria-label="Find a project"
        />
      ) : null}
      {error ? (
        <p
          role="alert"
          className="rounded border border-destructive/40 bg-destructive/10 p-2 text-xs text-destructive"
        >
          {error}
        </p>
      ) : null}
      {shown.length === 0 ? (
        <p className="py-2 text-sm text-muted-foreground">
          {rows.length === 0 ? NOTHING_TO_JOIN : "No open project has that name."}
        </p>
      ) : (
        <ul className="max-h-[50vh] overflow-y-auto">
          {shown.map((row) => (
            <li key={row.node.id} className="flex min-h-11 items-center gap-2.5 py-1">
              <RowGlyph node={row.node} />
              <button
                type="button"
                onClick={() => onOpen(row.node)}
                className="min-w-0 flex-1 rounded text-left tech-transition hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="block truncate text-sm">{row.node.name}</span>
                <span className="block truncate text-xs text-muted-foreground">
                  {joinHint(row)}
                </span>
              </button>
              <Button
                size="sm"
                variant="secondary"
                aria-label={`Join ${row.node.name}`}
                disabled={joiningId !== null}
                onClick={() => onJoin(row.node)}
              >
                {joiningId === row.node.id ? "Joining…" : "Join"}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function BrowseProjects({
  rows,
  onJoin,
  onOpen,
  onClose,
}: {
  rows: readonly JoinableProject[];
  /** Writes the member's own grant, then asks for a new tree. */
  onJoin: (node: ProjectRow) => Promise<void>;
  onOpen: (node: ProjectRow) => void;
  onClose: () => void;
}) {
  const [joiningId, setJoiningId] = useState<string | null>(null);
  // The new tree comes after the join. Until then the row must not offer a
  // second Join, so a joined row goes at once.
  const [joined, setJoined] = useState<ReadonlySet<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal open onClose={onClose} title={BROWSE_LABEL} icon="Compass" size="md">
      <BrowseView
        rows={rows.filter((row) => !joined.has(row.node.id))}
        joiningId={joiningId}
        error={error}
        onOpen={onOpen}
        onJoin={(node) => {
          setJoiningId(node.id);
          setError(null);
          onJoin(node)
            .then(() => setJoined((ids) => new Set(ids).add(node.id)))
            .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
            .finally(() => setJoiningId(null));
        }}
      />
    </Modal>
  );
}
