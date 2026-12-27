"use client";

/**
 * The list of connections: one row per connection, filtered by the page. It
 * draws three states: loading (a skeleton), empty (an `EmptyState`) and rows.
 * A row opens the side panel. `rowExtra` draws a control under a row, outside
 * its button (ACC-2, "Who can use"). `footer` scrolls with the list.
 */

import type { ReactNode } from "react";

import { providerLabel } from "../lib/providerLabel";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { EmptyState } from "@/components/EmptyState";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { statusAccent } from "@/lib/statusAccent";

import { ASK_ADMIN_LINE, RECONNECT_LABEL, actOffer, rowAct, type Chip } from "../lib/connectionActs";
import { linkReconnectOffer } from "../lib/connectGuide";
import { isLinkRow, linkStateLine } from "../lib/connectorLink";
import { programName } from "../lib/connectorPairing";
import {
  APP_LABEL,
  NOT_ANSWERING_COLOR,
  NOT_ANSWERING_LABEL,
  STATUS_COLOR,
  STATUS_LABEL,
  TEST_STATE_COLOR,
  TEST_STATE_LABEL,
  actsAsLine,
  errorMessage,
  healthLine,
  lastSyncLabel,
  mcpDown,
  rowLabel,
  mcpTestState,
  scopeLabel,
  testStateLine,
  type Connection,
  type ConnectionKind,
  type McpTestState,
} from "../lib/connections";

const KIND_ICON: Record<ConnectionKind, string> = {
  oauth: "Plug",
  mailbox: "Mail",
  whatsapp: "MessageCircle",
  mcp: "Server",
  api_key: "KeyRound",
};

/**
 * The state chip of a row. INT-WALK-2: `test` is the Test state of a
 * connected MCP row (`mcpTestState`). "untested" and "failed" replace
 * "Connected", in the same chip, with a colour of the one vocabulary.
 * CSY-12: `down` says that the chat cannot reach the server now (`mcpDown`).
 * "Not answering" then replaces each other word, because it is the newest fact.
 */
/** The first word of a row subtitle. A computer that the program links reads as the program, not as "MCP" (LCJ-2c, task 5869). */
export function subtitleProvider(row: Connection): string {
  return isLinkRow(row) ? programName() : providerLabel(row.provider);
}

/** What a row is, once per word. This app is not named in its own list (INT-SHAPE). */
export function rowSubtitle(row: Connection): string {
  const app = row.owning_app === "integrations" ? null : APP_LABEL[row.owning_app];
  const words = [subtitleProvider(row), app, scopeLabel(row)].filter((w): w is string => !!w);
  return [...new Set(words)].join(" · ");
}

export function ConnectionState({
  status,
  test = null,
  down = false,
}: {
  status: Connection["status"];
  test?: McpTestState | null;
  down?: boolean;
}) {
  const shown = !down && (test === "untested" || test === "failed") ? test : null;
  const color = down ? NOT_ANSWERING_COLOR : shown ? TEST_STATE_COLOR[shown] : STATUS_COLOR[status];
  const accent = statusAccent({ color });
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${accent.chip}`}
      data-test-state={shown ?? undefined}
      data-health={down ? "down" : undefined}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${accent.dot}`} aria-hidden />
      {down ? NOT_ANSWERING_LABEL : shown ? TEST_STATE_LABEL[shown] : STATUS_LABEL[status]}
    </span>
  );
}

/**
 * CSY-12: the health line of an MCP row (`healthLine`), or nothing. It wraps,
 * so the reason stays whole at phone width.
 */
export function HealthLine({ row, now }: { row: Connection; now?: number }) {
  const line = healthLine(row, now);
  if (!line) return null;
  const tone = line.down ? "text-destructive" : "text-muted-foreground";
  return (
    <span className={`block break-words text-xs ${tone}`} data-health-line={line.down ? "down" : "up"}>
      {line.text}
    </span>
  );
}

/** The state chip of an API connection, from the one table (FLOW-3). */
export function ActChip({ chip }: { chip: Chip }) {
  const accent = statusAccent({ color: chip.color });
  return (
    <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${accent.chip}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${accent.dot}`} aria-hidden />
      {chip.label}
    </span>
  );
}

export default function ConnectionList({
  rows,
  total,
  loading,
  selectedId,
  now,
  onOpen,
  onClearFilters,
  rowExtra,
  footer,
  canManage = false,
  onApiReconnect,
  reconnecting = null,
  guideOn = false,
  onLinkReconnect,
  onMcpReconnect,
  numberToReconnect,
  onNumberReconnect,
}: {
  rows: Connection[];
  /** Rows before the filters. Zero means there are none at all. */
  total: number;
  loading: boolean;
  selectedId?: string | null;
  now?: number;
  onOpen: (id: string) => void;
  /** INT-RECON: the member holds `integrations:manage`. */
  canManage?: boolean;
  /** INT-RECON: start the sign-in of a T1 API row again. */
  onApiReconnect?: (row: Connection) => void;
  /** The provider whose sign-in starts now. */
  reconnecting?: string | null;
  /** LCJ-5: the connect guide is on for the org (`connect_guide`, and `link_connectors`). */
  guideOn?: boolean;
  /** LCJ-5: open the guide dialog of a link row that needs an admin, on the code step. */
  onLinkReconnect?: (row: Connection) => void;
  /** INT-SHAPE: open the sign-in of an MCP row that needs it again. */
  onMcpReconnect?: (row: Connection) => void;
  /** WS-20 WA-C4b: the account id of a company WhatsApp number that this person may connect again. */
  numberToReconnect?: (row: Connection) => string | null;
  /** WS-20 WA-C4b: open the token dialog of that number. */
  onNumberReconnect?: (row: Connection) => void;
  onClearFilters?: () => void;
  rowExtra?: (row: Connection) => ReactNode;
  footer?: ReactNode;
}) {
  if (loading) {
    return (
      <div className="p-4" role="status" aria-label="Loading connections">
        <SkeletonRows count={6} />
      </div>
    );
  }
  if (total === 0) {
    const none = (
      <EmptyState
        icon="Plug"
        message="No connections yet."
        hint="Connect an account in its app, or add an MCP server here."
      />
    );
    if (!footer) return none;
    return (
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        {none}
        {footer}
      </div>
    );
  }
  if (rows.length === 0) {
    return (
      <EmptyState
        icon="Filter"
        message="No connections match these filters."
        action={onClearFilters ? { label: "Clear filters", onClick: onClearFilters } : undefined}
      />
    );
  }
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <ul className="divide-y divide-border" aria-label="Connections">
        {rows.map((row) => {
          // LNK-4: a local connector row says its state in plain words.
          const linkLine = linkStateLine(row, now);
          const act = rowAct(row);
          const error = linkLine || act ? "" : errorMessage(row.last_error) || testStateLine(row);
          // IN-8c (D98): who an OAuth MCP connection acts as. React draws it
          // as text, so a name with markup in it stays text.
          const actsAs = actsAsLine(row);
          // INT-RECON: outside the row button, because a button holds no button.
          // LCJ-5: a link row that needs an admin offers the same act, through the guide dialog.
          const link = isLinkRow(row);
          const offer = link ? linkReconnectOffer(row, canManage, guideOn) : actOffer(row, canManage);
          // A server with a stored key has no sign-in to repeat (`can_connect`).
          const mcpAgain =
            !link && row.kind === "mcp" && row.can_connect === true && row.status === "needs_reconnect" && canManage && onMcpReconnect !== undefined;
          return (
            <li key={row.id}>
              <button
                type="button"
                onClick={() => onOpen(row.id)}
                aria-current={selectedId === row.id ? "true" : undefined}
                className={`flex w-full items-center gap-3 px-4 py-2.5 text-left tech-transition hover:bg-secondary ${selectedId === row.id ? "bg-secondary" : ""}`}
              >
                <Icon name={KIND_ICON[row.kind]} className="h-4 w-4 shrink-0 text-muted-foreground" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-foreground">{rowLabel(row)}</span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {rowSubtitle(row)}
                  </span>
                  {actsAs ? (
                    <span className="block truncate text-xs text-muted-foreground" data-acts-as="">
                      {actsAs}
                    </span>
                  ) : null}
                  {linkLine ? (
                    <span className="block break-words text-xs text-muted-foreground" data-link-state="">
                      {linkLine}
                    </span>
                  ) : null}
                  {act?.line ? (
                    <span className="block break-words text-xs text-muted-foreground" data-act-line="">
                      {act.line}
                    </span>
                  ) : null}
                  {error ? <span className="block break-words text-xs text-destructive">{error}</span> : null}
                  <HealthLine row={row} now={now} />
                </span>
                {act?.chip ? (
                  <ActChip chip={act.chip} />
                ) : (
                  <ConnectionState status={row.status} test={mcpTestState(row)} down={mcpDown(row)} />
                )}
                <span className="hidden w-20 shrink-0 text-right text-xs text-muted-foreground sm:block">
                  {lastSyncLabel(row.last_sync_at, now)}
                </span>
              </button>
              {offer ? (
                <div
                  className="px-4 pb-2.5 pl-11 pt-1"
                  data-api-reconnect={link ? undefined : offer}
                  data-link-reconnect={link ? offer : undefined}
                >
                  {offer === "button" ? (
                    <Button
                      variant="primary"
                      size="sm"
                      icon="LogIn"
                      loading={reconnecting === row.provider}
                      disabled={reconnecting !== null}
                      onClick={() => (link ? onLinkReconnect?.(row) : onApiReconnect?.(row))}
                    >
                      {act?.label ?? RECONNECT_LABEL}
                    </Button>
                  ) : (
                    <p className="text-xs text-muted-foreground">{ASK_ADMIN_LINE}</p>
                  )}
                </div>
              ) : null}
              {mcpAgain ? (
                <div className="px-4 pb-2.5 pl-11 pt-1" data-mcp-reconnect="">
                  <Button variant="primary" size="sm" icon="LogIn" onClick={() => onMcpReconnect?.(row)}>
                    Reconnect
                  </Button>
                </div>
              ) : null}
              {onNumberReconnect && numberToReconnect?.(row) ? (
                <div className="px-4 pb-2.5 pl-11 pt-1" data-number-reconnect="">
                  <Button variant="primary" size="sm" icon="RefreshCw" onClick={() => onNumberReconnect(row)}>
                    {RECONNECT_LABEL}
                  </Button>
                </div>
              ) : null}
              {rowExtra?.(row)}
            </li>
          );
        })}
      </ul>
      {footer}
    </div>
  );
}
