"use client";

/**
 * "Connected computers", the member's own list of the AI agents view (task 7328).
 *
 * One row for each computer that used a sign-in in the last 14 days. A press
 * opens its sign-ins, each the same card as before, so no act is lost. The
 * sign-ins that nobody used fold into one line at the end. The rules are in
 * `../lib/computers.ts`, fenced by `computers.test.ts`.
 *
 * A folded part stays in the page and is only hidden, so each sign-in that
 * can still act is in the markup, and a card keeps what the member opened.
 */

import { Fragment, useId, useState, type ReactNode } from "react";

import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";

import { BoxBadges } from "./BoxConnect";
import type { AgentConnection } from "../lib/agents";
import { isBox, newAddress } from "../lib/box";
import {
  UNUSED_DAYS,
  computerList,
  foldWords,
  itemKey,
  rowsOf,
  signInCount,
  statusWords,
  type ComputerRow,
} from "../lib/computers";
import type { ListItem } from "../lib/machinePair";

export const COMPUTERS_TITLE = "Connected computers";

export interface ItemView {
  /** The computer the member looks at, or `null`. The Disconnect words need it. */
  from: string | null;
  /** The button that ends a sign-in. */
  removeWord: "Disconnect" | "Remove";
}

/** The button that opens and shuts a part of the list. */
function Fold({
  open,
  onToggle,
  controls,
  children,
}: {
  open: boolean;
  onToggle: () => void;
  controls: string;
  children: ReactNode;
}) {
  return (
    <Button
      variant="ghost"
      size="none"
      layout="flex items-center"
      className="min-w-0 flex-1 gap-3 rounded-lg p-3 text-left"
      aria-expanded={open}
      aria-controls={controls}
      onClick={onToggle}
    >
      {children}
      <Icon
        name="ChevronDown"
        size={14}
        className={`ml-auto shrink-0 text-muted-foreground ${open ? "rotate-180" : ""}`}
      />
    </Button>
  );
}

function Computer({
  computer,
  now,
  renderItem,
}: {
  computer: ComputerRow;
  now: number;
  renderItem: (item: ListItem, view: ItemView) => ReactNode;
}) {
  const rows = computer.items.flatMap(rowsOf);
  // The box that expires first, so a closed row shows the nearest expiry.
  const box = rows.filter(isBox).sort((a, b) => Date.parse(a.expires_at) - Date.parse(b.expires_at))[0];
  // A box that called from a new address must be seen, so its row starts open.
  const moved = rows.some((row) => newAddress(row, now));
  const [open, setOpen] = useState(moved);
  const panel = useId();
  const from = computer.byProgram ? null : computer.name;
  // A row with the name of a program says it once.
  const programs = computer.byProgram ? "No computer named" : computer.programs.join(", ");
  return (
    <li data-testid="computer-row" data-computer={computer.name} className="flex flex-col rounded-lg border border-border bg-card">
      <div className="flex">
        <Fold open={open} onToggle={() => setOpen((v) => !v)} controls={panel}>
          <Icon
            name={computer.byProgram ? "Bot" : "Monitor"}
            size={18}
            className="shrink-0 text-muted-foreground"
          />
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
              <span className="min-w-0 truncate text-sm font-medium text-foreground">{computer.name}</span>
              {box ? <BoxBadges row={box} /> : null}
              {moved ? <Badge tone="warning">New address</Badge> : null}
            </span>
            <span className="flex min-w-0 flex-wrap items-center gap-x-2 text-xs font-normal">
              <span data-testid="computer-status" className={computer.sessions > 0 ? "text-success" : "text-muted-foreground"}>
                {statusWords(computer, now)}
              </span>
              {programs ? <span className="truncate text-muted-foreground">{programs}</span> : null}
            </span>
          </span>
        </Fold>
      </div>
      <div id={panel} hidden={!open}>
        <p className="border-t border-border px-3 pt-2 text-xs text-muted-foreground">
          {computer.byProgram ? "The sign-ins of this program." : "The sign-ins that this computer uses."}
        </p>
        <ul className="flex flex-col gap-2 p-2">
          {computer.items.map((item) => (
            <Fragment key={itemKey(item)}>{renderItem(item, { from, removeWord: "Disconnect" })}</Fragment>
          ))}
        </ul>
      </div>
    </li>
  );
}

export default function ConnectedComputers({
  testId,
  items,
  loading,
  error,
  off,
  renderItem,
  onRemoveAll,
}: {
  testId: string;
  items: ListItem[];
  loading: boolean;
  error: string | null;
  off: boolean;
  renderItem: (item: ListItem, view: ItemView) => ReactNode;
  /** The sign-ins of the fold, as the page shows them now. */
  onRemoveAll: (rows: AgentConnection[]) => void;
}) {
  // One clock for the life of the page, so a new read does not move a row by
  // time alone. A use after it reads "just now".
  const [now] = useState(() => Date.now());
  const { computers, unused } = computerList(items, now);
  const [openFold, setOpenFold] = useState(false);
  const headingId = `${testId}-title`;
  const count = signInCount(unused);
  return (
    <section aria-labelledby={headingId} data-testid={testId} className="flex flex-col gap-2">
      <div>
        <h2 id={headingId} className="text-sm font-semibold text-foreground">
          {COMPUTERS_TITLE}
        </h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          The computers where your agents worked in the last {UNUSED_DAYS} days.
        </p>
      </div>
      {loading ? (
        <SkeletonRows count={2} />
      ) : off ? (
        <EmptyState icon="PowerOff" message="Agent connections are off for this workspace." />
      ) : error && items.length === 0 ? (
        <EmptyState icon="TriangleAlert" message="The list did not load." hint={error} />
      ) : items.length === 0 ? (
        <EmptyState icon="Bot" message="You have not connected an agent yet." hint="Use the steps above to connect one." />
      ) : (
        <>
          {computers.length > 0 ? (
            <ul className="flex flex-col gap-2">
              {computers.map((computer) => (
                <Computer key={computer.key} computer={computer} now={now} renderItem={renderItem} />
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">No agent worked in the last {UNUSED_DAYS} days.</p>
          )}
          {unused.length > 0 ? (
            <div data-testid="computers-unused" className="flex flex-col rounded-lg border border-dashed border-border">
              <div className="flex flex-wrap items-center gap-2 pr-3">
                <Fold open={openFold} onToggle={() => setOpenFold((v) => !v)} controls={`${testId}-unused`}>
                  <span className="min-w-0 text-sm text-muted-foreground">{foldWords(count)}</span>
                </Fold>
                <Button variant="secondary" size="sm" icon="Trash2" onClick={() => onRemoveAll(unused.flatMap(rowsOf))}>
                  Remove all
                </Button>
              </div>
              <div id={`${testId}-unused`} hidden={!openFold}>
                <p className="border-t border-border px-3 pt-2 text-xs text-muted-foreground">
                  Each one still works until it expires or you remove it.
                </p>
                <ul className="flex flex-col gap-2 p-2">
                  {unused.map((item) => (
                    <Fragment key={itemKey(item)}>{renderItem(item, { from: null, removeWord: "Remove" })}</Fragment>
                  ))}
                </ul>
              </div>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}
