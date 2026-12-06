"use client";

/**
 * "Import older mail": the ONE dialog of both doors (task 5225, and WS-17
 * HIST-3, task 5264, §14.4.5b of `project-docs/specs/email_app_master_plan.md`).
 *
 * Two forms, one component:
 *
 * - **The history form** (HIST-3). It shows when the extend act of HIST-2 is
 *   on for the mailbox (`useMailHistory`). It offers 3, 6, 12 and 24 months
 *   or a date, each with its estimate. Confirm sends
 *   `POST .../import/extend`. The mailbox menu of the left rail and the
 *   section "What your AI can read" in AI settings both open it.
 * - **The IMAP form** (task 5225). While the extend act is off, an IMAP
 *   mailbox keeps the range step of the connect flow (`ImportRangeStep`),
 *   with 1 to 6 months, and the PATCH of `import_months`.
 *
 * `lib/mailHistory.ts` decides each word and each state of the history form.
 * The choices are a radio group of `Button`s, the pattern of
 * `ImportRangeStep` and `RemoveOlderMailDialog`.
 */

import { useEffect, useId, useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { fetchImportEstimate } from "../lib/api";
import {
  IMPORT_OLDER_CHOICES,
  IMPORT_OLDER_DEFAULT_MONTHS,
  IMPORT_OLDER_LABEL,
  importOlderCopy,
} from "../lib/connect";
import {
  ESTIMATE_TIMEOUT_MS,
  MAIL_HISTORY_COPY,
  currentStart,
  dateRange,
  estimateReady,
  extendBody,
  firstOpenChoice,
  historyChoices,
  historyLine,
  isoDay,
  limitWords,
  type EstimateRead,
  type HistoryChoiceKey,
  type HistoryStats,
} from "../lib/mailHistory";
import type { EmailAccount } from "../lib/types";
import { ImportRangeStep } from "./ImportRangeStep";

/** The history form of the dialog. Absent keeps the IMAP form. */
export interface MailHistoryDoor {
  /** The stored count of the mailbox, for the line and the size estimate. */
  stats: HistoryStats | null;
  /** Sends the extend. Resolves to null, or to the reason of a refusal. */
  onExtend: (id: string, body: { months: number } | { since: string }) => Promise<string | null>;
  /** Opens Process past emails for this mailbox. */
  onProcessPast: (account: EmailAccount) => void;
}

interface ImportOlderMailProps {
  /** The mailbox. `null` closes the dialog. */
  account: EmailAccount | null;
  /** The IMAP form: starts the import and resolves to null, or to a reason. */
  onImport: (id: string, months: number) => Promise<string | null>;
  onClose: () => void;
  /** The history form, when the extend act is on for the mailbox. */
  history?: MailHistoryDoor | null;
}

export function ImportOlderMailDialog({ account, onImport, onClose, history = null }: ImportOlderMailProps) {
  if (!account) return null;
  // Keyed on the id: another mailbox mounts a fresh form.
  if (history) {
    return <MailHistoryForm key={account.id} account={account} history={history} onClose={onClose} />;
  }
  return <ImportOlderMailForm key={account.id} account={account} onImport={onImport} onClose={onClose} />;
}

function ImportOlderMailForm({
  account,
  onImport,
  onClose,
}: Omit<ImportOlderMailProps, "history"> & { account: EmailAccount }) {
  const [months, setMonths] = useState(IMPORT_OLDER_DEFAULT_MONTHS);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const start = async () => {
    if (busy) return;
    setBusy(true);
    setFailure(null);
    const refused = await onImport(account.id, months);
    setBusy(false);
    if (refused) setFailure(refused);
    else onClose();
  };

  return (
    <Modal
      open
      onClose={() => (busy ? undefined : onClose())}
      title={IMPORT_OLDER_LABEL}
      description={account.emailAddress}
      icon="Mail"
      size="sm"
    >
      <div className="space-y-3 p-4">
        <ImportRangeStep
          provider="imap"
          months={months}
          onChange={setMonths}
          onBack={onClose}
          onContinue={() => void start()}
          copy={importOlderCopy()}
          choices={IMPORT_OLDER_CHOICES}
          busy={busy}
        />
        {failure ? (
          <p role="alert" className="text-xs text-destructive">
            {failure}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}

/** Reads the estimate once, with a client timeout. */
function useEstimate(accountId: string, since: string): EstimateRead {
  const [read, setRead] = useState<EstimateRead>({ kind: "loading" });
  useEffect(() => {
    const ctrl = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      ctrl.abort();
    }, ESTIMATE_TIMEOUT_MS);
    fetchImportEstimate(accountId, since, ctrl.signal)
      .then((answer) => setRead(answer ? estimateReady(answer) : { kind: "none" }))
      .catch(() => {
        if (timedOut) setRead({ kind: "timeout" });
        else if (!ctrl.signal.aborted) setRead({ kind: "failed" });
      })
      .finally(() => clearTimeout(timer));
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [accountId, since]);
  return read;
}

function MailHistoryForm({
  account,
  history,
  onClose,
}: {
  account: EmailAccount;
  history: MailHistoryDoor;
  onClose: () => void;
}) {
  // One "now" for the life of the dialog, so the choices do not move.
  const [now] = useState(() => new Date());
  const read = useEstimate(account.id, isoDay(currentStart(account, now)));
  const [choice, setChoice] = useState<HistoryChoiceKey | null>(null);
  const [date, setDate] = useState("");
  const [dateCount, setDateCount] = useState<{ date: string; count: number | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const titleId = useId();
  const dateId = useId();

  const range = dateRange(account, read, now);
  const dateValid = extendBody("date", date, range) !== null;

  // The count of a date that the member picked: one more estimate, with the
  // date as its custom choice. Only while the first estimate answered.
  useEffect(() => {
    if (read.kind !== "ready" || !dateValid) return;
    let cancelled = false;
    fetchImportEstimate(account.id, date)
      .then((answer) => {
        if (cancelled) return;
        const custom = answer?.choices.find((c) => c.months === null);
        setDateCount({ date, count: custom?.messages ?? null });
      })
      .catch(() => {
        if (!cancelled) setDateCount({ date, count: null });
      });
    return () => {
      cancelled = true;
    };
  }, [account.id, date, dateValid, read.kind]);

  const views = useMemo(
    () =>
      historyChoices(account, read, history.stats, now, {
        date,
        dateCount: dateCount && dateCount.date === date ? dateCount.count : undefined,
      }),
    [account, read, history.stats, now, date, dateCount],
  );
  const picked = choice ?? firstOpenChoice(views);
  const body = extendBody(picked, date, range);
  const pickedView = views.find((v) => v.key === picked) ?? null;

  const confirm = async () => {
    if (busy || !body) return;
    setBusy(true);
    setFailure(null);
    const refused = await history.onExtend(account.id, body);
    setBusy(false);
    if (refused) setFailure(refused);
    else onClose();
  };

  return (
    <Modal
      open
      onClose={() => (busy ? undefined : onClose())}
      title={MAIL_HISTORY_COPY.title}
      description={account.emailAddress}
      icon="History"
      size="sm"
    >
      <div className="space-y-3 p-4">
        <p className="text-xs text-muted-foreground">{historyLine(account, history.stats, now)}</p>
        <p id={titleId} className="text-sm text-foreground">
          {MAIL_HISTORY_COPY.body(account.emailAddress)}
        </p>

        <div role="radiogroup" aria-labelledby={titleId} className="flex flex-col gap-1.5">
          {views.map((v) => {
            const on = v.key === picked;
            const note = v.reason ?? v.estimate;
            return (
              <Button
                key={String(v.key)}
                variant="secondary"
                size="none"
                layout="flex flex-col items-start gap-0.5"
                className="w-full px-3 py-2 text-left"
                role="radio"
                aria-checked={on}
                selected={on}
                disabled={v.disabled || busy}
                onClick={() => setChoice(v.key)}
                data-history-choice={String(v.key)}
              >
                <span className="text-xs font-medium">{v.label}</span>
                {note ? <span className="text-[11px] text-muted-foreground">{note}</span> : null}
                {v.overLimit ? (
                  <span className="text-[11px] text-warning">
                    {MAIL_HISTORY_COPY.overLimit(limitWords(account))}
                  </span>
                ) : null}
              </Button>
            );
          })}
        </div>

        {picked === "date" && (
          <div className="space-y-1">
            <label htmlFor={dateId} className="text-xs font-medium text-muted-foreground">
              {MAIL_HISTORY_COPY.dateLabel}
            </label>
            <Input
              id={dateId}
              type="date"
              min={range.min}
              max={range.max}
              value={date}
              disabled={busy}
              onChange={(e) => setDate(e.target.value)}
            />
            {date && !dateValid ? (
              <p className="text-[11px] text-destructive">{MAIL_HISTORY_COPY.badDate}</p>
            ) : null}
          </div>
        )}

        {pickedView?.long ? <p className="text-[11px] text-muted-foreground">{MAIL_HISTORY_COPY.long}</p> : null}

        <p className="text-[11px] text-muted-foreground">
          {MAIL_HISTORY_COPY.noRules}{" "}
          <Button variant="text" size="none" className="underline" onClick={() => history.onProcessPast(account)}>
            {MAIL_HISTORY_COPY.processPast}
          </Button>
        </p>

        {failure ? (
          <p role="alert" className="text-xs text-destructive">
            {failure}
          </p>
        ) : null}

        <div className="flex items-center justify-end gap-2 pt-1">
          <Button variant="ghost" size="sm" onClick={onClose} disabled={busy}>
            {MAIL_HISTORY_COPY.cancel}
          </Button>
          <Button variant="primary" size="sm" onClick={() => void confirm()} loading={busy} disabled={!body}>
            {MAIL_HISTORY_COPY.confirm}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
