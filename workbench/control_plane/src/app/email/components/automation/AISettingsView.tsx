"use client";

import AppIcon, { themedIcon } from "@/components/Icon";
import { useEffect, useState, useCallback } from "react";
import { getProcessPastStatus } from "../../lib/api";
import type { ProcessPastStatus } from "../../lib/api";
import { pastJobEnd, SORT_LOST_CONTACT } from "../../lib/sortRun";
import { TestTab } from "./ai-settings/TestTab";
import { HistoryTab } from "./ai-settings/HistoryTab";
import { SettingsTab } from "./ai-settings/SettingsTab";
import { RulesTab, RuleEditorModalLoader } from "./ai-settings/RulesTab";
import { MailHistorySection } from "./ai-settings/MailHistorySection";
import type { EmailAccount } from "../../lib/types";
import type { MailHistoryGate } from "../useMailHistory";

interface AISettingsViewProps {
  accountId: string | null;
  /** The address of the mailbox, for the signature form (WS-17 SG-3b). */
  mailbox?: string;
  selectedEmailId: string | null;
  /** YYYY-MM-DD. The Rules tab opens "Process past emails" from this date (EM-T6d). */
  processPastFrom?: string | null;
  /** Called once the Rules tab opened that dialog, so the page clears the date. */
  onProcessPastOpened?: () => void;
  /** HIST-3: opens Process past emails for a mailbox, from the section
   *  "What your AI can read" or its dialog. */
  onProcessPast?: (account: EmailAccount) => void;
  /** HIST-3: the gate and the extend of the page, shared by both doors. */
  mailHistory?: MailHistoryGate;
  onExtendHistory?: (id: string, body: { months: number } | { since: string }) => Promise<string | null>;
  /** HIST-3: opens the Cleaner, which holds Clean older mail. */
  onCleanOlder?: () => void;
  /** EM-S11: open on the History tab, for "See what changed". */
  openHistory?: boolean;
  /** EM-S11b: with `openHistory`, the start of the run to show. */
  historySince?: string | null;
  /** Called once it opened there, so the page clears the request. */
  onHistoryOpened?: () => void;
  /** EM-S11: a run of Process past emails started here. */
  onPastRunStarted?: () => void;
  /** EM-S11: the step after a refused sign-in of this mailbox. */
  signInStep?: string;
}

type Tab = "rules" | "test" | "history" | "settings";

const TABS: { key: Tab; label: string; icon: React.ElementType }[] = [
  { key: "rules", label: "Rules", icon: themedIcon("Sparkles") },
  { key: "test", label: "Test", icon: themedIcon("FlaskConical") },
  { key: "history", label: "History", icon: themedIcon("History") },
  { key: "settings", label: "Advanced Settings", icon: themedIcon("Settings2") },
];

/**
 * Poll the live progress of the background "Process past emails" job. Polls once
 * on mount (catches a job already in flight if you navigate back), then every
 * ~1.5s while a job is running, and stops on the terminal status. `ping()`
 * restarts the loop immediately — call it right after launching a new run.
 */
function usePastJobStatus(accountId: string | null) {
  const [status, setStatus] = useState<ProcessPastStatus | null>(null);
  const [watchKey, setWatchKey] = useState(0);
  const ping = useCallback(() => setWatchKey((k) => k + 1), []);

  useEffect(() => {
    if (!accountId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    // A single transient failure used to kill the loop outright, freezing the
    // banner mid-progress with no dismiss button (it's hidden while `running`)
    // for the rest of the session. Retry with backoff, and give up loudly —
    // as an `error` status, which IS dismissible — rather than silently.
    let failures = 0;
    const tick = async () => {
      try {
        const s = await getProcessPastStatus(accountId);
        if (cancelled) return;
        failures = 0;
        setStatus(s);
        if (s.status === "running") timer = setTimeout(tick, 1500);
      } catch {
        if (cancelled) return;
        failures += 1;
        if (failures <= 5) {
          timer = setTimeout(tick, 1500 * 2 ** (failures - 1));
        } else {
          setStatus((prev) =>
            prev
              ? { ...prev, status: "error", error_code: SORT_LOST_CONTACT }
              : prev,
          );
        }
      }
    };
    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [accountId, watchKey]);

  return { status, ping };
}

/** Slim banner above the tabs: live "Processing N of M…" while the past-emails
 *  job runs, then a one-line outcome the user can dismiss. */
function PastJobBanner({
  job,
  signInStep,
  onViewHistory,
  onDismiss,
}: {
  job: ProcessPastStatus;
  signInStep?: string;
  onViewHistory: () => void;
  onDismiss: () => void;
}) {
  const running = job.status === "running";
  // Pre-apply phase: the range is still being fetched from the provider, so the
  // total isn't known yet — show an indeterminate bar + "Downloading…".
  const downloading = running && job.phase === "downloading";
  const total = job.total ?? 0;
  const processed = job.processed ?? 0;
  const pct =
    total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 100;
  // EM-S11: the words of an ended run come from the model of the sync banner,
  // so the two surfaces never disagree.
  const end = running ? null : pastJobEnd(job, { signInStep });

  return (
    <div className="border-b border-border bg-secondary/30 flex-shrink-0">
      <div className="max-w-3xl mx-auto w-full px-3 sm:px-5 py-2">
        <div className="flex items-center gap-2">
          {running ? (
            <AppIcon name="Loader2" className="animate-spin text-primary flex-shrink-0" size={14} />
          ) : end && !end.ok ? (
            <AppIcon name="AlertTriangle" className="text-destructive flex-shrink-0" size={14} />
          ) : (
            <AppIcon name="Check" className="text-emerald-500 flex-shrink-0" size={14} />
          )}
          <span className={`text-xs text-foreground min-w-0 ${running ? "truncate" : ""}`}>
            {end
              ? end.line
              : downloading
                ? "Downloading emails from your mailbox…"
                : `Processing past emails — ${processed} of ${total}…`}
          </span>
          <button
            onClick={onViewHistory}
            className="ml-auto text-[11px] text-primary hover:opacity-80 whitespace-nowrap"
          >
            View in History
          </button>
          {!running && (
            <button
              onClick={onDismiss}
              className="text-muted-foreground hover:text-foreground flex-shrink-0"
              title="Dismiss"
            >
              <AppIcon name="X" size={13} />
            </button>
          )}
        </div>
        {running && (
          <div className="mt-1.5 h-1 w-full rounded-full bg-border overflow-hidden">
            <div
              className={`h-full bg-primary ${
                downloading ? "w-full animate-pulse" : "transition-all"
              }`}
              style={downloading ? undefined : { width: `${pct}%` }}
            />
          </div>
        )}
      </div>
    </div>
  );
}

export function AISettingsView({
  accountId,
  mailbox,
  processPastFrom = null,
  onProcessPastOpened,
  onProcessPast,
  onCleanOlder,
  mailHistory,
  onExtendHistory,
  openHistory = false,
  historySince,
  onHistoryOpened,
  onPastRunStarted,
  signInStep,
}: AISettingsViewProps) {
  // EM-S11: "See what changed" of the sync banner opens on History.
  const [tab, setTab] = useState<Tab>(openHistory ? "history" : "rules");
  // EM-S11b: the start of the run that the link came from. "Show all" and
  // each other way to History clear it.
  const [since, setSince] = useState(openHistory ? (historySince ?? null) : null);
  useEffect(() => {
    if (openHistory) onHistoryOpened?.();
  }, [openHistory, onHistoryOpened]);
  // A date of Process past emails opens the Rules tab, which opens the
  // dialog (HIST-3: the request can come while another tab shows).
  const [pastSeen, setPastSeen] = useState<string | null>(null);
  if (processPastFrom && processPastFrom !== pastSeen) {
    setPastSeen(processPastFrom);
    setTab("rules");
  }
  // When the user picks "See history" from a rule's ⋯ menu, jump to the History
  // tab pre-filtered to that rule.
  const [historyRuleFilter, setHistoryRuleFilter] = useState("all");
  const seeHistory = (ruleName: string) => {
    setHistoryRuleFilter(ruleName);
    setSince(null);
    setTab("history");
  };
  // "View matching rule" from a History popover opens that rule's editor as a
  // modal OVER the current tab (RuleEditor is itself a Modal) — the user stays
  // on the History tab (inbox-zero's "View matching rule").
  const [openRuleId, setOpenRuleId] = useState<string | null>(null);
  const viewRule = (ruleId: string) => {
    setOpenRuleId(ruleId);
  };

  // Live progress of the "Process past emails" background job, surfaced as a
  // banner here so it persists across tab switches and after the dialog closes.
  const { status: pastJob, ping: pingPastJob } = usePastJobStatus(accountId);
  const [dismissedJobAt, setDismissedJobAt] = useState<string | null>(null);
  const pastRunning = pastJob?.status === "running";
  // Auto-dismiss the finished summary after a few seconds (running never auto-hides).
  useEffect(() => {
    if (pastJob && (pastJob.status === "done" || pastJob.status === "error")) {
      const fin = pastJob.finished_at ?? "";
      const t = setTimeout(() => setDismissedJobAt(fin), 8000);
      return () => clearTimeout(t);
    }
  }, [pastJob]);
  const showBanner =
    !!accountId &&
    !!pastJob &&
    pastJob.status !== "idle" &&
    !(!pastRunning && dismissedJobAt === (pastJob.finished_at ?? ""));

  return (
    <div className="h-full flex flex-col">
      {showBanner && pastJob && (
        <PastJobBanner
          job={pastJob}
          signInStep={signInStep}
          onViewHistory={() => {
            setSince(null);
            setTab("history");
          }}
          onDismiss={() => setDismissedJobAt(pastJob.finished_at ?? "")}
        />
      )}
      {/* Sub-tabs — centered to match the content column on wide screens. */}
      <div className="border-b border-border flex-shrink-0">
        <div className="max-w-3xl mx-auto w-full flex items-center gap-1 px-3 sm:px-5 py-2 overflow-x-auto scrollbar-hide">
          {TABS.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs transition-colors flex-shrink-0 whitespace-nowrap ${
                tab === key
                  ? "bg-primary/15 text-primary"
                  : "text-muted-foreground hover:text-foreground hover:bg-secondary"
              }`}
            >
              <Icon size={13} /> {label}
            </button>
          ))}
        </div>
      </div>

      {/* Content is centered in a readable column (inbox-zero parity) so the
          tabs don't stretch edge-to-edge on widescreen monitors. */}
      <div className="flex-1 overflow-hidden">
        <div className="h-full max-w-3xl mx-auto w-full">
          {tab === "rules" && (
            <RulesTab
              accountId={accountId}
              onSeeHistory={seeHistory}
              onPastJobStarted={() => {
                pingPastJob();
                // EM-S11: the page reads the mailboxes at once, so the row of
                // the run shows in the sync banner with no wait.
                onPastRunStarted?.();
              }}
              processPastFrom={processPastFrom}
              onProcessPastOpened={onProcessPastOpened}
            />
          )}
          {tab === "test" && <TestTab accountId={accountId} />}
          {tab === "history" && (
            <HistoryTab
              accountId={accountId}
              initialRuleFilter={historyRuleFilter}
              live={pastRunning}
              onViewRule={viewRule}
              since={since}
              onShowAll={() => setSince(null)}
            />
          )}
          {tab === "settings" && (
            <SettingsTab
              accountId={accountId}
              mailbox={mailbox}
              top={
                onProcessPast && mailHistory && onExtendHistory ? (
                  <MailHistorySection
                    accountId={accountId}
                    gate={mailHistory}
                    onExtend={onExtendHistory}
                    onProcessPast={onProcessPast}
                    onCleanOlder={onCleanOlder}
                  />
                ) : null
              }
            />
          )}
        </div>
      </div>
      {/* "View matching rule" opens the rule's editor as a modal over any tab. */}
      {openRuleId && accountId && (
        <RuleEditorModalLoader
          accountId={accountId}
          ruleId={openRuleId}
          onClose={() => setOpenRuleId(null)}
        />
      )}
    </div>
  );
}
