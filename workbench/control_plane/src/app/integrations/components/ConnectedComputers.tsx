"use client";

/**
 * "Connected computers", the member's own list of the AI agents view (task 7328).
 *
 * One row for each computer where an agent works now, or did in the last 30
 * minutes. A press opens its sign-ins, each the same card as before, so no act
 * is lost. All else is in one folded line, "Not active now": the computers of
 * the last 14 days, then the sign-ins that nobody used. The rules are in
 * `../lib/computers.ts`, fenced by `computers.test.ts`.
 *
 * A folded part stays in the page and is only hidden, so each sign-in that
 * can still act is in the markup, and a card keeps what the member opened.
 */

import { Fragment, useEffect, useId, useState, type ReactNode } from "react";

import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { productName } from "@/lib/brand";

import { BoxBadges } from "./BoxConnect";
import type { AgentConnection } from "../lib/agents";
import { expiryView, isBox, newAddress } from "../lib/box";
import {
  LIVE_MINUTES,
  computerList,
  foldWords,
  itemKey,
  quietWords,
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
              {rows.some((row) => row.unused_end) ? <Badge tone="warning">Ends soon</Badge> : null}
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

/**
 * "Not active now". A warning inside shows on the closed line, so an expiry, a
 * new address or the end of an unused sign-in (EA-20e) does not hide.
 */
function NotActive({
  testId,
  quiet,
  unused,
  now,
  renderItem,
  onRemoveAll,
}: {
  testId: string;
  quiet: ComputerRow[];
  unused: ListItem[];
  now: number;
  renderItem: (item: ListItem, view: ItemView) => ReactNode;
  onRemoveAll: (rows: AgentConnection[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const count = signInCount(unused);
  const all = [...quiet.flatMap((c) => c.items), ...unused].flatMap(rowsOf);
  const boxes = quiet.flatMap((c) => c.items.flatMap(rowsOf)).filter(isBox);
  const panel = `${testId}-quiet`;
  return (
    <div data-testid="computers-quiet" className="flex flex-col rounded-lg border border-dashed border-border">
      <div className="flex">
        <Fold open={open} onToggle={() => setOpen((v) => !v)} controls={panel}>
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
              <span className="text-sm text-muted-foreground">Not active now</span>
              {boxes.some((row) => newAddress(row, now)) ? <Badge tone="warning">New address</Badge> : null}
              {boxes.some((row) => expiryView(row.expires_at, now).color) ? (
                <Badge tone="warning">Expires soon</Badge>
              ) : null}
              {all.some((row) => row.unused_end) ? <Badge tone="warning">Ends soon</Badge> : null}
            </span>
            <span className="text-xs font-normal text-muted-foreground">{quietWords(quiet.length, count)}</span>
          </span>
        </Fold>
      </div>
      <div id={panel} hidden={!open} className="border-t border-border">
        <p className="px-3 pt-2 text-xs text-muted-foreground">
          {all.some((row) => row.unused_end)
            ? "Each one stays until it ends or you remove it."
            : "Each one still has access until it expires or you remove it."}
        </p>
        {quiet.length > 0 ? (
          <ul className="flex flex-col gap-2 p-2">
            {quiet.map((computer) => (
              <Computer key={computer.key} computer={computer} now={now} renderItem={renderItem} />
            ))}
          </ul>
        ) : null}
        {unused.length > 0 ? (
          <div data-testid="computers-unused">
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 pt-2">
              <span className="text-xs font-medium text-foreground">{foldWords(count)}</span>
              <Button variant="secondary" size="sm" icon="Trash2" onClick={() => onRemoveAll(unused.flatMap(rowsOf))}>
                Remove all
              </Button>
            </div>
            <ul className="flex flex-col gap-2 p-2">
              {unused.map((item) => (
                <Fragment key={itemKey(item)}>{renderItem(item, { from: null, removeWord: "Remove" })}</Fragment>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** An open page reads the list again after this time. */
const STALE_MS = 5 * 60_000;

export default function ConnectedComputers({
  testId,
  items,
  loading,
  error,
  off,
  renderItem,
  onRemoveAll,
  onStale,
  readOf,
}: {
  testId: string;
  items: ListItem[];
  loading: boolean;
  error: string | null;
  off: boolean;
  renderItem: (item: ListItem, view: ItemView) => ReactNode;
  /** The sign-ins of the fold, as the page shows them now. */
  onRemoveAll: (rows: AgentConnection[]) => void;
  /** Read the list from the server, also after a read that failed. Stable. */
  onStale: () => void;
  /** The answer that `items` comes from. A new one moves the clock. */
  readOf: unknown;
}) {
  // The clock of the last read, so no row moves between two reads. An old clock
  // with new rows would call a use of 90 minutes ago live, and would hide a new
  // address. So each read moves it, from whatever asked for that read.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    // The clock is an external system, and this is the one place that reads it.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setNow(Date.now());
  }, [readOf]);
  // A page that stays open on a second screen gets no focus and no
  // visibilitychange. The minute tick reads again there too. Only an answer
  // moves the clock, so a failed read is tried again at the next minute.
  useEffect(() => {
    if (off) return;
    function check() {
      if (document.visibilityState === "visible" && Date.now() - now >= STALE_MS) onStale();
    }
    const tick = setInterval(check, 60_000);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearInterval(tick);
      document.removeEventListener("visibilitychange", check);
    };
  }, [now, off, onStale]);
  const { live, quiet, unused } = computerList(items, now);
  const headingId = `${testId}-title`;
  return (
    <section aria-labelledby={headingId} data-testid={testId} className="flex flex-col gap-2">
      <div>
        <h2 id={headingId} className="text-sm font-semibold text-foreground">
          {COMPUTERS_TITLE}
        </h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          The computers in use now, or in the last {LIVE_MINUTES} minutes.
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
          {error ? (
            <p role="status" className="text-xs text-warning">
              This list did not refresh, so it can be out of date. {productName()} tries again each minute.
            </p>
          ) : null}
          {live.length > 0 ? (
            <ul className="flex flex-col gap-2">
              {live.map((computer) => (
                <Computer key={computer.key} computer={computer} now={now} renderItem={renderItem} />
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">No computer is in use now.</p>
          )}
          {quiet.length + unused.length > 0 ? (
            <NotActive
              testId={testId}
              quiet={quiet}
              unused={unused}
              now={now}
              renderItem={renderItem}
              onRemoveAll={onRemoveAll}
            />
          ) : null}
        </>
      )}
    </section>
  );
}
