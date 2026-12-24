"use client";

/**
 * The Sync health card of the CRM settings page (WS-53 CRM-Q9, spec section 18.3).
 *
 * It shows what the mirror holds and what it leaves out: the Zoho count against
 * ours, the records the last run skipped, the modules that Zoho has and the
 * mirror does not read, the credits, and the last runs. It is for an admin and
 * for Mirror mode only. In Native mode the page does not draw it.
 *
 * Since WS-53 CRM-Q17b item 8 the card opens with "Needs you" (`needsYou`):
 * the modules that Zoho refuses, the held modules and the large ones, each
 * with one action. Since CRM-U17b-2c each Sync box, and "Pause syncing
 * this", saves through `useAction` and shows a `SaveMark` (`holdSpec`). The
 * mark offers Undo only when the key already had a hold entry. A sync run is not a save, so it keeps its toast.
 * Since CRM-Q32-4 it also names the open questions about
 * the data, and "Answer" opens Settings → Open questions. The table of counts and the list of Zoho modules fold
 * under "Details". The Sync switch of a turned-off module is disabled.
 */

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import ProgressBar from "@/components/ui/ProgressBar";
import { Skeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useAction } from "@/lib/useAction";
import { Fragment, useId, useRef, useState, type ReactNode } from "react";
import { pushView } from "../lib/history";
import { DEFAULT_VIEW, selectSection, viewHref } from "../lib/urlState";
import * as api from "../lib/api";
import { CrmError } from "../lib/api";
import { syncFailureMessage } from "../lib/connect";
import {
  NEEDS_YOU_ACTIONS,
  activityLines,
  agoLabel,
  creditsPercent,
  difference,
  differenceLabel,
  entityLabel,
  holdsOf,
  isHeld,
  isHoldable,
  isRunning,
  isTurnedOff,
  moduleState,
  needsYou,
  recordCount,
  runLine,
  shortReadSentence,
  shortReads,
  statusLines,
  tieStallSentence,
  tieStalls,
  unmappedCount,
  type ActivityLine,
  type NeedsYouItem,
  type SyncHealth,
} from "../lib/syncHealth";
import { withHeld } from "../lib/cardSaves";
import { writeBusy } from "../lib/pipelineSaves";
import { holdSpec, type CardWrite } from "../lib/saveUndo";
import MarkLine from "./MarkLine";
import { invalidateCrmMode, useSyncHealth } from "../lib/useCrmMode";
import { Card } from "./SettingsCards";
import { productName } from "@/lib/brand";

const NOTE = "The Zoho count against ours, records left out and the last error.";

/** `busyKey` while a hold write runs. No entity key starts with `@`. */
const HOLD_WRITE = "@hold";

/** CRM-Q17b: the badge of each kind of "Needs you" item. */
const NEEDS_YOU_BADGES: Record<
  NeedsYouItem["kind"],
  { tone: "warning" | "neutral" | "primary"; label: string }
> = {
  unavailable: { tone: "warning", label: "Unavailable" },
  held: { tone: "neutral", label: "Held" },
  large: { tone: "neutral", label: "Large" },
  // CRM-Q32-4: questions wait for the admin, in the tone of the rail count.
  questions: { tone: "primary", label: "Questions" },
};

/** CRM-Q24: the badge of each kind of activity line. */
const ACTIVITY_BADGES: Record<ActivityLine["kind"], { tone: "warning" | "neutral" | "success"; label: string }> = {
  parentless: { tone: "neutral", label: "No record" },
  dropped: { tone: "warning", label: "Not synced" },
  waiting: { tone: "neutral", label: "Waiting" },
  recovered: { tone: "success", label: "Back" },
};

const th = "px-2 py-1.5 text-left text-[10px] font-medium uppercase tracking-wide text-muted-foreground";
const td = "px-2 py-1.5 text-xs text-foreground tabular-nums";

/** What a hold control needs from the card. */
export type HoldWrites = {
  write: CardWrite;
  /** The value on screen: the written one, or its rollback. */
  onSaved: (key: string, sync: boolean) => void;
  /** The server holds an entry for the key. */
  hasEntry: (key: string) => boolean;
  /** A write landed, so the key has an entry from now on. */
  onStored: (key: string) => void;
};

const NO_HOLD_WRITES: HoldWrites = {
  write: async (work) => void (await work()),
  onSaved: () => {},
  hasEntry: () => false,
  onStored: () => {},
};

/**
 * One hold control with its own save: `render` draws the control and the mark
 * line. `set` saves the new value, and Undo writes the stored one.
 */
function HoldControl({
  holdKey,
  name,
  synced,
  writes,
  markClass,
  render,
}: {
  holdKey: string;
  name: string;
  /** The stored value. */
  synced: boolean;
  writes: HoldWrites;
  /** Layout only: the side of the mark. */
  markClass?: string;
  render: (set: (sync: boolean) => void, running: boolean, mark: ReactNode) => ReactNode;
}) {
  const action = useAction();
  const set = (sync: boolean) =>
    void action.run(
      holdSpec({
        api,
        write: writes.write,
        key: holdKey,
        name,
        before: synced,
        after: sync,
        stored: writes.hasEntry(holdKey),
        onSaved: (value) => {
          writes.onStored(holdKey);
          writes.onSaved(holdKey, value);
        },
        optimistic: {
          apply: () => writes.onSaved(holdKey, sync),
          rollback: () => writes.onSaved(holdKey, synced),
        },
      }),
    );
  return <>{render(set, writeBusy(false, action.phase), <MarkLine action={action} at="bare" className={markClass} />)}</>;
}

/** The card, drawn from a health answer that the caller already holds. */
export function SyncHealthCardView({
  health,
  nowMs = Date.now(),
  syncing = false,
  onSyncNow,
  busyKey = null,
  holds = NO_HOLD_WRITES,
  onSyncOnly = () => undefined,
  detailsOpen = false,
  rowsOpen = false,
  onReconnect = () => pushView(viewHref(selectSection(DEFAULT_VIEW, "setup"))),
  onAnswer = () => pushView(viewHref(selectSection(DEFAULT_VIEW, "questions"))),
}: {
  health: SyncHealth;
  nowMs?: number;
  syncing?: boolean;
  onSyncNow: () => void;
  /** CRM-Q16: the key of a hold write or a one-module run that is in flight. */
  busyKey?: string | null;
  /** CRM-Q16: the write of a hold. `false` holds the key, `true` releases it. */
  holds?: HoldWrites;
  /** CRM-Q16: sync this one key on its own. */
  onSyncOnly?: (key: string) => void;
  /** CRM-Q17b item 8: the table of counts starts open. A test opens it. */
  detailsOpen?: boolean;
  /** Each row of that table starts open, with its four counts. A test opens them. */
  rowsOpen?: boolean;
  /** "Connect again" of a missing scope: Setup and sync, where the consent is. */
  onReconnect?: () => void;
  /** CRM-Q32-4: "Answer" opens Settings → Open questions. */
  onAnswer?: () => void;
}) {
  const lines = statusLines(health, nowMs);
  const running = isRunning(health);
  const label = (key: string) => entityLabel(key, health.modules);
  const needs = needsYou(health);
  const [open, setOpen] = useState(detailsOpen);
  const detailsId = useId();
  const [rowsShown, setRowsShown] = useState<Record<string, boolean>>({});
  const rowOpen = (key: string) => rowsShown[key] ?? rowsOpen;
  const short = shortReads(health);
  const stalled = tieStalls(health);
  const activities = activityLines(health);
  /** The one button of a "Needs you" item. */
  const act = (item: NeedsYouItem) => {
    // "hold" is a save, and its row runs it (`HoldControl`).
    if (item.action !== "reconnect" && item.action !== "answer") onSyncOnly(item.key);
    else if (item.action === "reconnect") onReconnect();
    else if (item.action === "answer") onAnswer();
  };

  return (
    <Card title="Sync health" note={NOTE}>
      <div className="divide-y divide-border/60">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
          <span className="text-sm font-medium text-foreground">{lines.synced}</span>
          {lines.next && <span className="text-xs text-muted-foreground">{lines.next}</span>}
          <Button
            variant="secondary"
            size="sm"
            className="ml-auto"
            loading={syncing || running}
            disabled={running}
            onClick={onSyncNow}
          >
            Sync now
          </Button>
          {lines.error && (
            <p role="alert" className="basis-full text-xs text-destructive">
              {lines.error}
            </p>
          )}
        </div>

        {/* CRM-Q17b item 8: what needs the admin, each with one action. */}
        {needs.length > 0 && (
          <section className="px-4 py-3" aria-label="Needs you">
            <h3 className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
              Needs you
            </h3>
            <ul className="space-y-1.5 pt-2">
              {needs.map((item) => {
                const badge = NEEDS_YOU_BADGES[item.kind];
                // "Pause syncing this" writes while a run goes on, as before. A run of
                // one key waits for the run that holds the lock.
                const blocked =
                  (busyKey !== null && busyKey !== item.key) || (item.kind !== "large" && running);
                return (
                  <HoldControl
                    key={item.key}
                    holdKey={item.key}
                    name={label(item.key)}
                    synced={!isHeld(health, item.key)}
                    writes={holds}
                    render={(set, running_, mark) => (
                      <li className="text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={badge.tone}>{badge.label}</Badge>
                          {item.name && <span className="font-medium text-foreground">{item.name}</span>}
                          {item.text && (
                            // A whole line of its own on a phone, so the words never
                            // squeeze between the badge and the button.
                            <span className="min-w-0 basis-full text-muted-foreground sm:flex-1 sm:basis-auto">
                              {item.text}
                            </span>
                          )}
                          {item.action ? (
                            <Button
                              variant="secondary"
                              size="sm"
                              className="ml-auto shrink-0"
                              loading={busyKey === item.key}
                              // A link to another section waits for no run.
                              disabled={
                                item.action === "reconnect" || item.action === "answer"
                                  ? false
                                  : blocked || running_
                              }
                              onClick={() => (item.action === "hold" ? set(false) : act(item))}
                            >
                              {NEEDS_YOU_ACTIONS[item.action]}
                            </Button>
                          ) : null}
                        </div>
                        {mark}
                      </li>
                    )}
                  />
                );
              })}
            </ul>
          </section>
        )}

        {(short.length > 0 || stalled.length > 0 || activities.length > 0) && (
          <div className="px-2 pb-2">
            {short.length > 0 && (
              <ul className="space-y-1 px-2 pt-2" aria-label="Short reads">
                {short.map((entity) => (
                  <li key={entity.key} className="flex flex-wrap items-center gap-2 text-xs">
                    <Badge tone="warning">Some missing</Badge>
                    <span className="font-medium text-foreground">{label(entity.key)}</span>
                    <span className="min-w-0 basis-full text-muted-foreground sm:flex-1 sm:basis-auto">
                      {shortReadSentence(entity)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {stalled.length > 0 && (
              <ul className="space-y-1 px-2 pt-2" aria-label="Paused syncs">
                {stalled.map((entity) => (
                  <li key={entity.key} className="flex flex-wrap items-center gap-2 text-xs">
                    <Badge tone="warning">Paused</Badge>
                    <span className="min-w-0 flex-1 text-muted-foreground">
                      {tieStallSentence(label(entity.key))}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {activities.length > 0 && (
              <ul className="space-y-1 px-2 pt-2" aria-label="Activities left out">
                {activities.map((line) => (
                  <li key={line.key} className="flex flex-wrap items-center gap-2 text-xs">
                    <Badge tone={ACTIVITY_BADGES[line.kind].tone}>{ACTIVITY_BADGES[line.kind].label}</Badge>
                    <span className="min-w-0 flex-1 text-muted-foreground">{line.text}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* CRM-Q17b item 8: the detail table folds. */}
        <div className="px-4 py-2">
          <Button
            variant="ghost"
            size="sm"
            icon={open ? "ChevronDown" : "ChevronRight"}
            aria-expanded={open}
            aria-controls={detailsId}
            onClick={() => setOpen((was) => !was)}
          >
            {open ? "Hide the details" : "Show the details"}
          </Button>
        </div>
        {open && (
          <div id={detailsId} className="divide-y divide-border/60">
            {/* The table scrolls sideways on a phone. The lists below it do not, so
                they stay in a sibling block (visual review, CRM-Q16). */}
            <div className="px-2 pt-2" aria-label="Counts by record type">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[28rem]">
                  <thead>
                    <tr>
                      <th className={th}>Records</th>
                      <th className={th}>In Zoho</th>
                      <th className={th}>In {productName()}</th>
                      <th className={th}>Difference</th>
                      {/* The one control. A held module does not sync. */}
                      <th className={th}>Sync</th>
                    </tr>
                  </thead>
                  <tbody>
                    {health.entities.map((entity) => {
                      const heldRow = isHeld(health, entity.key);
                      // A held row is behind on purpose, so its gap is not a warning.
                      const diff = heldRow ? null : difference(entity);
                      // CRM-Q17b item 8: Zoho refuses a turned-off module, so a
                      // switch would change nothing. It is disabled.
                      const off = isTurnedOff(entity);
                      const expanded = rowOpen(entity.key);
                      const counts: [string, number][] = [
                        ["Left out", entity.last_run.skipped ?? 0],
                        ["No matching record", entity.last_run.unlinked ?? 0],
                        ["Could not save", entity.last_run.failed ?? 0],
                        // CRM-Q19: values that a Field map rule could not put into its column.
                        ["Did not fit", unmappedCount(entity)],
                      ];
                      return (
                        <HoldControl
                          key={entity.key}
                          holdKey={entity.key}
                          name={label(entity.key)}
                          synced={!heldRow}
                          writes={holds}
                          // The table scrolls sideways on a phone. The box is in the last
                          // column, so its mark sits at that end.
                          markClass="justify-end"
                          render={(set, running_, mark) => (
                        <Fragment>
                          <tr aria-label={label(entity.key)}>
                            <td className="px-2 py-1.5 text-xs font-medium text-foreground">
                              <Button
                                variant="ghost"
                                size="sm"
                                icon={expanded ? "ChevronDown" : "ChevronRight"}
                                aria-expanded={expanded}
                                aria-label={`${label(entity.key)} counts`}
                                onClick={() =>
                                  setRowsShown((was) => ({ ...was, [entity.key]: !rowOpen(entity.key) }))
                                }
                              >
                                {label(entity.key)}
                              </Button>
                            </td>
                            <td className={td}>
                              {entity.zoho_count === null ? "—" : recordCount(entity.zoho_count)}
                            </td>
                            <td className={td}>
                              {entity.ours === null ? "—" : recordCount(entity.ours)}
                            </td>
                            <td className={td}>
                              {diff !== null && <Badge tone="warning">{differenceLabel(diff)}</Badge>}
                            </td>
                            <td className={td}>
                              {isHoldable(entity.key) ? (
                                <Checkbox
                                  size="sm"
                                  className="align-middle disabled:bg-muted"
                                  checked={!heldRow}
                                  disabled={off || busyKey !== null || running_}
                                  title={off ? "Turned off in your Zoho" : undefined}
                                  aria-label={`Sync ${label(entity.key)}`}
                                  onChange={(e) => set(e.currentTarget.checked)}
                                />
                              ) : (
                                "—"
                              )}
                            </td>
                          </tr>
                          {expanded && (
                            <tr aria-label={`${label(entity.key)} last run`}>
                              <td colSpan={5} className="px-2 pb-2 text-xs text-muted-foreground">
                                {counts.map(([name, n], i) => (
                                  <span key={name}>
                                    {i > 0 && " · "}
                                    {name} <span className="tabular-nums text-foreground">{n}</span>
                                  </span>
                                ))}
                              </td>
                            </tr>
                          )}
                          {/* The mark has its own row, with no height while idle. */}
                          <tr>
                            <td colSpan={5} className="p-0">
                              {mark}
                            </td>
                          </tr>
                        </Fragment>
                          )}
                        />
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {health.modules.length > 0 && (
              <div className="px-4 py-3" aria-label="Modules in your Zoho">
                <h3 className="text-[10px] uppercase tracking-wide text-muted-foreground">
                  Modules in your Zoho
                </h3>
                <ul className="space-y-1 pt-2">
                  {health.modules.map((module) => (
                    <li key={module.api_name} className="flex items-center gap-2 text-xs">
                      <span className="text-foreground">{module.label}</span>
                      {module.custom && <span className="text-muted-foreground">custom</span>}
                      <span className="ml-auto text-muted-foreground">{moduleState(module)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        <div className="px-4 py-3" aria-label="Credits">
          <ProgressBar
            percent={creditsPercent(health.credits)}
            label="Credits used in 24 hours"
            detail={`${health.credits.used_24h} of ${health.credits.budget_24h} credits in 24 hours`}
          />
        </div>

        <div className="px-4 py-3" aria-label="Recent runs">
          <CollapsibleSection label="Recent runs" count={health.history.length} defaultOpen={false} keepMounted>
            {health.history.length === 0 ? (
              <p className="pt-2 text-xs text-muted-foreground">No run yet.</p>
            ) : (
              <ul className="space-y-0.5 pt-2">
                {health.history.map((run, i) => (
                  <li key={`${run.started_at}-${i}`} className="flex gap-2 text-xs text-foreground">
                    <span>{runLine(run)}</span>
                    <span className="ml-auto text-muted-foreground">
                      {agoLabel(run.started_at, nowMs)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CollapsibleSection>
        </div>
      </div>
    </Card>
  );
}

/** The card with its data. The page draws it for an admin in Mirror mode. */
export default function SyncHealthCard() {
  const toast = useToast();
  const { health, loading, refresh } = useSyncHealth(true);
  const [syncing, setSyncing] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  // What the card wrote, until a re-read brings a new answer. So a failed
  // re-read leaves no old value for the next Undo. Set during the render.
  const [served, setServed] = useState(health);
  const [held, setHeld] = useState<Record<string, boolean>>({});
  // The keys that this card wrote. The server has an entry for each, also
  // when the re-read after the write failed. No route removes an entry.
  const wrote = useRef(new Set<string>());
  if (served !== health) {
    setServed(health);
    setHeld({});
  }

  async function syncNow() {
    setSyncing(true);
    try {
      await api.syncZohoNow();
      toast.show({ key: "crm-sync", variant: "success", title: "Sync started" });
    } catch (err) {
      const e = err instanceof CrmError ? err : null;
      toast.show({
        key: "crm-sync",
        variant: "error",
        title: syncFailureMessage(e?.status ?? 0, e?.code),
      });
    } finally {
      setSyncing(false);
      invalidateCrmMode();
    }
  }

  /** CRM-Q16: a hold write, or its Undo. Each hold control waits while it runs. */
  const write: CardWrite = async (work) => {
    setBusyKey(HOLD_WRITE);
    try {
      await work();
    } finally {
      setBusyKey(null);
      invalidateCrmMode();
    }
  };

  /** CRM-Q16: one key on its own, also when it is held. */
  async function syncOnly(key: string) {
    setBusyKey(key);
    try {
      await api.syncZohoNow({ only: key });
      toast.show({ key: "crm-sync", variant: "success", title: "Sync started" });
    } catch (err) {
      const e = err instanceof CrmError ? err : null;
      toast.show({
        key: "crm-sync",
        variant: "error",
        title: syncFailureMessage(e?.status ?? 0, e?.code),
      });
    } finally {
      setBusyKey(null);
      invalidateCrmMode();
    }
  }

  if (!health) {
    return (
      <Card title="Sync health" note={NOTE}>
        {loading ? (
          <div className="space-y-2 px-4 py-3" aria-label="Loading the sync health">
            <Skeleton className="h-4 w-48" />
            <Skeleton className="h-4 w-32" />
          </div>
        ) : (
          <div className="flex items-center gap-3 px-4 py-3">
            <p className="text-xs text-muted-foreground">
              Could not load the sync health. Try again.
            </p>
            <Button size="sm" variant="secondary" onClick={() => refresh()}>
              Try again
            </Button>
          </div>
        )}
      </Card>
    );
  }
  return (
    <SyncHealthCardView
      health={withHeld(health, held)}
      syncing={syncing}
      onSyncNow={syncNow}
      busyKey={busyKey}
      holds={{
        write,
        onSaved: (key, sync) => setHeld((was) => ({ ...was, [key]: !sync })),
        // The SERVED health, and not the one with the written values over it.
        hasEntry: (key) => wrote.current.has(key) || key in holdsOf(health),
        onStored: (key) => void wrote.current.add(key),
      }}
      onSyncOnly={syncOnly}
    />
  );
}
