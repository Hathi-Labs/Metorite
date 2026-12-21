"use client";

/**
 * On-prem: the office computers of the org, and Connect for each system that
 * runs on one (CONN-10c, task 6331, `integrations_console.md` §3.8.17).
 *
 * The page shows this view only while the guide entries show: `LINK_CONNECTOR_ORGS`
 * and `CONNECT_GUIDE_ORGS` hold the org, and the member has `integrations:manage`.
 * It draws no new list. The rows are the `link` rows of the one connections read,
 * drawn by `ConnectionList`. Connect opens the one guide dialog (`ConnectGuideModal`),
 * and the app bar holds the one Download button, so this view does not draw a second
 * one. The page owns both dialogs.
 */

import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";

import type { GuideEntry, GuideKind } from "../lib/connectGuide";
import { isLinkRow } from "../lib/connectorLink";
import { programName } from "../lib/connectorPairing";
import { mcpName, type Connection } from "../lib/connections";
import ConnectionList from "./ConnectionList";

/** The words of the view. `onPrem.test.tsx` holds them. */
export const ON_PREM_INTRO = (program: string) =>
  `${/^[aeiou]/i.test(program) ? "An" : "A"} ${program} on an office computer connects Tally or Business Central. Install it on that computer, then type the code that it shows.`;
export const ON_PREM_EMPTY = "No office computer is connected yet.";
export const ON_PREM_EMPTY_HINT = "Connect Tally or Business Central to add the first one.";

/** The computer of a row, and the version of its program when the row has one. */
export function machineLine(row: Connection): string {
  const machine = row.detail?.machine?.trim() || "A computer with no name yet";
  const version = row.detail?.version?.trim();
  return version ? `${machine} · version ${version}` : machine;
}

/** The rows of the view: each local connector row that is not removed. */
export function onPremRows(rows: readonly Connection[] | null | undefined): Connection[] {
  return (rows ?? []).filter((r) => isLinkRow(r) && r.status !== "disconnected");
}

export default function OnPremView({
  rows,
  loading,
  error,
  guides,
  onGuide,
  onReconnect,
  onOpenRow,
}: {
  /** The connections read. Null: the route is dark. Undefined: not here yet. */
  rows: readonly Connection[] | null | undefined;
  loading: boolean;
  error: string | null;
  guides: readonly GuideEntry[];
  onGuide: (kind: GuideKind) => void;
  /** LCJ-5: Connect again on a row that needs an admin. */
  onReconnect: (row: Connection) => void;
  /** Open the row in Connections, where its sheet is. */
  onOpenRow: (name: string) => void;
}) {
  const mine = onPremRows(rows);
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <section aria-label="Connect an office computer" className="flex shrink-0 flex-col gap-3 border-b border-border px-4 py-3">
        <p className="max-w-2xl text-sm text-muted-foreground">{ON_PREM_INTRO(programName())}</p>
        <div className="flex flex-wrap items-center gap-2">
          {guides.map((g) => (
            <Button key={g.kind} variant="secondary" size="sm" icon="Plug" onClick={() => onGuide(g.kind)}>
              {g.label}
            </Button>
          ))}
        </div>
      </section>
      {error && rows === undefined ? (
        <p role="alert" className="m-4 rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {error} Your computers are not shown. Reload the page to try again.
        </p>
      ) : loading && rows === undefined ? (
        <div className="p-4" role="status" aria-label="Loading your computers">
          <SkeletonRows count={3} />
        </div>
      ) : mine.length === 0 ? (
        <EmptyState icon="Monitor" message={ON_PREM_EMPTY} hint={ON_PREM_EMPTY_HINT} />
      ) : (
        <ConnectionList
          rows={mine}
          total={mine.length}
          loading={false}
          canManage
          guideOn
          onLinkReconnect={onReconnect}
          rowExtra={(row) => (
            <p className="px-4 pb-2.5 pl-11 text-xs text-muted-foreground" data-machine="">
              {machineLine(row)}
            </p>
          )}
          onOpen={(id) => {
            const row = mine.find((r) => r.id === id);
            const name = row ? mcpName(row) : null;
            if (name) onOpenRow(name);
          }}
        />
      )}
    </div>
  );
}
