"use client";

/**
 * Projects · Who answers for me — the side panel (SW-121b, task 5038).
 *
 * Reading this as: one docked panel of "Questions for me" with two lists and one
 * add form. The giver adds a stand-in, sees the row and removes it. The panel
 * decides nothing. The routes decide who may stand in, the cap and the ends
 * (`answer_stand_ins.py`), and `lib/answerStandIns.ts` holds the words.
 *
 * ⚠️ **Only the confirm writes.** "Add" opens `ConfirmDialog`, and the dialog's
 * confirm sends the POST. No line here says that a person was told: the bell of
 * a create and a revoke is not built (task 5456).
 */
import { useCallback, useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { Skeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { LAYER_CLASS } from "@/lib/layers";
import { useViewMode } from "@/components/ViewModeProvider";
import { assistantCovers, assistantRoom, useAssistant, useViewportWidth } from "@/lib/shell/assistant";

import {
  STAND_INS_COPY as C,
  type StandInRow,
  type StandInVia,
  type StandInsPage,
  addFailure,
  confirmBody,
  endLine,
  roleLine,
  sinceLine,
  standInsApi,
  untilToIso,
} from "../lib/answerStandIns";

export interface StandInsPanelProps {
  page: StandInsPage | null;
  /** One line when the read failed. The panel then draws it with Retry, never an empty list. */
  error: string | null;
  /** `card` when the card action opened the panel. The POST sends it as `via`. */
  via: StandInVia;
  /** True: a column beside the list. False: it stands over the page. */
  docked: boolean;
  /** The count of asks to open. 0 means a link opened the panel, with no press. */
  asks: number;
  onReload: () => void;
  onClose: () => void;
}

function StandInRecord({
  record,
  action,
  busy,
  onAct,
  failed,
}: {
  record: StandInRow;
  action: string;
  busy: boolean;
  onAct: () => void;
  failed: string | null;
}) {
  const role = roleLine(record);
  return (
    <li className="space-y-0.5 py-1" data-stand-in-row={record.id}>
      <div className="flex items-center gap-2">
        {/* Text, not a `RailRow`: a record opens nothing, so it is no button. */}
        <p className="min-w-0 flex-1 truncate px-2 text-sm text-foreground" title={record.display_name}>
          {record.display_name}
        </p>
        <Button size="sm" variant="secondary" disabled={busy} data-stand-in-act="" onClick={onAct}>
          {action}
        </Button>
      </div>
      <p className="px-2 text-xs text-muted-foreground" data-stand-in-meta="">
        {sinceLine(record.created_at)} · {endLine(record.expires_at)}
      </p>
      {role ? (
        <p className="px-2 text-xs text-muted-foreground" data-stand-in-role="">
          {role}
        </p>
      ) : null}
      {failed ? (
        <p role="alert" className="px-2 text-xs text-destructive">
          {failed}
        </p>
      ) : null}
    </li>
  );
}

export function StandInsPanel({
  page,
  error,
  via,
  docked,
  asks,
  onReload,
  onClose,
}: StandInsPanelProps) {
  // Over the page, the panel stops where a dock beside the page starts.
  const { isMobile } = useViewMode();
  const assistant = useAssistant();
  const room = assistantRoom(assistant, useViewportWidth(), isMobile);
  // Hidden, not unmounted, so the member's pick stays for the way back.
  const covered = !isMobile && assistantCovers(assistant);
  const toast = useToast();
  const [pick, setPick] = useState<SearchHit | null>(null);
  const [day, setDay] = useState("");
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [addError, setAddError] = useState<string | null>(null);
  const [endError, setEndError] = useState<Record<string, string>>({});

  // The panel takes the keyboard at each ask to open it, and gives it back to
  // the control that asked last.
  const rootRef = useRef<HTMLElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const active = document.activeElement as HTMLElement | null;
    if (active && active !== document.body && !rootRef.current?.contains(active)) openerRef.current = active;
    // A link opens the panel with no press, so it draws no focus ring.
    rootRef.current?.focus({ focusVisible: asks > 0 ? undefined : false } as FocusOptions);
  }, [asks]);
  useEffect(
    () => () => {
      if (openerRef.current?.isConnected) openerRef.current.focus();
    },
    [],
  );

  // A write disables or removes the button that held the focus. The panel
  // takes it back, so Escape still closes it.
  useEffect(() => {
    if (busy === null && !asking && document.activeElement === document.body) rootRef.current?.focus();
  }, [busy, asking, page]);

  const search = useCallback(async (q: string) => {
    const all = await standInsApi.candidates();
    const needle = q.trim().toLowerCase();
    return needle ? all.filter((h) => `${h.name} ${h.id}`.toLowerCase().includes(needle)) : all;
  }, []);

  const today = new Date();
  const min = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;

  function ask() {
    setAddError(null);
    if (!pick) return;
    // The route answers 200 for an active pair and writes nothing.
    if (page?.mine.some((r) => r.stand_in.toLowerCase() === pick.id.toLowerCase())) {
      setAddError(C.already);
      return;
    }
    if (day && (day < min || untilToIso(day) === null)) {
      setAddError(C.pastDay);
      return;
    }
    setAsking(true);
  }

  async function confirm() {
    if (!pick) return;
    setBusy("add");
    try {
      await standInsApi.add(pick.id, day, via);
      setAsking(false);
      setPick(null);
      setDay("");
      toast.show({ key: "stand-in-added", variant: "success", title: C.added });
      onReload();
    } catch (err) {
      setAsking(false);
      setAddError(addFailure(err));
    } finally {
      setBusy(null);
    }
  }

  async function end(record: StandInRow, done: string) {
    setBusy(record.id);
    setEndError((e) => ({ ...e, [record.id]: "" }));
    try {
      await standInsApi.remove(record.id);
      toast.show({ key: `stand-in-ended:${record.id}`, variant: "success", title: done });
      onReload();
    } catch {
      setEndError((e) => ({ ...e, [record.id]: C.endFailed }));
    } finally {
      setBusy(null);
    }
  }

  const empty = page !== null && page.mine.length === 0;

  return (
    <aside
      aria-label={C.title}
      data-stand-ins-panel=""
      ref={rootRef}
      tabIndex={-1}
      // Scoped to the panel. The picker and the dialog take their own Escape
      // first. The event stops here: a host card closes its list on Escape.
      onKeyDown={(e) => {
        // The dialog is a child in the React tree. It owns its own Escape.
        if (e.key !== "Escape" || asking) return;
        e.stopPropagation();
        if (!e.defaultPrevented) onClose();
      }}
      className={`${covered ? "hidden" : "flex"} min-h-0 flex-col border-l border-border bg-card outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring ${
        docked
          ? "h-full w-full max-w-sm min-w-0 shrink-0 overflow-hidden"
          : `fixed inset-0 ${LAYER_CLASS.peekStrip} pb-[var(--phone-bar-h)] sm:left-auto sm:w-96 sm:pb-0 sm:shadow-lg`
      }`}
      style={docked || !room ? undefined : { right: room, maxWidth: `calc(100vw - ${room}px)` }}
    >
      <div className="flex items-center gap-2 border-b border-border px-3 py-2">
        <h3 className="min-w-0 flex-1 truncate text-sm font-medium text-foreground">{C.title}</h3>
        <Button variant="ghost" size="icon" icon="X" aria-label={C.close} onClick={onClose} />
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-auto px-3 py-3">
        {error ? (
          <div className="flex flex-wrap items-center gap-2" data-stand-ins-error="">
            <p role="alert" className="text-xs text-destructive">
              {error}
            </p>
            <Button size="sm" variant="secondary" icon="RefreshCw" onClick={onReload}>
              Retry
            </Button>
          </div>
        ) : null}

        {page === null && !error ? (
          <div className="space-y-2" aria-label={C.loading}>
            <Skeleton className="h-4 w-40" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </div>
        ) : null}

        {page ? (
          <>
            <section aria-label={C.theirs} className="space-y-1">
              <h4 className="text-xs font-medium text-muted-foreground">{C.theirs}</h4>
              {empty ? (
                <p className="text-xs text-muted-foreground" data-stand-ins-empty="">
                  {C.empty}
                </p>
              ) : null}
              <ul>
                {page.mine.map((r) => (
                  <StandInRecord
                    key={r.id}
                    record={r}
                    action={C.remove}
                    busy={busy !== null}
                    failed={endError[r.id] || null}
                    onAct={() => void end(r, C.removed)}
                  />
                ))}
              </ul>
            </section>

            <section aria-label={C.addLabel} className="space-y-2" data-stand-in-add="">
              <SearchPicker
                label={C.addLabel}
                aria-label={C.addLabel}
                placeholder={C.pickerPlaceholder}
                search={search}
                searchEmpty
                value={pick}
                onChange={(next) => {
                  setPick(next);
                  setAddError(null);
                }}
                clearable
                icon="User"
                invalid={addError !== null}
                disabled={busy !== null}
              />
              <label className="block text-xs text-muted-foreground">
                {C.until}
                <Input
                  type="date"
                  className="mt-1"
                  value={day}
                  min={min}
                  disabled={busy !== null}
                  onChange={(e) => {
                    setDay(e.target.value);
                    setAddError(null);
                  }}
                />
              </label>
              {addError ? (
                <p role="alert" className="text-xs text-destructive" data-stand-in-add-error="">
                  {addError}
                </p>
              ) : null}
              <Button size="sm" icon="UserPlus" disabled={!pick || busy !== null} onClick={ask}>
                {C.add}
              </Button>
            </section>

            {page.for_others.length > 0 ? (
              <section aria-label={C.yours} className="space-y-1">
                <h4 className="text-xs font-medium text-muted-foreground">{C.yours}</h4>
                <ul>
                  {page.for_others.map((r) => (
                    <StandInRecord
                      key={r.id}
                      record={r}
                      action={C.stop}
                      busy={busy !== null}
                      failed={endError[r.id] || null}
                      onAct={() => void end(r, C.stopped)}
                    />
                  ))}
                </ul>
              </section>
            ) : null}
          </>
        ) : null}
      </div>

      <ConfirmDialog
        open={asking}
        title={C.confirmTitle}
        subject={pick?.name ?? null}
        body={confirmBody(pick?.name ?? "")}
        confirmLabel={C.confirmLabel}
        confirmVariant="primary"
        icon="UserPlus"
        busy={busy === "add"}
        onConfirm={() => void confirm()}
        onCancel={() => setAsking(false)}
      />
    </aside>
  );
}
