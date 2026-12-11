"use client";

/**
 * Connect Google Calendar and Outlook (WS-CAL CE-10c, task 66).
 *
 * One component set draws every face of the feature, so the settings sheet and the Calendar page
 * show the SAME buttons:
 *
 * - `ConnectedCalendarsView` is the pure face. It takes the list and the handlers as props, so a
 *   render test can drive each state.
 * - `ConnectedCalendarsSection` is the "Connected calendars" section of the settings sheet.
 * - `CalendarConnectPrompt` is the one-line offer on the Calendar page when no calendar is
 *   connected.
 * - `CalendarConnectReturn` reads `calendar_connected`, `calendar_error` and `settings` from the
 *   URL once, then cleans the address.
 *
 * Nothing draws while the list answers "not enabled" (a 404 from the gateway), so the feature
 * ships dark with no public flag. The words live in `../lib/calendarConnections.ts` and
 * `../lib/connectGuide.ts`. State of the data: `useCachedResource`, refreshed after each write.
 *
 * Fence: `CalendarConnections.test.tsx`.
 */

import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import Button from "@/components/ui/Button";
import Switch from "@/components/ui/Switch";
import Checkbox from "@/components/ui/Checkbox";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { useToast } from "@/components/ui/Toast";
import { peek, put } from "@/lib/dataCache";

import AlsoSyncCalendar from "./AlsoSyncCalendar";
import { ProviderMark } from "./ProviderMark";
import CardMenu from "@/components/studio/CardMenu";
import { useCalendarConnections, useConnect } from "../lib/useCalendarConnect";

export { useCalendarConnections, useConnect };

import {
  CONNECTIONS_KEY,
  CONNECT_LABEL,
  PROVIDER_NAME,
  cleanedHref,
  connectable,
  disconnect,
  disconnectCopy,
  errorCopy,
  hasSyncError,
  pushSwitchLabel,
  setPushTasks,
  setCalendarTick,
  calendarOffNote,
  CONNECTED_LINE,
  accountStatusLine,
  addable,
  chooseCalendarsLabel,
  PUSH_OFF_NOTE,
  isEnabled,
  reconnectHint,
  stillReconnectLine,
  recallStarted,
  refreshConnections,
  calendarResultCard,
  returnNotice,
  rowState,
  adminConsentNote,
  showsAdminConsent,
  showsPrompt,
  visibleOffers,
  syncNow,
  syncResultLine,
  wantsSettings,
  type CalendarConnection,
  type ConnectionsList,
  type Provider,
  type ReturnNotice,
} from "../lib/calendarConnections";
import { ConnectResultCardView } from "../../integrations/components/ApiConnect";
import { getMailAppInfo } from "../../email/lib/api";
import { adminConsentUrl } from "../../email/lib/connect";
import {
  ADMIN_NOTE,
  ALSO_SYNC_STEPS,
  ALSO_SYNC_TITLE,
  FULL_GUIDE_LINE,
  GUIDE_LISTS,
  SYNC_NOTES,
  SYNC_TITLE,
} from "../lib/connectGuide";
import { productName } from "@/lib/brand";

// ── The How to connect panel ────────────────────────────────────────────────

export function HowToConnectPanel({ defaultOpen = false }: { defaultOpen?: boolean }) {
  const [copied, setCopied] = useState(false);
  return (
    <CollapsibleSection label="How to connect" defaultOpen={defaultOpen} keepMounted className="mb-2 [&_h3]:text-xs">
      <div className="space-y-3 text-xs leading-snug text-muted-foreground">
        {GUIDE_LISTS.map((list) => (
          <div key={list.id}>
            <p className="mb-0.5 font-medium text-foreground">{list.title}</p>
            <ol className="list-decimal space-y-0.5 pl-4">
              {list.steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
            {list.id === "microsoft-365" && (
              <div className="mt-1.5 rounded border border-border bg-background/60 p-2">
                <p className="select-all break-words text-foreground">{ADMIN_NOTE}</p>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  icon={copied ? "Check" : "Copy"}
                  className="mt-1.5"
                  onClick={() => {
                    void navigator.clipboard?.writeText(ADMIN_NOTE).then(
                      () => setCopied(true),
                      () => setCopied(false),
                    );
                  }}
                >
                  {copied ? "Copied" : "Copy note for your administrator"}
                </Button>
              </div>
            )}
          </div>
        ))}
        <div>
          <p className="mb-0.5 font-medium text-foreground">{SYNC_TITLE}</p>
          <ul className="list-disc space-y-0.5 pl-4">
            {SYNC_NOTES.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
        <div>
          <p className="mb-0.5 font-medium text-foreground">{ALSO_SYNC_TITLE}</p>
          <ol className="list-decimal space-y-0.5 pl-4">
            {ALSO_SYNC_STEPS.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ol>
        </div>
        <p className="text-xs">{FULL_GUIDE_LINE}</p>
      </div>
    </CollapsibleSection>
  );
}

// ── The buttons ─────────────────────────────────────────────────────────────

export function ConnectButtons({
  providers,
  connecting,
  onConnect,
}: {
  providers: Provider[];
  connecting: Provider | null;
  onConnect: (p: Provider) => void;
}) {
  if (providers.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {providers.map((p) => (
        <Button
          key={p}
          type="button"
          variant="secondary"
          size="sm"
          icon="Calendar"
          loading={connecting === p}
          disabled={connecting !== null}
          onClick={() => onConnect(p)}
        >
          {CONNECT_LABEL[p]}
        </Button>
      ))}
    </div>
  );
}

// ── The pure face of the section ────────────────────────────────────────────

export interface SectionViewProps {
  list: ConnectionsList | null | undefined;
  /** What the redirect back said, or null. */
  notice: ReturnNotice | null;
  /** A failed Connect press, as a sentence. */
  connectError: string | null;
  connecting: Provider | null;
  /** The id of the row that syncs now. */
  syncingId: string | null;
  /** The line under each row after a Sync now. */
  syncLines: Record<string, string>;
  /** The id of the row whose switch saves now. */
  pushingId?: string | null;
  /** The note or failure line under each row after the switch moved. */
  pushLines?: Record<string, string>;
  /** The member moved the switch of a row. */
  onTogglePush?: (row: CalendarConnection, next: boolean) => void;
  /** CE-10e: tick or untick one calendar. Absent: the tick list is read only. */
  onToggleCalendar?: (row: CalendarConnection, calendarId: string, on: boolean) => void;
  tickingId?: string | null;
  tickLines?: Record<string, string>;
  now: number;
  /** `loginHint` is the address of the account of a Reconnect press (CE-10i-3). */
  onConnect: (p: Provider, loginHint?: string) => void;
  onSync: (row: CalendarConnection) => void;
  onAskDisconnect: (row: CalendarConnection) => void;
  onDismissNotice: () => void;
  /** Open the How to connect guide expanded. */
  guideOpen?: boolean;
}

function Banner({ tone, children, onDismiss }: { tone: "success" | "error" | "warning"; children: React.ReactNode; onDismiss: () => void }) {
  const cls =
    tone === "success"
      ? "border-success/30 bg-success/10 text-success"
      : tone === "warning"
        ? "border-warning/30 bg-warning/10 text-warning"
        : "border-destructive/30 bg-destructive/10 text-destructive";
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`mb-2 flex items-start gap-2 rounded-md border px-2 py-1.5 text-xs ${cls}`}>
      <span className="min-w-0 flex-1">{children}</span>
      <Button type="button" variant="text" size="icon-xs" radius="keep" layout="" aria-label="Dismiss" icon="X" onClick={onDismiss} />
    </div>
  );
}

/**
 * CE-10f: the admin consent block under an `admin_consent` notice. Pure, so a render test can
 * drive it. `link` is undefined while it loads, and null when the deployment has no Microsoft
 * app or the read failed. The client id comes from the gateway (`GET /email/oauth/microsoft/app`),
 * never from a constant here.
 */
export function AdminConsentView({ link }: { link: string | null | undefined }) {
  const [copied, setCopied] = useState<"idle" | "done" | "failed">("idle");
  const note = adminConsentNote(link ?? null, ADMIN_NOTE);
  return (
    <div aria-label="Admin approval" className="mb-2 rounded-md border border-border bg-background/60 p-2 text-xs leading-snug">
      <p className="font-medium text-foreground">For your IT admin</p>
      {link === undefined ? (
        <p className="mt-1 text-muted-foreground">Getting the approval link…</p>
      ) : link ? (
        <p className="mt-1 text-muted-foreground">
          The admin opens the{" "}
          <a href={link} target="_blank" rel="noreferrer" className="font-medium text-primary hover:opacity-80">
            admin consent link
          </a>{" "}
          and presses Accept. The note holds the link.
        </p>
      ) : (
        <p className="mt-1 text-muted-foreground">{productName()} could not load the approval link. The note names the steps in the admin center.</p>
      )}
      <Button
        type="button"
        variant="secondary"
        size="sm"
        icon={copied === "done" ? "Check" : "Copy"}
        className="mt-1.5"
        disabled={link === undefined}
        onClick={() => {
          const write = navigator.clipboard?.writeText(note) ?? Promise.reject(new Error("no clipboard"));
          void write.then(
            () => setCopied("done"),
            () => setCopied("failed"),
          );
        }}
      >
        {copied === "done" ? "Copied" : "Copy note for my admin"}
      </Button>
      {copied === "failed" && (
        <div role="alert" className="mt-1.5">
          <p className="text-destructive">The browser did not allow the copy. Select the note below and copy it.</p>
          <textarea readOnly value={note} rows={6} aria-label="Note for my admin" className="mt-1 w-full rounded border border-border bg-background p-1.5 text-xs text-foreground" />
        </div>
      )}
    </div>
  );
}

/** Reads the public client id of the Microsoft app once, then draws `AdminConsentView`. */
function AdminConsent() {
  const [link, setLink] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    void getMailAppInfo("microsoft").then((app) => {
      if (live) setLink(app ? adminConsentUrl(app) : null);
    });
    return () => {
      live = false;
    };
  }, []);
  return <AdminConsentView link={link} />;
}

/** The props of one account card. 5925 (several accounts of one provider) draws one card per row. */
export interface AccountCardProps {
  row: CalendarConnection;
  now: number;
  syncing: boolean;
  connecting: Provider | null;
  line: string | undefined;
  pushing: boolean;
  pushLine: string | undefined;
  onTogglePush: ((row: CalendarConnection, next: boolean) => void) | undefined;
  onToggleCalendar: ((row: CalendarConnection, calendarId: string, on: boolean) => void) | undefined;
  ticking: boolean;
  tickLine: string | undefined;
  /** The one success line, drawn when this account was just connected. */
  justConnected: boolean;
  /** This row is the one that connects now. Two rows may share a provider. */
  reconnecting: boolean;
  onReconnect: () => void;
  onSync: (row: CalendarConnection) => void;
  onAskDisconnect: (row: CalendarConnection) => void;
}

/** One account: mark, address, one status line, a "…" menu, the task switch and the calendar fold. */
export function AccountCard({
  row,
  now,
  syncing,
  connecting,
  line,
  pushing,
  pushLine,
  onTogglePush,
  onToggleCalendar,
  ticking,
  tickLine,
  justConnected,
  reconnecting,
  onReconnect,
  onSync,
  onAskDisconnect,
}: AccountCardProps) {
  const state = rowState(row);
  const failing = hasSyncError(row);
  const warn = state === "needs_reconnect" || failing;
  const menu =
    state === "needs_reconnect"
      ? [
          { label: "Reconnect", icon: "RefreshCw", onSelect: onReconnect },
          { label: "Disconnect", icon: "Unplug", danger: true, onSelect: () => onAskDisconnect(row) },
        ]
      : [
          { label: syncing ? "Syncing…" : "Sync now", icon: "RefreshCw", onSelect: () => onSync(row) },
          { label: "Disconnect", icon: "Unplug", danger: true, onSelect: () => onAskDisconnect(row) },
        ];
  // The name of the calendar the member unticked here. Its note shows for that one only.
  const [unticked, setUnticked] = useState<string | null>(null);
  const tick = (calendarId: string, on: boolean) => {
    const cal = row.calendars.find((c) => c.id === calendarId);
    setUnticked(on ? null : cal?.name ?? null);
    onToggleCalendar?.(row, calendarId, on);
  };
  return (
    <li aria-label={row.account_email} className="mb-3 rounded-lg border border-border bg-background/60 p-3">
      <div className="flex items-start gap-3">
        <ProviderMark provider={row.provider} />
        <div className="min-w-0 flex-1">
          <p className="break-words text-sm font-medium text-foreground">{row.account_email}</p>
          <p className={`break-words text-xs ${warn ? "text-warning" : "text-muted-foreground"}`}>
            {accountStatusLine(row, now)}
          </p>
        </div>
        {state === "needs_reconnect" && (
          <Button
            type="button"
            variant="primary"
            size="sm"
            loading={reconnecting}
            disabled={connecting !== null}
            onClick={onReconnect}
          >
            Reconnect
          </Button>
        )}
        <CardMenu name={row.account_email} items={menu} busy={syncing} />
      </div>
      {justConnected && (
        <p role="status" className="mt-2 text-xs text-success">
          {CONNECTED_LINE}
        </p>
      )}
      {state !== "needs_reconnect" && onTogglePush && (
        <div className="mt-3 flex items-center gap-2 text-sm text-foreground">
          <Switch
            checked={row.push_tasks}
            disabled={pushing}
            label={pushSwitchLabel(row.provider)}
            onChange={(next) => onTogglePush(row, next)}
          />
          <span className="min-w-0 break-words">{pushSwitchLabel(row.provider)}</span>
        </div>
      )}
      {state !== "needs_reconnect" && row.calendars.length > 1 && (
        <CollapsibleSection label={chooseCalendarsLabel(row)} keepMounted className="mt-2 [&_h3]:text-xs">
          <ul className="space-y-1 text-sm">
            {row.calendars.map((cal) => {
              const boxId = `cal-${row.id}-${cal.id}`;
              return (
                <li key={cal.id} className="flex min-w-0 items-center gap-2">
                  <Checkbox
                    id={boxId}
                    size="sm"
                    checked={cal.on}
                    disabled={ticking || !onToggleCalendar}
                    onChange={(e) => tick(cal.id, e.currentTarget.checked)}
                  />
                  <label htmlFor={boxId} className="min-w-0 truncate text-foreground" title={cal.name}>
                    {cal.name}
                  </label>
                  {cal.primary && <span className="shrink-0 text-xs text-muted-foreground">Main</span>}
                </li>
              );
            })}
          </ul>
          {unticked && !tickLine && row.calendars.some((c) => c.name === unticked && !c.on) && (
            <p className="mt-1 text-xs text-muted-foreground">{calendarOffNote(unticked)}</p>
          )}
        </CollapsibleSection>
      )}
      {[line, pushLine, tickLine].map(
        (l, i) =>
          l && (
            <p key={i} role="status" className="mt-2 text-xs text-muted-foreground">
              {l}
            </p>
          ),
      )}
    </li>
  );
}

/** "Add a calendar": one button, with a menu of the providers that take one more account. The menu cuts a long label. */
export function AddCalendarMenu({
  choices,
  connecting,
  onConnect,
}: {
  choices: { provider: Provider; label: string }[];
  connecting: Provider | null;
  onConnect: (p: Provider) => void;
}) {
  if (choices.length === 0) return null;
  return (
    <CardMenu
      name="Add a calendar"
      label="Add a calendar"
      busy={connecting !== null}
      items={choices.map((c) => ({ label: c.label, icon: "Calendar", onSelect: () => onConnect(c.provider) }))}
    />
  );
}

export function ConnectedCalendarsView(p: SectionViewProps) {
  // The id of the last row that the member pressed Reconnect on.
  const [pressedId, setPressedId] = useState<string | null>(null);
  if (!isEnabled(p.list)) return null;
  const list = p.list;
  const offer = connectable(list);
  const err = p.notice?.kind === "error" ? errorCopy(p.notice.code, p.notice.provider) : null;
  // One success line, in the card of the account. The result card (IN-9d) and a banner would say it again.
  const connectedProvider = p.notice?.kind === "connected" ? p.notice.provider : null;
  const card = calendarResultCard(p.notice);
  // The return names a provider and no account. With two rows the line goes above the list.
  const ofProvider = list.connections.filter((r) => r.provider === connectedProvider);
  const cardRow = !card && ofProvider.length === 1 && rowState(ofProvider[0]) === "connected" ? ofProvider[0] : undefined;
  const still = stillReconnectLine(list, p.notice);
  return (
    <section aria-label="Connected calendars">
      {card ? (
        // IN-9d: with the flag on, the result card IS the one success message. Not a modal.
        // A calendar row has a built-in app, so the card has no next step.
        <ConnectResultCardView card={card} onNext={() => undefined} onDismiss={p.onDismissNotice} className="mb-3" />
      ) : connectedProvider && !cardRow ? (
        <p role="status" className="mb-3 text-xs text-success">
          {CONNECTED_LINE}
        </p>
      ) : null}
      {still && (
        <Banner tone="warning" onDismiss={p.onDismissNotice}>
          {still}
        </Banner>
      )}
      {err && (
        <Banner tone="error" onDismiss={p.onDismissNotice}>
          {err.text}
        </Banner>
      )}
      {showsAdminConsent(p.notice) && <AdminConsent />}
      {p.connectError && (
        <p role="alert" className="mb-2 text-xs text-destructive">
          {p.connectError}
        </p>
      )}
      {list.connections.length > 0 && (
        <ul>
          {list.connections.map((row) => (
            <AccountCard
              key={row.id}
              row={row}
              now={p.now}
              syncing={p.syncingId === row.id}
              connecting={p.connecting}
              line={p.syncLines[row.id]}
              pushing={p.pushingId === row.id}
              pushLine={p.pushLines?.[row.id]}
              onTogglePush={p.onTogglePush}
              onToggleCalendar={p.onToggleCalendar}
              ticking={p.tickingId === row.id}
              tickLine={p.tickLines?.[row.id]}
              justConnected={cardRow?.id === row.id}
              reconnecting={pressedId === row.id && p.connecting === row.provider}
              onReconnect={() => {
                setPressedId(row.id);
                p.onConnect(row.provider, reconnectHint(list, row));
              }}
              onSync={p.onSync}
              onAskDisconnect={p.onAskDisconnect}
            />
          ))}
        </ul>
      )}
      {list.connections.length === 0 && offer.length > 0 && (
        <p className="mb-3 text-sm text-muted-foreground">
          Bring your Google or Outlook events into Calendar.
        </p>
      )}
      <AlsoSyncCalendar quiet className="mb-3" />
      <div className="mb-3">
        <AddCalendarMenu
          choices={addable(list)}
          connecting={p.connecting}
          onConnect={(pr) => p.onConnect(pr)}
        />
      </div>
      <HowToConnectPanel defaultOpen={p.guideOpen} />
    </section>
  );
}

// ── The shared wiring ───────────────────────────────────────────────────────

/** Draw a switch value now: write it to the cached list. The refresh after the write replaces it. */
function setPushLocal(id: string, value: boolean): void {
  const cur = peek<ConnectionsList | null>(CONNECTIONS_KEY)?.data;
  if (!cur) return;
  put(CONNECTIONS_KEY, {
    ...cur,
    connections: cur.connections.map((r) => (r.id === id ? { ...r, push_tasks: value } : r)),
  });
}

function setTickLocal(id: string, calendarId: string, on: boolean): void {
  const cur = peek<ConnectionsList | null>(CONNECTIONS_KEY)?.data;
  if (!cur) return;
  put(CONNECTIONS_KEY, {
    ...cur,
    connections: cur.connections.map((r) =>
      r.id === id ? { ...r, calendars: r.calendars.map((c) => (c.id === calendarId ? { ...c, on } : c)) } : r,
    ),
  });
}

/** The "Connected calendars" section of the settings sheet. */
export function ConnectedCalendarsSection({
  notice,
  onDismissNotice,
  guideOpen = false,
}: {
  notice: ReturnNotice | null;
  onDismissNotice: () => void;
  guideOpen?: boolean;
}) {
  const res = useCalendarConnections();
  const { connecting, error, connect } = useConnect();
  const toast = useToast();
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [syncLines, setSyncLines] = useState<Record<string, string>>({});
  const [pushingId, setPushingId] = useState<string | null>(null);
  const [pushLines, setPushLines] = useState<Record<string, string>>({});
  const pushInFlight = useRef(false);
  const [tickingId, setTickingId] = useState<string | null>(null);
  const tickInFlight = useRef(false);
  const [tickLines, setTickLines] = useState<Record<string, string>>({});
  const [asking, setAsking] = useState<CalendarConnection | null>(null);
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    // The "Last sync" line ages while the sheet stays open.
    const t = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(t);
  }, []);

  async function sync(row: CalendarConnection) {
    if (syncingId === row.id) return;
    setSyncingId(row.id);
    const r = await syncNow(row.id);
    setSyncLines((m) => ({ ...m, [row.id]: r.kind === "ok" ? syncResultLine(r.result) : r.message }));
    setSyncingId(null);
    setNow(Date.now());
    refreshConnections();
  }

  async function togglePush(row: CalendarConnection, next: boolean) {
    // One request at a time, as the Connect press does.
    if (pushInFlight.current) return;
    pushInFlight.current = true;
    setPushingId(row.id);
    setPushLines((m) => {
      const { [row.id]: _gone, ...rest } = m;
      return rest;
    });
    // Optimistic: draw the new value now, roll back when the request fails.
    setPushLocal(row.id, next);
    const r = await setPushTasks(row.id, next);
    if (r.kind === "ok") {
      if (!next) setPushLines((m) => ({ ...m, [row.id]: r.note ?? PUSH_OFF_NOTE }));
    } else {
      setPushLocal(row.id, !next);
      setPushLines((m) => ({ ...m, [row.id]: r.message }));
    }
    setPushingId(null);
    pushInFlight.current = false;
    refreshConnections();
  }

  async function toggleCalendar(row: CalendarConnection, calendarId: string, on: boolean) {
    // One request at a time. A ref, so two clicks in one render cannot both send.
    if (tickInFlight.current) return;
    tickInFlight.current = true;
    setTickingId(row.id);
    setTickLines((m) => {
      const { [row.id]: _gone, ...rest } = m;
      return rest;
    });
    setTickLocal(row.id, calendarId, on);
    const r = await setCalendarTick(row.id, calendarId, on);
    if (r.kind !== "ok") {
      setTickLocal(row.id, calendarId, !on);
      setTickLines((m) => ({ ...m, [row.id]: r.message }));
    }
    setTickingId(null);
    tickInFlight.current = false;
    refreshConnections();
  }

  async function confirmDisconnect() {
    if (!asking) return;
    const row = asking;
    setBusy(true);
    const r = await disconnect(row.id);
    setBusy(false);
    setAsking(null);
    if (r.kind === "ok") {
      // The "is connected" banner would contradict the toast.
      onDismissNotice();
      toast.show({ key: "calendar-disconnect", variant: "success", title: `${row.account_email || PROVIDER_NAME[row.provider]} is disconnected.` });
    } else {
      toast.show({ key: "calendar-disconnect", variant: "error", title: r.message });
    }
    refreshConnections();
  }

  const copy = asking ? disconnectCopy(asking.provider, asking.account_email) : null;
  return (
    <>
      <ConnectedCalendarsView
        list={res.data}
        notice={notice}
        connectError={error}
        connecting={connecting}
        syncingId={syncingId}
        syncLines={syncLines}
        pushingId={pushingId}
        pushLines={pushLines}
        onTogglePush={(row, next) => void togglePush(row, next)}
        onToggleCalendar={(row, calendarId, on) => void toggleCalendar(row, calendarId, on)}
        tickingId={tickingId}
        tickLines={tickLines}
        now={now}
        onConnect={(p, hint) => void connect(p, hint)}
        onSync={(row) => void sync(row)}
        onAskDisconnect={setAsking}
        onDismissNotice={onDismissNotice}
        guideOpen={guideOpen}
      />
      <ConfirmDialog
        open={asking !== null}
        title={copy?.title ?? "Disconnect?"}
        body={copy?.body ?? ""}
        confirmLabel="Disconnect"
        confirmVariant="destructive"
        busy={busy}
        onConfirm={() => void confirmDisconnect()}
        onCancel={() => setAsking(null)}
      />
    </>
  );
}

/**
 * The offer on the Calendar page: the same buttons, only when enabled and nothing is connected.
 * A provider with a mailbox offer shows the offer (CE-10d) and not the generic prompt.
 */
export function CalendarConnectPrompt({ onOpenGuide }: { onOpenGuide?: () => void }) {
  const res = useCalendarConnections();
  const { connecting, error, connect } = useConnect();
  if (!showsPrompt(res.data)) return null;
  const offered = new Set(visibleOffers(res.data).map((o) => o.provider));
  const generic = connectable(res.data).filter((p) => !offered.has(p));
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-3 py-2 text-xs text-muted-foreground">
      <AlsoSyncCalendar className="basis-full" />
      {generic.length > 0 && (
        <>
          <span className="min-w-0 flex-1 basis-48">
            {offered.size > 0
              ? `Bring your ${generic.map((p) => PROVIDER_NAME[p]).join(" or ")} events into Calendar.`
              : "Bring your Google or Outlook events into Calendar."}
          </span>
          <ConnectButtons providers={generic} connecting={connecting} onConnect={(p) => void connect(p)} />
        </>
      )}
      {onOpenGuide && (
        <Button type="button" variant="text" size="sm" onClick={onOpenGuide}>
          How to connect
        </Button>
      )}
      {error && (
        <p role="alert" className="basis-full text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

/**
 * Read the return of the consent once: `?calendar_connected=` or `?calendar_error=`, and
 * `?settings=1` from the Integrations console. Hand the notice to the page, open the settings
 * sheet, refresh the list, and clean the address. Anybody can craft the link, so the notice is
 * only words. It starts no act.
 */
export function CalendarConnectReturn({
  onNotice,
  onOpenSettings,
}: {
  onNotice: (n: ReturnNotice) => void;
  onOpenSettings: () => void;
}) {
  const params = useSearchParams();
  const pathname = usePathname();
  const router = useRouter();
  const done = useRef(false);
  useEffect(() => {
    if (done.current) return;
    const notice = returnNotice(params, params.get("calendar_error") !== null ? recallStarted() : null);
    const settings = wantsSettings(params);
    if (!notice && !settings) return;
    done.current = true;
    if (notice) onNotice(notice);
    onOpenSettings();
    refreshConnections();
    router.replace(cleanedHref(pathname || "/calendar", params), { scroll: false });
  }, [params, pathname, router, onNotice, onOpenSettings]);
  return null;
}
