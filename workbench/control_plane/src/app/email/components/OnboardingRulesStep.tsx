"use client";

/**
 * The rules step of the guided setup (WS-17 EM-T6d items 8 to 11, D-EM-15).
 *
 * It draws at the top of the mail pane, under the import panel's place, once
 * `onboardingStage(account)` is `rules`. It is not a modal, so the member can
 * read mail while it is open.
 *
 * Two parts, because vitest here runs in the node environment:
 * - `RulesStepView` is pure. A test draws it with `createElement`.
 * - `OnboardingRulesStep` makes the calls through `RulesStepApi`. The
 *   decisions it calls live in `lib/onboarding.ts`.
 *
 * What it does:
 * - "Use the recommended rules" calls `installPresetRules` once. When it adds
 *   none and no rule is on, a line says to turn one on in AI Settings.
 * - "Choose my own" opens AI Settings, which opens on its Rules tab.
 * - Once an enabled rule exists, it offers "Sort my imported mail". The
 *   automatic run touches only mail that arrived after the first enabled rule
 *   (owner decision (d), #576), so the imported mail needs one run of
 *   "Process past emails". The action opens that dialog on the import range.
 *   The dialog counts the mail before it spends a model call.
 * - Before that action, the step reads the run status and then
 *   `process-past/estimate` for the import range, and shows the count of AI
 *   calls (EM-S10, D-EM-59). A sort never starts without a count shown: the
 *   action is enabled only with a count, and a failed count offers "Count
 *   again" (fix round 1). While a run goes on, the step shows "Sorting…" and
 *   reads the status every `SORT_POLL_MS`. When the run ends, it reads the
 *   estimate again, so a capped run offers the next run. A range wider than
 *   the cap of one run says so before the dialog opens. `readSortState` and
 *   `sortEstimateView` decide.
 * - "Run my rules on new mail" is the member's Auto-run choice (WS-17
 *   EM-G11c2, G2). It shows the STORED value, and moving it saves `auto_run`
 *   and nothing else, so the settings row holds the member's choice. With no
 *   stored choice it starts ON (task 2267), and loading the step saves
 *   nothing. "Done" saves that ON. A move before "Done" saves at once.
 * - "Draft replies for me" shows only with an enabled reply rule, because a
 *   draft is an action on that rule. It shows the STORED value, read when the
 *   step is ready, and stays disabled until the read returns or when it fails
 *   (fix round 1, P1). Moving it saves `draft_replies` and nothing else.
 * - "Done", "Skip for now" and the "Skip setup" button send
 *   `onboarding_done: true`. The page writes the returned account into the
 *   store, so the setup never shows again.
 * - It names no model and offers no model choice (EM-T5b).
 * - With two or more mailboxes it names its own mailbox, and it offers
 *   "Copy the rules of <label>" for each other mailbox, beside the presets
 *   (EM-T8f-2, D-EM-24). `ruleCopier` guards the copy: one copy at a time,
 *   and one copy of each mailbox. A second copy would add each rule again as
 *   "(copy)". The answer shows the copied, renamed and left-out rules, and
 *   last each folder or label that the mailbox makes on first use (EM-S10).
 */

import { useEffect, useState } from "react";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import ProgressBar from "@/components/ui/ProgressBar";
import {
  copyRules,
  getAssistantSettings,
  installPresetRules,
  listRules,
  getProcessPastStatus,
  processPastEstimate,
  saveAssistantSettings,
  updateEmailAccount,
} from "../lib/api";
import {
  COPY_STEP,
  ruleCopier,
  rulesStepCopyChoices,
  rulesStepMailbox,
  runRuleCopy,
  type CopyChoice,
  type CopyReport,
} from "../lib/mailboxSettings";
import {
  RULES_STEP_COPY as COPY,
  hasEnabledReplyRule,
  installRecommendedRules,
  installedLine,
  processPastFrom,
  readAutoRunSwitch,
  readDraftSwitch,
  saveAutoRunDefault,
  readSortState,
  rulesStepPhase,
  setAutoRun,
  setDraftReplies,
  settingsSaver,
  sortEstimateView,
  sortPollDelay,
  type AutoRunSwitch,
  type DraftSwitch,
  type RulesStepApi,
  type RulesStepPhase,
  type SortEstimate,
  SORT_PROGRESS_LABEL,
  type SyncBannerRow,
} from "../lib/onboarding";
import { mailboxLabel } from "../lib/mailbox";
import type { AutomationFeature, AutomationRule, EmailAccount } from "../lib/types";
import { MailboxChip } from "./MailboxChip";
import { Toggle } from "./automation/ui";

/** The live calls. `finishOnboarding` is the PATCH of item 11. */
const RULES_API: RulesStepApi = {
  listRules,
  installPresetRules,
  getAssistantSettings,
  saveAssistantSettings,
  finishOnboarding: (accountId) => updateEmailAccount(accountId, { onboardingDone: true }),
  copyRules,
  // The same read, with the same defaults, as the Process past emails dialog.
  estimateSort: (accountId, startDate) => processPastEstimate({ accountId, startDate }),
  sortStatus: getProcessPastStatus,
};

type StepMailbox = Pick<EmailAccount, "id" | "emailAddress" | "displayLabel" | "colorSlot">;

export interface RulesStepViewProps {
  phase: RulesStepPhase;
  /** How many presets "Use the recommended rules" added. */
  installed: number;
  /** True after "Use the recommended rules" added none. */
  installedNone: boolean;
  busy: "install" | "finish" | "copy" | null;
  error: string | null;
  /** True when an enabled reply rule exists, so drafting can act. */
  replyRule: boolean;
  draft: DraftSwitch;
  /** A save of either switch runs. Both switches wait (EM-G11c2 fix round 1). */
  settingsBusy: boolean;
  /** The stored Auto-run choice (WS-17 EM-G11c2, G2). Absent: no switch. */
  autoRun?: AutoRunSwitch;
  onAutoRunChange?: (on: boolean) => void;
  /** The start of the import range, or null when nothing was imported. */
  pastFrom: string | null;
  /** The count before the sort (EM-S10). Read only with `pastFrom`. */
  sort: SortEstimate;
  /** "Count again" after a failed count (EM-S10 fix round 1). */
  onRetrySort?: () => void;
  onRecommended: () => void;
  onChooseOwn: () => void;
  onSkip: () => void;
  onProcessPast: () => void;
  onDraftChange: (on: boolean) => void;
  onInsights: () => void;
  onDone: () => void;
  /** The own mailbox of the step, when the member has two or more. The step
   *  names it (EM-T8f-2). Null or absent: one mailbox, no change. */
  mailbox?: StepMailbox | null;
  /** "Copy the rules of <label>", one for each other mailbox (D-EM-24). */
  copyFrom?: ReadonlyArray<CopyChoice>;
  /** The mailbox whose rules the copy in flight reads. */
  copyingFrom?: string | null;
  /** The answer of the last copy, in plain words. */
  copyReport?: CopyReport | null;
  onCopy?: (fromAccountId: string) => void;
  /** A run of the rules over the mail of this mailbox, in the row model of
   *  the sync banner (EM-S11). The header leaves this mailbox out. */
  sorting?: SyncBannerRow<{ id: string }> | null;
}

export function RulesStepView(p: RulesStepViewProps) {
  const ready = p.phase === "ready";
  const locked = p.busy !== null;
  // G2: with Auto-run OFF the rules sort no new mail, so the body says so.
  const autoRunOff = p.autoRun?.state === "ready" && !p.autoRun.on;
  // The title says "on" only while the switch reads ON. With no switch (an
  // older caller) it says "on", as before.
  const autoRunOn = p.autoRun === undefined || (p.autoRun.state === "ready" && p.autoRun.on);
  const readyTitle = autoRunOn ? COPY.readyTitle : COPY.readyTitleAutoRunOff;
  const readyBody = [
    installedLine(p.installed),
    autoRunOff ? COPY.autoRunOffBody : p.pastFrom ? COPY.readyBody : COPY.readyBodyNoImport,
  ]
    .filter(Boolean)
    .join(" ");
  const draftOn = p.draft.state === "ready" && p.draft.on;
  const sort = sortEstimateView(p.sort);
  return (
    <section
      aria-label="Mailbox setup"
      aria-busy={p.phase === "checking" || undefined}
      className="flex items-start gap-3 border-b border-border bg-card px-3 py-2.5 flex-shrink-0"
    >
      <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
        <Icon name={ready ? "CheckCircle2" : "Sparkles"} size={14} aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs font-medium text-foreground">
          <span>{ready ? readyTitle : COPY.title}</span>
          {p.mailbox ? (
            <>
              <span className="font-normal text-muted-foreground">for</span>
              <MailboxChip account={p.mailbox} />
              <span className="truncate text-[11px] font-normal text-muted-foreground">{p.mailbox.emailAddress}</span>
            </>
          ) : null}
        </p>
        <p className="mt-0.5 text-[11px] text-muted-foreground">{ready ? readyBody : COPY.body}</p>

        {p.phase === "choose" && (
          <>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Button
                variant="primary"
                size="sm"
                icon="Sparkles"
                loading={p.busy === "install"}
                disabled={locked}
                onClick={p.onRecommended}
              >
                {COPY.recommended}
              </Button>
              {(p.copyFrom ?? []).map((c) => (
                <Button
                  key={c.id}
                  variant="secondary"
                  size="sm"
                  icon="Copy"
                  loading={p.busy === "copy" && p.copyingFrom === c.id}
                  disabled={locked}
                  onClick={() => p.onCopy?.(c.id)}
                >
                  {COPY_STEP.copyFrom(c.label)}
                </Button>
              ))}
              <Button variant="secondary" size="sm" disabled={locked} onClick={p.onChooseOwn}>
                {COPY.chooseOwn}
              </Button>
              <Button variant="ghost" size="sm" disabled={locked} onClick={p.onSkip}>
                {COPY.skipForNow}
              </Button>
            </div>
            {p.installedNone && <p className="mt-1.5 text-[11px] text-muted-foreground">{COPY.noneAdded}</p>}
          </>
        )}

        {ready && (
          <>
            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2">
              {p.pastFrom && sort.action && !p.sorting && (
                <Button
                  variant="primary"
                  size="sm"
                  icon="History"
                  loading={p.sort.state === "loading"}
                  disabled={locked || !sort.enabled}
                  onClick={p.onProcessPast}
                >
                  {sort.action}
                </Button>
              )}
              {p.autoRun && (
                <label className="flex items-center gap-2 text-xs text-foreground">
                  <Toggle
                    enabled={p.autoRun.state === "ready" && p.autoRun.on}
                    disabled={p.autoRun.state !== "ready" || p.settingsBusy || locked}
                    onChange={(on) => p.onAutoRunChange?.(on)}
                  />
                  {COPY.autoRunLabel}
                </label>
              )}
              {p.replyRule && (
                <label className="flex items-center gap-2 text-xs text-foreground">
                  <Toggle
                    enabled={draftOn}
                    disabled={p.draft.state !== "ready" || p.settingsBusy || locked}
                    onChange={p.onDraftChange}
                  />
                  {COPY.draftLabel}
                </label>
              )}
              <Button variant="text" size="sm" disabled={locked} onClick={p.onInsights}>
                {COPY.insights}
              </Button>
              <Button
                variant={p.pastFrom ? "secondary" : "primary"}
                size="sm"
                loading={p.busy === "finish"}
                disabled={locked}
                onClick={p.onDone}
              >
                {COPY.done}
              </Button>
            </div>
            {p.pastFrom && !p.sorting && (
              <div role="status" aria-label={COPY.sortStatusLabel} className="mt-1 text-[11px] text-muted-foreground">
                <p>{sort.line}</p>
                {sort.capLine && <p>{sort.capLine}</p>}
                {sort.retry && (
                  <Button variant="secondary" size="sm" icon="RefreshCw" className="mt-1" disabled={locked} onClick={p.onRetrySort}>
                    {COPY.sortRetry}
                  </Button>
                )}
              </div>
            )}
            {p.autoRun?.state === "failed" && (
              <p className="mt-1 text-[11px] text-muted-foreground">{COPY.autoRunReadFailed}</p>
            )}
            <p className="mt-1 text-[11px] text-muted-foreground">
              {!p.replyRule
                ? COPY.draftNeedsReplyRule
                : p.draft.state === "failed"
                  ? COPY.draftReadFailed
                  : COPY.draftNote}
            </p>
          </>
        )}

        {p.sorting && (
          <div className="mt-2 sm:max-w-md" data-sort-step>
            <p role="status" className="text-xs font-medium text-foreground">
              {p.sorting.line}
            </p>
            {p.sorting.percent !== null && (
              <div className="mt-1">
                <ProgressBar percent={p.sorting.percent} label={SORT_PROGRESS_LABEL} detail={p.sorting.detail} />
              </div>
            )}
          </div>
        )}

        {p.copyReport && (
          <div role="status" className="mt-1.5 text-[11px] text-muted-foreground">
            <p className="text-foreground">{p.copyReport.summary}</p>
            {p.copyReport.lines.length > 0 && (
              <ul className="mt-0.5 list-disc space-y-0.5 pl-4">
                {p.copyReport.lines.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {p.error && (
          <p role="alert" className="mt-1.5 text-[11px] text-destructive">
            {p.error}
          </p>
        )}
      </div>
      <Button
        variant="ghost"
        size="icon-sm"
        icon="X"
        aria-label={COPY.skipSetup}
        title={COPY.skipSetup}
        disabled={locked}
        onClick={p.onSkip}
      />
    </section>
  );
}

export function OnboardingRulesStep({
  account,
  onOpenAutomation,
  onFinished,
  mailboxes = [],
  sorting = null,
}: {
  account: Pick<EmailAccount, "id" | "importSince" | "importPhase" | "importCount">;
  /** Opens an automation view. `pastFrom` opens Process past emails on that date. */
  onOpenAutomation: (feature: AutomationFeature, pastFrom?: string | null) => void;
  /** Called with the account the PATCH returned. The page writes it to the store. */
  onFinished: (updated: EmailAccount) => void;
  /** Each mailbox of the member, this one too. The step names its own
   *  mailbox and offers a copy of the rules of each other one (EM-T8f-2). */
  mailboxes?: ReadonlyArray<EmailAccount>;
  /** The sorting row of this mailbox, or null (EM-S11). */
  sorting?: SyncBannerRow<{ id: string }> | null;
}) {
  // null: the read of the rules is in flight.
  const [rules, setRules] = useState<ReadonlyArray<Pick<AutomationRule, "enabled" | "name" | "system_type">> | null>(
    null,
  );
  const [installed, setInstalled] = useState(0);
  const [installTried, setInstallTried] = useState(false);
  const [busy, setBusy] = useState<"install" | "finish" | "copy" | null>(null);
  // The guard of the copy: one copy at a time, and one copy of each mailbox.
  // The check is synchronous, so a double click starts one copy (EM-T8f-2).
  const [copier] = useState(() => ruleCopier(RULES_API.copyRules));
  const [copyingFrom, setCopyingFrom] = useState<string | null>(null);
  const [copyReport, setCopyReport] = useState<CopyReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The stored value, read once the step is ready. Disabled until then.
  const [draft, setDraft] = useState<DraftSwitch>({ state: "loading" });
  // G2 (EM-G11c2): the stored Auto-run choice, read once the step is ready.
  const [autoRun, setAutoRunState] = useState<AutoRunSwitch>({ state: "loading" });
  // One save at a time for both switches (fix round 1). Each save is a GET
  // and a PUT of the whole body, so two at once could undo each other.
  const [saver] = useState(() => settingsSaver());
  const [settingsBusy, setSettingsBusy] = useState(false);
  const [finished, setFinished] = useState(false);
  const [sort, setSort] = useState<SortEstimate>({ state: "loading" });
  // A new value reads the count again ("Count again").
  const [sortTry, setSortTry] = useState(0);
  const phase = rulesStepPhase(rules);
  const pastFrom = processPastFrom(account, new Date());
  // A run that starts or ends reads the count again (EM-S11).
  const sortingNow = sorting !== null;

  // The count of AI calls, read before the member can start a sort (EM-S10).
  // A run that is still going reads again every SORT_POLL_MS, and the estimate
  // is read again when it ends. The step also mounts again when the member
  // comes back from AI Settings.
  useEffect(() => {
    if (phase !== "ready" || !pastFrom) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = () => {
      void readSortState(RULES_API, account.id, pastFrom, new Date()).then((s) => {
        if (!live) return;
        setSort(s);
        const wait = sortPollDelay(s);
        if (wait !== null) timer = setTimeout(read, wait);
      });
    };
    setSort({ state: "loading" });
    read();
    return () => {
      live = false;
      if (timer) clearTimeout(timer);
    };
  }, [phase, account.id, pastFrom, sortTry, sortingNow]);

  // A rule may exist already: the member can make one during the import, or
  // come back from "Choose my own". A failed read shows the choices.
  useEffect(() => {
    let live = true;
    RULES_API.listRules(account.id)
      .then((r) => live && setRules(r))
      .catch(() => live && setRules([]));
    return () => {
      live = false;
    };
  }, [account.id]);

  // The switch shows what is stored, on every mount: drafting can be ON from
  // AI Settings, or from an earlier visit to this step.
  useEffect(() => {
    if (phase !== "ready") return;
    let live = true;
    void readDraftSwitch(RULES_API, account.id).then((d) => live && setDraft(d));
    return () => {
      live = false;
    };
  }, [phase, account.id]);

  // The Auto-run switch shows what is stored, on every mount, as the
  // drafting switch does. With no stored choice it starts ON, unsaved.
  useEffect(() => {
    if (phase !== "ready") return;
    let live = true;
    void readAutoRunSwitch(RULES_API, account.id).then((a) => live && setAutoRunState(a));
    return () => {
      live = false;
    };
  }, [phase, account.id]);

  const recommended = async () => {
    setBusy("install");
    setError(null);
    try {
      const added = await installRecommendedRules(RULES_API, account.id);
      setInstalled(added.length);
      setInstallTried(true);
      // Re-read, so the step moves on only when an enabled rule exists. If
      // the re-read fails, the rules the install added stand in for it.
      setRules(
        await RULES_API.listRules(account.id).catch(() =>
          added.map((name) => ({ enabled: true, name, system_type: null })),
        ),
      );
    } catch {
      setError(COPY.failed);
    } finally {
      setBusy(null);
    }
  };

  // `saveDefault` is true for "Done" only: it saves the ON default of the
  // Auto-run switch first. A failed save keeps the step open (task 2267).
  const finish = async (saveDefault = false) => {
    setBusy("finish");
    setError(null);
    try {
      if (saveDefault) {
        // One save at a time: a switch save in flight refuses this one, and
        // the step stays open so the member presses Done again.
        const ran = await saver.run(async () => {
          await saveAutoRunDefault(RULES_API, account.id, autoRun);
        });
        if (!ran) throw new Error("a save is running");
      }
      const updated = await RULES_API.finishOnboarding(account.id);
      setFinished(true);
      onFinished(updated);
    } catch {
      setError(COPY.failed);
      setBusy(null);
    }
  };

  // "Copy the rules of <label>" (EM-T8f-2, D-EM-24). `copier.start` refuses
  // while a copy runs and after a copy of that mailbox, so a second copy can
  // never add each rule again as "(copy)".
  const copyFrom = async (fromId: string) => {
    const source = mailboxes.find((m) => m.id === fromId);
    const pending = source ? copier.start(fromId, account.id) : null;
    if (!source || !pending) return;
    setBusy("copy");
    setCopyingFrom(fromId);
    setError(null);
    // The answer, then a re-read that moves the step on, with the copied
    // names when the re-read fails. `runRuleCopy` decides (review F4).
    await runRuleCopy(pending, mailboxLabel(source), () => RULES_API.listRules(account.id), {
      report: setCopyReport,
      failed: () => setError(COPY_STEP.failed),
      rules: setRules,
    });
    setCopyingFrom(null);
    setBusy(null);
  };

  // Both switches save through `saver`, which refuses a second save while
  // one runs. `settingsBusy` disables both switches meanwhile.
  const saveSetting = async (save: () => Promise<void>) => {
    if (saver.busy()) return;
    setSettingsBusy(true);
    setError(null);
    try {
      await saver.run(save);
    } catch {
      setError(COPY.failed);
    } finally {
      setSettingsBusy(false);
    }
  };

  const changeDraft = async (on: boolean) => {
    await saveSetting(async () => {
      await setDraftReplies(RULES_API, account.id, on);
      setDraft({ state: "ready", on });
    });
  };

  // The one write of Auto-run in this step: the member's own move (G2).
  const changeAutoRun = async (on: boolean) => {
    await saveSetting(async () => {
      await setAutoRun(RULES_API, account.id, on);
      setAutoRunState({ state: "ready", on });
    });
  };

  if (finished) return null;

  return (
    <RulesStepView
      phase={phase}
      installed={installed}
      installedNone={installTried && installed === 0}
      busy={busy}
      error={error}
      replyRule={hasEnabledReplyRule(rules)}
      draft={draft}
      settingsBusy={settingsBusy}
      autoRun={autoRun}
      onAutoRunChange={(on) => void changeAutoRun(on)}
      pastFrom={pastFrom}
      sort={sort}
      onRetrySort={() => setSortTry((n) => n + 1)}
      onRecommended={() => void recommended()}
      onChooseOwn={() => onOpenAutomation("ai-settings")}
      onSkip={() => void finish()}
      onProcessPast={() => onOpenAutomation("ai-settings", pastFrom)}
      onDraftChange={(on) => void changeDraft(on)}
      onInsights={() => onOpenAutomation("analytics")}
      onDone={() => void finish(true)}
      mailbox={rulesStepMailbox(mailboxes, account.id)}
      copyFrom={rulesStepCopyChoices(mailboxes, account.id).filter((c) => !copier.copied(c.id, account.id))}
      copyingFrom={copyingFrom}
      copyReport={copyReport}
      onCopy={(fromId) => void copyFrom(fromId)}
      sorting={sorting}
    />
  );
}
