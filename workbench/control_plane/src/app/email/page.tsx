"use client";

import { usePhoneBar, useSheetTab } from "@/lib/shell/phoneBarEvent";
import Button from "@/components/ui/Button";
import AppIcon, { themedIcon } from "@/components/Icon";
import { Suspense, useState, useEffect, useRef, useCallback, useMemo } from "react";
import { useViewMode } from "@/components/ViewModeProvider";
import { useMobileDrawer } from "@/components/AppShell";
import { AppTopBar } from "@/components/AppTopBar";
import { AccountSidebar } from "./components/AccountSidebar";
import { EmailList } from "./components/EmailList";
import { EmailToolbar } from "./components/EmailToolbar";
import { QuickFilters } from "./components/QuickFilters";
import { ShellJob } from "@/lib/shell/doJob";
import { OPEN_CHAT_JOB } from "@/lib/runActivity";
import { openAssistant, useAssistantFacts } from "@/lib/shell/assistant";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { emailAssistantFacts } from "./lib/assistantFacts";
import { askRailSession } from "@/lib/railSessions";
import { isTypingTarget } from "@/lib/keyboard";
import { SearchBar } from "./components/SearchBar";
import { MailboxActions } from "./components/MailboxActions";
import { EmailDetail } from "./components/EmailDetail";
import { EmailAssistantChat } from "./components/EmailAssistantChat";
import { ComposePanel } from "./components/ComposePanel";
import { TaskCaptureModal } from "./components/TaskCaptureModal";
import { AutomationView } from "./components/automation/AutomationView";
import { ConnectChoices } from "./components/ConnectChoices";
import { ConnectEmptyState } from "./components/ConnectEmptyState";
import { DisconnectDialog } from "./components/DisconnectDialog";
import { ImportOlderMailDialog } from "./components/ImportOlderMailDialog";
import { MailboxAvatar, MailboxChip } from "./components/MailboxChip";
import { MailboxEditDialog, type MailboxEdit } from "./components/MailboxEditDialog";
import { extendMailHistory, stopMailHistory, updateEmailAccount } from "./lib/api";
import {
  currentStart,
  historyEnds,
  historyLine,
  historyRunning,
  isoDay,
  type HistoryEndKind,
} from "./lib/mailHistory";
import { useMailHistory } from "./components/useMailHistory";
import { OnboardingPanel } from "./components/OnboardingPanel";
import { useSortRuns } from "./hooks/useSortRuns";
import { endRun, RUN_KINDS, type RunKind, runJob, runKey, sortSignInStep, type SortEnd } from "./lib/sortRun";
import { OnboardingRulesStep } from "./components/OnboardingRulesStep";
import { RemoveOlderMailDialog } from "./components/RemoveOlderMailDialog";
import { AutoRunNotice } from "./components/AutoRunNotice";
import { StorageNotice } from "./components/StorageNotice";
import { StorageStep } from "./components/StorageStep";
import { SyncBanner } from "./components/SyncBanner";
import { EmailDeepLink } from "./components/EmailDeepLink";
import { useMarkDone } from "./components/useMarkDone";
import { useUndo } from "@/components/UndoProvider";
import { MARK_DONE_KEY } from "./lib/markDone";
import Modal from "@/components/ui/Modal";
import {
  useEmailStore, isRealFolder, backfillKey, scopeBusy, ALL_INBOXES,
} from "./lib/emailStore";
import { Email, EmailAccount, AutomationFeature } from "./lib/types";
import {
  connectQuery,
  emailSurface,
  liveProviders,
  rangeStepProviderFrom,
  wantsConnectChoices,
  firstSyncTick,
  FIRST_SYNC_POLL_MS,
  reconnectAction,
  rememberMailboxesBeforeConnect,
  shouldPollFirstSync,
  type ConnectProviderId,
} from "./lib/connect";
import { importPanelShows, importProgress, onboardingStage, sortingRow, syncBanners } from "./lib/onboarding";
import { reconnectSentence } from "./lib/reconnectBanner";
import { pickSettingsMailbox } from "./lib/mailboxSettings";
import { NO_DATE, folderLabel } from "./lib/utils";
import {
  attentionMailbox,
  ownAddresses,
  pooledMailboxes,
  removalMailbox,
  replyRecipients,
  storageMailbox,
} from "./lib/mailbox";
import { keepStorage, readStorageKept, withRemovalMeter } from "./lib/storage";
import { isSearchActive } from "./lib/searchFilters";
import { useLiveRefresh } from "@/lib/liveRefresh";
import { tasksLink } from "@/app/projects/lib/tasksRedirect";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { VIEW_TITLES } from "@/app/tasks/lib/viewTitles";

/** D99: the chat bar's one assistant replaces this app's chat scene. */
const ONE_ASSISTANT = shellChatOn();

export default function EmailPage() {
  const { isMobile } = useViewMode();

  // Desktop UI state
  const [leftOpen, setLeftOpen] = useState(true);
  const [listOpen, setListOpen] = useState(true);
  const [showAddModal, setShowAddModal] = useState(false);
  // The mailbox the disconnect dialog asks about. `null` closes the dialog.
  const [disconnecting, setDisconnecting] = useState<EmailAccount | null>(null);
  // The mailbox whose name and colour the member edits (EM-T8b).
  const [editingMailbox, setEditingMailbox] = useState<EmailAccount | null>(null);
  // "Import older mail" of an IMAP mailbox (task 5225).
  const [importingOlder, setImportingOlder] = useState<EmailAccount | null>(null);
  // The id of the mailbox that "Remove older mail from Metorite" acts on
  // (EM-T6e). The notice or the step that names a mailbox sets it, never the
  // selection (D3). `null` closes the dialog.
  const [removingId, setRemovingId] = useState<string | null>(null);
  // The mailboxes that the member keeps at the storage limit ("Keep it as it
  // is", D6). Ids only, from `localStorage`. Read once on the client: the
  // step draws only after the first account read, so no server render
  // shows it.
  const [storageKept, setStorageKept] = useState<string[]>(() => readStorageKept());

  // Mobile-specific state
  const [mobileView, setMobileView] = useState<"inbox" | "detail">("inbox");

  // Email Automation overlay (Assistant / Unsubscribe / Archive / Analytics)
  const [automationFeature, setAutomationFeature] =
    useState<AutomationFeature | null>(null);
  // YYYY-MM-DD. The guided setup's "Sort my imported mail" opens AI Settings
  // with "Process past emails" on this date (EM-T6d). The Rules tab reports
  // when it opened the dialog, and the page clears the date then. So a return
  // to the Rules tab does not open the dialog again (fix round 1, P2). Every
  // other way into an automation view clears it too.
  const [processPastFrom, setProcessPastFrom] = useState<string | null>(null);

  // EM-S11: "See what changed" opens AI Settings on History. The view reports
  // when it opened, and the page clears the request.
  const [sortHistory, setSortHistory] = useState(false);
  const [historySince, setHistorySince] = useState<string | null>(null);

  const { open: openDrawer, close: closeDrawer, isOpen: drawerOpen, shows: drawerShows } = useMobileDrawer();
  const [sheetTab, markSheetTab] = useSheetTab(drawerOpen, drawerShows);

  // ── Zustand store ──
  const {
    accounts,
    emails,
    emailsTotal,
    folders,
    accountsLoading,
    accountsLoaded,
    emailsLoading,
    loadingMore,
    backfilling,
    backfillExhausted,
    selectedAccountId,
    selectedFolder,
    selectedEmailId,
    selectedEmailOverride,
    searchQuery,
    searchFilters,
    composeOpen,
    composeDefaults,
    pendingSend,
    taskCaptureNotice,
    taskCapturePopupEmailId,
    taskCapturePopupAccountId,
    closeTaskCapturePopup,
    notifyTaskCaptured,
    pendingChatPrompt,
    error,
    sentDraftNotice,
    authErrors,
    fetchAccounts,
    refreshAccounts,
    fetchFolders,
    fetchEmails,
    loadMoreEmails,
    backfillOlder,
    selectAccount,
    setDefaultAccount,
    deleteAccount,
    selectFolder,
    selectEmail,
    openCompose,
    closeCompose,
    updateEmail,
    deleteEmail,
    triggerSync,
    syncStatus,
    sendEmail,
    softRefresh,
    replaceAccount,
    viewAll,
    selectAll,
    allFolderCounts,
    setInAllInboxes,
    connectProviders,
    fetchConnectProviders,
  } = useEmailStore();
  // The mailbox that the composer sends from: the mailbox of the mail a
  // reply answers, else the selected one (EM-T8a, D-EM-20). New mail in All
  // inboxes goes from the default mailbox (D-EM-20, D-EM-25).
  const defaultAccountId = accounts.find((a) => a.isDefault)?.id ?? null;
  const composeAccountId =
    composeDefaults?.accountId ||
    (viewAll ? defaultAccountId || selectedAccountId : selectedAccountId);

  // Automation acts on one mailbox, and All inboxes names none. So opening it
  // leaves All inboxes for the mailbox of the open mail, else the default, and
  // the switcher names it. The open mail stays open (EM-T8d review F4, F5).
  // The chat has its own All inboxes scope (EM-T8e-3), so it keeps the page in
  // All inboxes and gets `ALL_INBOXES` as its scope, never the hidden mailbox.
  useEffect(() => {
    if (!automationFeature || automationFeature === "chat" || !viewAll) return;
    const st = useEmailStore.getState();
    const open = st.selectedEmailOverride ?? st.emails.find((e) => e.id === st.selectedEmailId);
    const target = open?.accountId || defaultAccountId || st.selectedAccountId;
    if (!target) return;
    const keep = { selectedEmailId: st.selectedEmailId, selectedEmailOverride: st.selectedEmailOverride };
    st.selectAccount(target);
    if (open?.accountId === target) useEmailStore.setState(keep);
  }, [automationFeature, viewAll, defaultAccountId]);

  // Fetch on mount. The capability read of the connect flow runs beside the
  // account read (WS-17 EM-G8): the connect choices wait on it.
  useEffect(() => {
    fetchAccounts();
  }, [fetchAccounts]);
  useEffect(() => {
    void fetchConnectProviders();
  }, [fetchConnectProviders]);

  // /email?connect=1 opens the connect choices (the callback page's "Try
  // again" for a provider that is not live). With no mailbox, the empty state
  // already shows them.
  const connectParamRef = useRef(false);
  // /email?connect=1&provider=microsoft opens the range step of that
  // provider at once. The callback page's "Try again" sends it, because that
  // retry is a first connect and must carry the range (EM-T6d fix round 1).
  // The query is read once on the client. The provider counts only when the
  // capability read makes it live (EM-G8 item 2), and the connect choices
  // mount only after that read and the first account read settle, so no
  // server render shows them.
  const [rangeStepQuery, setRangeStepQuery] = useState<string>(() =>
    typeof window === "undefined" ? "" : window.location.search
  );
  const rangeStepProvider: ConnectProviderId | null = rangeStepProviderFrom(
    rangeStepQuery,
    liveProviders(connectProviders),
  );
  // The live set of the capability read, for the reconnect banner (EM-G8-f1).
  const liveConnect = liveProviders(connectProviders);
  // EM-S11b: the inbox line and the Email Cleaner name the same step.
  const signInStepOf = (account: EmailAccount, run: RunKind) =>
    sortSignInStep(reconnectAction(account, liveConnect), run);
  useEffect(() => {
    if (connectParamRef.current || accounts.length === 0) return;
    if (!wantsConnectChoices(window.location.search)) return;
    connectParamRef.current = true;
    setShowAddModal(true);
  }, [accounts.length]);

  // Deep link: /email?account=<id>&email=<id> opens a SPECIFIC message —
  // the link tasks put on email-origin items ("Open"), and the link the email
  // assistant cites (`lib/emailLink.ts`). The account param is consumed by the
  // store's initial-account pick. `<EmailDeepLink>` below reads the email
  // param, and again each time it changes while the page is open.

  // Fetch emails when account or folder changes
  useEffect(() => {
    if (selectedAccountId) {
      fetchEmails();
    }
  }, [selectedAccountId, selectedFolder, fetchEmails]);

  // Background auto-refresh: silently re-pull the current folder so changes the
  // assistant or upstream make (labels, drafts, new mail, archives) show up
  // without a manual reload. Pauses while the tab is hidden; refreshes the
  // moment the user returns to the tab. softRefresh no-ops past page 1.
  useEffect(() => {
    if (!selectedAccountId) return;
    const tick = () => {
      if (document.visibilityState === "visible") softRefresh();
    };
    const id = setInterval(tick, 20000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [selectedAccountId, softRefresh]);

  // Task #124: the assistant wrote to the mailbox (a draft, a label, a send).
  // Read the list now instead of at the next 20 s tick. The open thread has
  // its own listener in `EmailDetail`.
  useLiveRefresh(() => softRefresh(), "email");

  // Derived data
  const selectedAccount =accounts.find((a) => a.id === selectedAccountId) ?? null;
  // The count of the header in All inboxes. A separate mailbox is not in All
  // inboxes, so it does not count (EM-T8g-2 item 2).
  const pooledCount = pooledMailboxes(accounts).length;
  // The mailbox that the reconnect banner names: the selected one, or in All
  // inboxes the first mailbox that needs it, so a second mailbox cannot fail
  // out of sight (EM-T8d review). A separate mailbox counts too (EM-T8g-2).
  const attentionAccount = attentionMailbox({ viewAll, selectedAccountId, accounts, authErrors });
  // The guided setup of the mailbox in view, read ONCE for the storage step
  // and the rules step (EM-T6d, EM-T6e D6).
  const setupStage = selectedAccount
    ? onboardingStage(selectedAccount, { storageKept: storageKept.includes(selectedAccount.id) })
    : null;
  // The mailbox that the storage notice names (EM-T6e, D3): the one in view,
  // or in All inboxes the first pooled mailbox at the limit. The reconnect
  // banner wins, and so does the storage step of the setup.
  const storageAccount = storageMailbox({
    viewAll,
    selectedAccountId,
    accounts,
    attentionId: attentionAccount?.id ?? null,
    storageStepId: setupStage === "storage" ? selectedAccountId : null,
  });
  // The live store copy of the mailbox of the removal dialog. A disconnect
  // that takes the mailbox away closes the dialog. The page shortcuts read
  // this value, never `removingId` (review round 1).
  const removingAccount = removalMailbox(accounts, removingId);
  // The dialog of a mailbox that left the list draws nothing, so its
  // `onClose` never runs. Clear the id here, or a re-read that brings the
  // mailbox back would open the dialog again. This is the adjustment of
  // state during render that React documents. An effect would draw one
  // stale frame first, and the lint rule `set-state-in-effect` refuses it.
  if (removingId !== null && removingAccount === null) setRemovingId(null);
  // Prefer the loaded-list message; fall back to an out-of-list message opened
  // by id from a chat card (so "Open in inbox" works from any folder/view).
  const selectedEmail =
    emails.find((e) => e.id === selectedEmailId) ??
    (selectedEmailOverride?.id === selectedEmailId ? selectedEmailOverride : null);
  // D99: the page tells the one assistant which mailbox and which message
  // the member has open.
  const assistantFacts = useMemo(
    () =>
      ONE_ASSISTANT
        ? emailAssistantFacts({
            viewAll,
            account: accounts.find((a) => a.id === selectedAccountId) ?? null,
            email: selectedEmail,
          })
        : null,
    [viewAll, accounts, selectedAccountId, selectedEmail],
  );
  useAssistantFacts(assistantFacts);
  // Unread badge: for a real folder, count the mail that belongs to it; for a
  // pseudo-folder (All/Starred) or a search, the displayed list already spans
  // folders, so match against selectedFolder would count nothing — count every
  // unread row on screen instead.
  const countAllShown =
    !isRealFolder(selectedFolder) || isSearchActive(searchQuery, searchFilters);
  const unreadCount = emails.filter(
    (e) => (countAllShown || e.folder === selectedFolder) && !e.isRead
  ).length;
  // The provider can't page a pseudo-folder (there's no "all"/"starred" folder
  // to ask for older mail from), so never offer "load older" on those views.
  // "Load older" pages one mailbox, so All inboxes offers none (EM-T8d).
  const canBackfillFolder =
    !viewAll &&
    isRealFolder(selectedFolder) &&
    !backfillExhausted[backfillKey(selectedAccountId, selectedFolder)];
  // "processing" (the background rules/labels pipeline after H1) counts as busy
  // too, so the top-bar refresh button keeps spinning until it settles.
  const syncing = scopeBusy({ viewAll, selectedAccountId, accounts, syncStatus });

  // Reset mobile view when folder/account changes. A mail that "Open in
  // inbox" opened in its OWN mailbox switches the account too, and it keeps
  // the detail view: the override marks that case (EM-T8a review).
  useEffect(() => {
    if (useEmailStore.getState().selectedEmailOverride) return;
    setMobileView("inbox");
  }, [selectedFolder, selectedAccountId, viewAll]);

  // ── No mailbox yet ──
  // The empty state replaces the panes. There is no setup step for a member:
  // the deployment owns the Microsoft app (EM-T3b, spec §10.3).
  const surface = emailSurface({
    loaded: accountsLoaded,
    loading: accountsLoading,
    count: accounts.length,
  });
  const noAccounts = surface === "empty";

  // Tell the mobile bottom bar, so it hides the email tabs that would open
  // empty sheets (`cc-phone-bar`, MOB-12). Write holds the compose button
  // that the list toolbar drops on a phone.
  usePhoneBar({
    active: sheetTab,
    hide: noAccounts ? ["email-accounts", "email-automation", "email-compose", "email-ai"] : [],
  });

  // ── First sync ──
  // A new mailbox reports initial_sync_done=false until its first sync ends.
  // Re-read the accounts quietly until no account is pending. An errored
  // account is not pending (isFirstSyncPending), so a failed first sync stops
  // the poll and the reconnect banner takes over. A hidden tab makes no
  // request, and the poll ticks once when the tab comes back. The interval
  // stops when the page unmounts.
  const firstSyncPending = shouldPollFirstSync(accounts);
  // HIST-3 (task 5264): a run of older mail polls too, so its row counts up
  // and its end shows.
  const historyPending = accounts.some(historyRunning);
  // The mailbox in view draws the import panel, with the detail of its first
  // import. Each other import draws one row of the sync banner, in view or
  // not (EM-S9, §14.4.6). The banner leaves out the mailbox of the panel.
  const importPanelAccount =
    !viewAll && selectedAccount && importPanelShows(selectedAccount) ? selectedAccount : null;
  // EM-S11: the rules step draws the run of its own mailbox.
  const rulesStepFor = setupStage === "rules" ? selectedAccountId : null;
  const syncRows = syncBanners(accounts, importPanelAccount?.id ?? null, { rulesStep: rulesStepFor });
  // A run of the rules or a sweep polls too, so its row counts up.
  const {
    ends: sortEnds,
    dismiss: dismissSortEnd,
    expect: expectRun,
    awaiting: sweepAwaited,
  } = useSortRuns(accounts, refreshAccounts);
  const sortingPending = sweepAwaited || accounts.some((a) => a.rulesJob || a.sweepJob);
  const sortEndsShown = accounts.flatMap((account) =>
    RUN_KINDS.flatMap((run) => {
      const end = sortEnds.get(runKey(account.id, run));
      // A new run of the same kind hides its old end.
      return end && !runJob(account, run) ? [{ account, end }] : [];
    }),
  );
  // ── The mail history (HIST-3, task 5264, §14.4.5b) ──
  // The gate and the stored count of each mailbox. The extend act is on for
  // a mailbox only when HIST-2's route says so (`useMailHistory`).
  const mailHistory = useMailHistory(accounts);
  const [historyStopping, setHistoryStopping] = useState<ReadonlySet<string>>(() => new Set());
  // The mailboxes whose run the member stopped, so its end reads "stopped".
  const [historyStopped, setHistoryStopped] = useState<ReadonlySet<string>>(() => new Set());
  const [historyEndRows, setHistoryEndRows] = useState<{ id: string; kind: HistoryEndKind }[]>([]);
  // A run that ended between two reads of the list draws its end row. This
  // is the adjustment of state during render that React documents.
  const [historyBefore, setHistoryBefore] = useState(accounts);
  if (historyBefore !== accounts) {
    const ended = historyEnds(historyBefore, accounts, historyStopped);
    setHistoryBefore(accounts);
    if (ended.length > 0) {
      const ids = new Set(ended.map((e) => e.account.id));
      setHistoryEndRows((rows) => [
        ...rows.filter((r) => !ids.has(r.id)),
        ...ended.map((e) => ({ id: e.account.id, kind: e.kind })),
      ]);
    }
  }
  const historyEndsShown = historyEndRows.flatMap((r) => {
    const account = accounts.find((a) => a.id === r.id);
    // A new run of the same mailbox hides its old end.
    return account && !historyRunning(account) ? [{ account, kind: r.kind }] : [];
  });
  const stopHistory = useCallback(
    async (account: EmailAccount) => {
      setHistoryStopping((s) => new Set(s).add(account.id));
      try {
        await stopMailHistory(account.id);
        setHistoryStopped((s) => new Set(s).add(account.id));
      } catch {
        // 409: the run ended already. The re-read shows how.
      }
      await refreshAccounts();
      setHistoryStopping((s) => {
        const next = new Set(s);
        next.delete(account.id);
        return next;
      });
    },
    [refreshAccounts]
  );
  useEffect(() => {
    if (!firstSyncPending && !historyPending && !sortingPending) return;
    let cancelled = false;
    const tick = () =>
      void firstSyncTick({
        hidden: () => cancelled || document.hidden,
        before: () => useEmailStore.getState().accounts,
        refresh: refreshAccounts,
        selected: () => useEmailStore.getState().selectedAccountId,
        onFinished: (id) => {
          if (cancelled) return;
          void fetchFolders(id);
          void fetchEmails();
        },
      });
    const id = setInterval(tick, FIRST_SYNC_POLL_MS);
    const onVisible = () => {
      if (!document.hidden) tick();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [firstSyncPending, historyPending, sortingPending, refreshAccounts, fetchFolders, fetchEmails]);

  // ── Mobile drawer content builders ──

  // Two separate mobile drawers: "Inbox" shows accounts + folders only,
  // "Automation" shows the email-automation app list only.
  const accountsDrawerRef = useRef<React.ReactNode>(null);
  const automationDrawerRef = useRef<React.ReactNode>(null);

  const handleAccountSelect = useCallback(
    (id: string) => {
      selectAccount(id);
      setMobileView("inbox");
      closeDrawer();
    },
    [selectAccount, closeDrawer]
  );

  // All inboxes (EM-T8d, D-EM-22).
  const handleSelectAll = useCallback(() => {
    selectAll();
    setMobileView("inbox");
    closeDrawer();
  }, [selectAll, closeDrawer]);

  const handleFolderSelect = useCallback(
    (f: string) => {
      selectFolder(f);
      // Picking a folder is a "take me to my mail" signal — leave any open
      // automation scene (Assistant / Reply Zero / Chat / …) and show the inbox.
      setAutomationFeature(null);
      if (isMobile) {
        setMobileView("inbox");
        closeDrawer();
      }
    },
    [selectFolder, isMobile, closeDrawer]
  );

  const handleConnect = useCallback((provider: ConnectProviderId, loginHint?: string, importMonths?: number) => {
    // Navigate to the BFF, never straight at the gateway host. A top-level
    // navigation carries no Bearer and no X-User-Email (the session cookie is
    // on this origin, not api.*), so the gated authorize route 401s every
    // caller. api/email/oauth/[provider]/authorize runs server-side, attaches
    // the identity, and re-issues the provider redirect. Identity now comes
    // from the session on the server — never from a `user_email` parameter.
    //
    // `loginHint` is the mailbox address on a reconnect, so Microsoft opens
    // on the right account. It is a hint, never an identity (EM-T3a item 3).
    //
    // `importMonths` is the range of the first import, from the range step
    // (EM-T6d). The reconnect banner passes none, because a reconnect keeps
    // the range of the mailbox (D-EM-13).
    //
    // connectQuery uses URLSearchParams, which already percent-encodes —
    // don't pre-encode or redirect_after ends up double-encoded and the
    // callback treats it as a relative path (→ /email/oauth/https%3A%2F%2F… 404).
    const query = connectQuery(window.location.href, loginHint, importMonths);
    // An ADD (no hint) keeps the ids of the mailboxes, so the callback can
    // tell a mailbox that was already connected (EM-T8c, §11.6 case 2). A
    // deliberate reconnect names its mailbox and stores none.
    if (!loginHint) {
      rememberMailboxesBeforeConnect(useEmailStore.getState().accounts.map((a) => a.id));
    }
    window.location.href = `/api/email/oauth/${provider}/authorize?${query}`;
  }, []);

  const handleDisconnectRequest = useCallback(
    (account: EmailAccount) => {
      setDisconnecting(account);
      closeDrawer();
    },
    [closeDrawer]
  );

  // Rename and recolour a mailbox (EM-T8b, §11.7.2 item 5).
  const handleEditMailbox = useCallback(
    (account: EmailAccount) => {
      setEditingMailbox(account);
      closeDrawer();
    },
    [closeDrawer]
  );

  // The display label of ANOTHER mailbox can change with this one (§11.4: a
  // default steps aside for a chosen label), so the accounts are read again.
  const saveMailboxEdit = useCallback(
    async (id: string, edit: MailboxEdit): Promise<string | null> => {
      try {
        await updateEmailAccount(id, {
          ...(edit.label !== undefined ? { label: edit.label } : {}),
          colorSlot: edit.colorSlot,
        });
      } catch (e) {
        return e instanceof Error && e.message ? e.message : "The mailbox could not be saved.";
      }
      await refreshAccounts();
      return null;
    },
    [refreshAccounts]
  );

  const handleImportOlder = useCallback(
    (account: EmailAccount) => {
      setImportingOlder(account);
      closeDrawer();
    },
    [closeDrawer]
  );

  // The re-read shows `initialSyncDone` false, so the sync banner draws the
  // progress and the page polls until the import ends (task 5225).
  const importOlderMail = useCallback(
    async (id: string, months: number): Promise<string | null> => {
      try {
        await updateEmailAccount(id, { importMonths: months });
      } catch (e) {
        return e instanceof Error && e.message ? e.message : "The import could not start. Try again.";
      }
      await refreshAccounts();
      return null;
    },
    [refreshAccounts]
  );

  // HIST-3: the extend of the history form. The re-read shows the phase
  // `history`, so the banner draws the run and the page polls.
  const extendHistory = useCallback(
    async (id: string, body: { months: number } | { since: string }): Promise<string | null> => {
      try {
        await extendMailHistory(id, body);
      } catch (e) {
        return e instanceof Error && e.message ? e.message : "The import could not start. Try again.";
      }
      setHistoryEndRows((rows) => rows.filter((r) => r.id !== id));
      setHistoryStopped((s) => {
        const next = new Set(s);
        next.delete(id);
        return next;
      });
      await refreshAccounts();
      return null;
    },
    [refreshAccounts]
  );

  // "Keep separate" and "Show in All inboxes" (EM-T8g-2 item 1). The store
  // sends the PATCH, and in All inboxes it reads the list again.
  const toggleSeparate = useCallback(
    (id: string, pooled: boolean) => {
      void setInAllInboxes(id, pooled);
    },
    [setInAllInboxes]
  );

  const handleAddAccount = useCallback(() => {
    setShowAddModal(true);
  }, []);

  const handleOpenAutomation = useCallback(
    (feature: AutomationFeature) => {
      setProcessPastFrom(null);
      // D99: the one assistant replaces the email chat scene.
      if (feature === "chat" && ONE_ASSISTANT) {
        openAssistant();
        if (isMobile) closeDrawer();
        return;
      }
      setAutomationFeature(feature);
      if (isMobile) closeDrawer();
    },
    [isMobile, closeDrawer]
  );

  // The guided setup opens an automation view (EM-T6d). Only its "Sort my
  // imported mail" passes `pastFrom`, which opens Process past emails. The
  // Rules tab clears it through `onProcessPastOpened`.
  const openFromSetup = useCallback(
    (feature: AutomationFeature, pastFrom: string | null = null) => {
      setProcessPastFrom(pastFrom);
      setAutomationFeature(feature);
      if (isMobile) closeDrawer();
    },
    [isMobile, closeDrawer]
  );

  // HIST-3: "Process past emails" from the history dialog or from "What your
  // AI can read". It opens on the mailbox of the dialog, from the start of
  // its mail history, because imported older mail runs no rules until then.
  const processPastFor = useCallback(
    (account: EmailAccount) => {
      setImportingOlder(null);
      if (account.id !== selectedAccountId) selectAccount(account.id);
      openFromSetup("ai-settings", isoDay(currentStart(account, new Date())));
    },
    [selectedAccountId, selectAccount, openFromSetup]
  );

  // EM-S11: "See what changed" opens the History of the mailbox that ran, on
  // the rows from the start of that run (EM-S11b).
  const openSortHistory = useCallback(
    (account: EmailAccount, end: SortEnd) => {
      if (account.id !== selectedAccountId) selectAccount(account.id);
      setHistorySince("since" in end ? (end.since ?? null) : null);
      setSortHistory(true);
      openFromSetup("ai-settings");
    },
    [selectedAccountId, selectAccount, openFromSetup]
  );

  accountsDrawerRef.current = (
    <AccountSidebar
      accounts={accounts}
      selectedAccountId={selectedAccountId ?? ""}
      onAccountSelect={handleAccountSelect}
      folders={folders}
      selectedFolder={selectedFolder}
      onFolderSelect={handleFolderSelect}
      onAddAccount={handleAddAccount}
      onSetDefault={setDefaultAccount}
      onDisconnect={handleDisconnectRequest}
      onEditMailbox={handleEditMailbox}
      onImportOlder={handleImportOlder}
      historyLine={(a) => (mailHistory.on(a.id) ? historyLine(a, mailHistory.stats(a.id), new Date()) : null)}
      onToggleSeparate={toggleSeparate}
      viewAll={viewAll}
      folderSums={allFolderCounts}
      onSelectAll={handleSelectAll}
      showAutomation={false}
    />
  );

  automationDrawerRef.current = (
    <AccountSidebar
      accounts={accounts}
      selectedAccountId={selectedAccountId ?? ""}
      onAccountSelect={handleAccountSelect}
      folders={folders}
      selectedFolder={selectedFolder}
      onFolderSelect={handleFolderSelect}
      onSetDefault={setDefaultAccount}
      onOpenAutomation={handleOpenAutomation}
      activeAutomation={automationFeature}
      showMailbox={false}
    />
  );

  // Listen for bottom-nav tab events from AppShell MobileBottomNav.
  useEffect(() => {
    const handler = (e: Event) => {
      const tab = (e as CustomEvent<string>).detail;
      if (tab === "email-accounts" && accountsDrawerRef.current) {
        // "Mailboxes" — folders/labels only (no automation section).
        markSheetTab("email-accounts");
        openDrawer(accountsDrawerRef.current);
      } else if (tab === "email-automation" && automationDrawerRef.current) {
        // "Automation" — the email-automation app list.
        markSheetTab("email-automation");
        openDrawer(automationDrawerRef.current);
      } else if (tab === "email-compose") {
        // "Write" — the compose window. It holds the list toolbar's New button.
        closeDrawer();
        openCompose();
      } else if (tab === "email-ai" && ONE_ASSISTANT) {
        closeDrawer();
        openAssistant();
      } else if (tab === "email-ai") {
        // "AI Chat" — jump straight to the email chat agent (a full scene,
        // like Assistant / Reply Zero), not a bottom drawer.
        setAutomationFeature("chat");
        closeDrawer();
      }
    };
    window.addEventListener("cc-mobile-nav", handler);
    return () => window.removeEventListener("cc-mobile-nav", handler);
  }, [openDrawer, closeDrawer, markSheetTab, openCompose]);

  // Opening an email from a chat card (EmailToolCards) must leave any open
  // automation scene — the full-screen Chat otherwise covers the inbox so the
  // selected email never shows. On mobile, switch to the detail view + close
  // the chat drawer.
  useEffect(() => {
    const onOpen = () => {
      setAutomationFeature(null);
      if (isMobile) {
        setMobileView("detail");
        closeDrawer();
      }
    };
    // A link to a mailbox (the Reconnect row of the bell) shows its inbox.
    const onInbox = () => {
      setAutomationFeature(null);
      if (isMobile) {
        setMobileView("inbox");
        closeDrawer();
      }
    };
    window.addEventListener("cc-email-open", onOpen);
    window.addEventListener("cc-email-inbox", onInbox);
    return () => {
      window.removeEventListener("cc-email-open", onOpen);
      window.removeEventListener("cc-email-inbox", onInbox);
    };
  }, [isMobile, closeDrawer]);

  // When the Assistant "Fix" flow queues a chat prompt, surface the AI chat so
  // the prompt lands in its input. The chat is a full scene on both mobile and
  // desktop, so open it the same way.
  useEffect(() => {
    if (!pendingChatPrompt) return;
    closeDrawer();
    // D99: the prompt waits in the one assistant's composer instead.
    if (ONE_ASSISTANT) {
      openAssistant({ draft: pendingChatPrompt });
      useEmailStore.getState().setPendingChatPrompt(null);
      return;
    }
    setAutomationFeature("chat");
  }, [pendingChatPrompt, closeDrawer]);

  const handleEmailSelect = useCallback(
    (id: string) => {
      selectEmail(id);
      if (isMobile) setMobileView("detail");
    },
    [selectEmail, isMobile]
  );

  const handleToolbarAction = useCallback(
    (action: string, email: Email | null) => {
      if (!email) return;
      switch (action) {
        case "delete":
          deleteEmail(email.id);
          break;
        case "archive":
          updateEmail(email.id, { folder: "archive" });
          break;
        case "flag":
          updateEmail(email.id, { isFlagged: !email.isFlagged });
          break;
        case "mark-read":
          updateEmail(email.id, { isRead: true });
          break;
        // A reply and a forward send from the mailbox of the mail, never from
        // the selected view (EM-T8a, D-EM-19, edge case 25).
        case "reply": {
          const quoteSrc = email.bodyText || email.snippet || "";
          const accts = useEmailStore.getState().accounts;
          const { to } = replyRecipients(
            email, "reply", ownAddresses(accts),
            accts.find((a) => a.id === email.accountId)?.emailAddress);
          openCompose({
            accountId: email.accountId || undefined,
            to: to.join(", "),
            subject: email.subject.startsWith("Re:") ? email.subject : `Re: ${email.subject}`,
            quote: `On ${email.receivedAt ?? NO_DATE}, ${email.from.name} wrote:\n> ${quoteSrc.replace(/\n/g, "\n> ")}`,
            replyToMessageId: email.providerMessageId,
            kind: "reply",
          });
          break;
        }
        case "reply-all": {
          const quoteSrc = email.bodyText || email.snippet || "";
          // Each address of the member leaves the recipients (D-EM-27, MB-7).
          const accts = useEmailStore.getState().accounts;
          const { to, cc } = replyRecipients(
            email, "reply-all", ownAddresses(accts),
            accts.find((a) => a.id === email.accountId)?.emailAddress);
          openCompose({
            accountId: email.accountId || undefined,
            to: to.join(", "),
            cc: cc.length ? cc.join(", ") : undefined,
            subject: email.subject.startsWith("Re:") ? email.subject : `Re: ${email.subject}`,
            quote: `On ${email.receivedAt ?? NO_DATE}, ${email.from.name} wrote:\n> ${quoteSrc.replace(/\n/g, "\n> ")}`,
            replyToMessageId: email.providerMessageId,
            kind: "reply",
          });
          break;
        }
        case "forward": {
          const quoteSrc = email.bodyText || email.snippet || "";
          openCompose({
            accountId: email.accountId || undefined,
            to: "",
            subject: email.subject.startsWith("Fwd:") ? email.subject : `Fwd: ${email.subject}`,
            quote: `---------- Forwarded message ----------\nFrom: ${email.from.name} <${email.from.email}>\nDate: ${email.receivedAt ?? NO_DATE}\nSubject: ${email.subject}\n\n${quoteSrc}`,
            kind: "forward",
          });
          break;
        }
        // move, label - will need folder/label picker (future)
      }
    },
    [deleteEmail, updateEmail, openCompose]
  );

  const handleBack = () => setMobileView("inbox");

  // Mark done (task 3995): the gateway says whether this organization has it.
  const { enabled: canMarkDone, markDone } = useMarkDone();
  // Ctrl+Z reaches the acts of this app only (`UndoProvider`). With Mark done
  // off, Email puts nothing on the stack, so it claims no scope: a claim would
  // clear the history of the surface the member came from.
  const { setScope: setUndoScope } = useUndo();
  useEffect(() => {
    if (canMarkDone) setUndoScope("email");
  }, [canMarkDone, setUndoScope]);
  useEffect(() => {
    void useEmailStore.getState().fetchMarkDone();
  }, []);

  // ── Keyboard shortcuts (Gmail/Superhuman style) ──
  const navigateList = useCallback(
    (dir: 1 | -1) => {
      if (emails.length === 0) return;
      const idx = emails.findIndex((e) => e.id === selectedEmailId);
      const next =
        idx === -1 ? 0 : Math.min(emails.length - 1, Math.max(0, idx + dir));
      handleEmailSelect(emails[next].id);
    },
    [emails, selectedEmailId, handleEmailSelect]
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // ⌘K belongs to the shell's command bar (D89). This page never
      // listens for it.
      // Don't hijack typing, modifier combos, or when a modal owns the keys.
      const typing = isTypingTarget(e.target as HTMLElement | null);
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (composeOpen || showAddModal || noAccounts || disconnecting || editingMailbox || removingAccount) return;
      // An automation scene (Assistant / Chat / Email Cleaner / …) replaces the
      // inbox panes and owns its own shortcuts — don't act on the background
      // selectedEmail while one is open.
      if (automationFeature) return;

      const em = selectedEmail;
      switch (e.key) {
        case "c":
          e.preventDefault();
          openCompose();
          break;
        case "j":
          e.preventDefault();
          navigateList(1);
          break;
        case "k":
          e.preventDefault();
          navigateList(-1);
          break;
        case "r":
          if (em) { e.preventDefault(); handleToolbarAction("reply", em); }
          break;
        case "a":
          if (em) { e.preventDefault(); handleToolbarAction("reply-all", em); }
          break;
        case "f":
          if (em) { e.preventDefault(); handleToolbarAction("forward", em); }
          break;
        case "e":
          if (em) { e.preventDefault(); updateEmail(em.id, { folder: "archive" }); }
          break;
        case "s":
          if (em) { e.preventDefault(); updateEmail(em.id, { isStarred: !em.isStarred }); }
          break;
        case "u":
          if (em) { e.preventDefault(); updateEmail(em.id, { isRead: !em.isRead }); }
          break;
        case MARK_DONE_KEY:
          // A held key must not run down the list.
          if (em && canMarkDone && !e.repeat) { e.preventDefault(); void markDone([em]); }
          break;
        case "#":
        case "Delete":
          if (em) { e.preventDefault(); deleteEmail(em.id); }
          break;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    selectedEmail, navigateList, openCompose, handleToolbarAction,
    updateEmail, deleteEmail, composeOpen, showAddModal, noAccounts,
    disconnecting, editingMailbox, removingAccount, automationFeature,
    canMarkDone, markDone,
  ]);

  // ── Render ──

  if (noAccounts) {
    return (
      <ConnectEmptyState
        onConnect={(provider, importMonths) => handleConnect(provider, undefined, importMonths)}
        initialProvider={rangeStepProvider}
        availability={connectProviders}
        loadError={error}
        onRetry={() => void fetchAccounts()}
      />
    );
  }

  // `overflow-clip`, not `hidden`: a script cannot scroll a clip box, so no
  // reveal or focus in the panes can shift the email layout (owner report,
  // 2026-10-10).
  return (
    <div className="flex h-full w-full flex-col bg-background overflow-clip select-none" {...(DESIGN_REFRESH ? { "data-design-refresh": "email" } : {})}>
      {/* The reader of `?email=<id>`. `useSearchParams` needs a Suspense
          boundary, and this one holds only the reader, so the page still
          renders on the server. */}
      <Suspense fallback={null}>
        <EmailDeepLink ready={!!selectedAccountId} />
      </Suspense>
      {/* NS-1: the command bar's "Write an email" opens a new message, once
          the mailboxes it sends from have loaded. A filled job (NS-4b) brings
          its fields; the member checks them and sends. */}
      <ShellJob
        id="compose"
        ready={accounts.length > 0}
        onOpen={(f) =>
          openCompose({
            to: f.to ?? "",
            subject: f.subject ?? "",
            aiFilled: ["to", "subject"].filter((k) => !!f[k]),
          })
        }
      />
      {/* WS-51 S3: a row of the activity panel opens its chat in the email
          chat scene, which opens the asked chat once it has restored. */}
      <ShellJob
        id={OPEN_CHAT_JOB}
        ungated
        ready={surface !== "loading"}
        onOpen={(f) => {
          if (!f.session) return;
          // D99: an old link opens the chat in the one assistant.
          if (ONE_ASSISTANT) {
            openAssistant({ sessionId: f.session });
            return;
          }
          askRailSession("email-assistant", f.session);
          setAutomationFeature("chat");
          closeDrawer();
        }}
      />
      {/* ═══ The app's title bar (owner, 2026-10-10) ═══
          The accounts toggle, the app's name and the scope, then the app's
          tools at the right end. It spans the whole app, over the accounts
          rail too, and every Email scene keeps it. The list keeps its own
          header below: the folder, its unread count and the filter.
          On a phone the inbox draws its own compact bar further down, so
          this one shows there only over an automation or chat scene. */}
      {(!isMobile || automationFeature) && (
        <AppTopBar
          rail={{ open: leftOpen, onToggle: () => setLeftOpen((v) => !v), noun: "accounts" }}
          title="My Email"
          subtitle={
            viewAll ? (
              <>All inboxes · {pooledCount} mailboxes</>
            ) : selectedAccount && accounts.length > 1 ? (
              // The scope, for two or more mailboxes only (§11.4), as before.
              <>
                <MailboxChip account={selectedAccount} />{" "}
                {selectedAccount.emailAddress}
              </>
            ) : null
          }
          tools={
            <>
              {/* The list toggle only where there is a list: never over an
                  automation or chat scene, where it would do nothing. */}
              {automationFeature ? null : (
                <>
                  <IconBtn
                    icon={themedIcon("Columns2")}
                    label={listOpen ? "Hide email list" : "Show email list"}
                    onClick={() => setListOpen((v) => !v)}
                    active={listOpen}
                  />
                  <div className="w-px h-4 bg-border" />
                </>
              )}
              <MailboxActions selectedEmail={selectedEmail} />
            </>
          }
        />
      )}

      {/* `overflow-clip` for the reason the root gives (#824). */}
      <div className="flex min-h-0 flex-1 overflow-clip">
      {/* Loading overlay */}
      {surface === "loading" && (
        <div className="absolute inset-0 z-50 flex items-center justify-center bg-background/80">
          <div className="flex gap-2 items-center text-sm text-muted-foreground">
            <div className="w-4 h-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
            Loading accounts…
          </div>
        </div>
      )}

      {/* Error banner — only for non-onboarding errors */}
      {(sentDraftNotice || error) && accounts.length > 0 && (
        <div className="absolute top-2 left-1/2 -translate-x-1/2 z-50 bg-destructive text-destructive-foreground text-xs px-4 py-2 rounded-lg shadow-lg flex items-center gap-2">
          {/* An open notice never hides the error of a later act (task 7505). */}
          <span role="alert">
            {[...new Set([sentDraftNotice, error])].filter(Boolean).map((text) => (
              <span key={text} className="block">{text}</span>
            ))}
          </span>
          <button
            onClick={() => useEmailStore.getState().clearError()}
            className="underline hover:no-underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* ═══ DESKTOP: Left sidebar — accounts + folders ═══ */}
      {!isMobile && (
        <div
          className={`flex-shrink-0 border-r border-border glass:border-(color:--frame-line) transition-all duration-200 overflow-hidden ${
            leftOpen ? "w-56" : "w-0"
          }`}
        >
          {leftOpen && (
            <AccountSidebar
              accounts={accounts}
              selectedAccountId={selectedAccountId ?? ""}
              onAccountSelect={selectAccount}
              folders={folders.length > 0 ? folders : []}
              selectedFolder={selectedFolder}
              onFolderSelect={handleFolderSelect}
              onAddAccount={handleAddAccount}
              onSetDefault={setDefaultAccount}
              onDisconnect={handleDisconnectRequest}
              onEditMailbox={handleEditMailbox}
              onImportOlder={handleImportOlder}
              historyLine={(a) => (mailHistory.on(a.id) ? historyLine(a, mailHistory.stats(a.id), new Date()) : null)}
              onToggleSeparate={toggleSeparate}
              viewAll={viewAll}
              folderSums={allFolderCounts}
              onSelectAll={handleSelectAll}
              onOpenAutomation={handleOpenAutomation}
              activeAutomation={automationFeature}
            />
          )}
        </div>
      )}

      {/* ═══ Email Automation overlay (replaces panes, keeps left sidebar) ═══ */}
      {automationFeature === "chat" ? (
        // Chat is a full scene (like Assistant / Reply Zero), not a side rail.
        <div className="flex-1 min-w-0 overflow-hidden">
          <EmailAssistantChat
            pageScope={viewAll ? ALL_INBOXES : selectedAccountId}
            selectedEmailId={selectedEmailId}
            onClose={() => setAutomationFeature(null)}
          />
        </div>
      ) : automationFeature ? (
        <div className="flex-1 min-w-0 overflow-hidden">
          <AutomationView
            feature={automationFeature}
            accountId={selectedAccountId}
            accounts={accounts}
            onPickMailbox={(id) => {
              // The header picker (EM-T8f-2, MB-11). It selects through the
              // store, because RulesTab reads the folders of the selected
              // mailbox. The Process past date belongs to the mailbox of the
              // setup, so a pick clears it.
              pickSettingsMailbox(id, {
                accounts,
                current: selectedAccountId,
                selectAccount,
                clearProcessPastFrom: () => setProcessPastFrom(null),
              });
            }}
            selectedEmailId={selectedEmailId}
            onClose={() => setAutomationFeature(null)}
            onArchived={fetchEmails}
            onNavigate={(feature) => {
              setProcessPastFrom(null);
              setAutomationFeature(feature);
            }}
            processPastFrom={processPastFrom}
            onProcessPastOpened={() => setProcessPastFrom(null)}
            onProcessPast={processPastFor}
            mailHistory={mailHistory}
            onExtendHistory={extendHistory}
            openHistory={sortHistory}
            historySince={historySince}
            onHistoryOpened={() => setSortHistory(false)}
            onPastRunStarted={() => void refreshAccounts()}
            onSweepStarted={(id) => {
              expectRun(id, "sweep");
              void refreshAccounts();
            }}
            signInStep={selectedAccount ? signInStepOf(selectedAccount, "rules") : undefined}
            sweepSignInStep={selectedAccount ? signInStepOf(selectedAccount, "sweep") : undefined}
            onOpenEmail={(id) => {
              // A dashboard row navigates to its conversation: fetch/select the
              // message (it may live outside the loaded folder) and drop back
              // to the mailbox so the reading pane is visible.
              useEmailStore.getState().openEmailById(id);
              setAutomationFeature(null);
            }}
            onFilterLabel={(label) => {
              // Category chip → the inbox filtered to that label (same path a
              // label chip in the list uses), dropping back to the mailbox.
              // A label belongs to the mailbox of the dashboard, so All inboxes
              // opens that mailbox first (EM-T8d review).
              const st = useEmailStore.getState();
              if (st.viewAll && st.selectedAccountId) st.selectAccount(st.selectedAccountId);
              useEmailStore.getState().selectLabel(label);
              setAutomationFeature(null);
            }}
            onFilterSender={(email) => {
              // Noisy-sender row → the mailbox filtered to that sender, so the
              // user can triage/unsubscribe from the actual mail.
              useEmailStore
                .getState()
                .setSearchFilters([{ kind: "from", value: email }]);
              setAutomationFeature(null);
            }}
            onDraftReply={async (id) => {
              // ✍️ on a needs-reply row: open the thread, then hand the viewer a
              // "reply-ai" command so it opens the composer AND drafts a reply.
              // openEmailById is awaited so the message is loaded before the
              // command fires (the viewer binds its reply handler to the open
              // message). openEmailById clears viewerCommand, so it must be set
              // after the await, not before.
              await useEmailStore.getState().openEmailById(id);
              setAutomationFeature(null);
              useEmailStore.getState().setViewerCommand("reply-ai");
            }}
            onNudge={async (id) => {
              // 🔔 on a waiting-on-them row: same flow as a draft, but the
              // "nudge" command opens a reply-all and seeds a follow-up prompt.
              await useEmailStore.getState().openEmailById(id);
              setAutomationFeature(null);
              useEmailStore.getState().setViewerCommand("nudge");
            }}
          />
        </div>
      ) : (
      <>
      {/* ═══ Main area ═══ */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* ── DESKTOP: the list's header ──
            The folder, its unread count and the list filter. A PANE header
            under the app's title bar, so the folder is an h2. The two side
            tracks are basis-0 and grow, so the filter sits on the true centre
            of the list and the reading pane. The filter is the only track
            that shrinks, so it gives way rather than overlap. */}
        {!isMobile && (
          <div data-email-list-header className="flex items-center gap-3 px-3 py-2 border-b border-border flex-shrink-0 bg-card">
            <div className="flex items-center gap-1.5 flex-1 basis-0 min-w-0">
              <h2 className="text-sm font-medium text-foreground truncate">
                {folderLabel(selectedFolder)}
              </h2>
              {unreadCount > 0 && (
                <span className="text-[10px] px-1.5 py-0.5 bg-primary/15 text-primary rounded-full flex-shrink-0">
                  {unreadCount} unread
                </span>
              )}
            </div>

            <div className="flex justify-center flex-shrink min-w-0">
              <SearchBar />
            </div>

            <div className="flex-1 basis-0" aria-hidden />
          </div>
        )}

        {/* ── MOBILE: detail top bar (back button) ── */}
        {isMobile && mobileView === "detail" && selectedEmail && (
          <div className="flex items-center gap-2 px-2 py-2 border-b border-border flex-shrink-0 bg-card">
            <Button variant="ghost" size="icon-sm" radius="keep" layout="" onClick={handleBack} aria-label="Back to inbox" className="rounded">
              <AppIcon name="ArrowLeft" size={16} />
            </Button>
            <div className="flex-1 min-w-0">
              <div className="text-xs font-medium text-foreground truncate">
                {selectedEmail.subject}
              </div>
              <div className="text-[10px] text-muted-foreground truncate">
                {selectedEmail.from.name}
              </div>
            </div>
          </div>
        )}

        {/* ── MOBILE: the inbox's compact title bar ──
            The one bar of the phone (`AppTopBar`, round 2). Its title is what
            you are looking at, the folder, and a tap opens the mailboxes.
            The scope line and the unread count follow it. */}
        {isMobile && mobileView === "inbox" && (
          <AppTopBar
            compact
            title={
              <button
                onClick={() => {
                  window.dispatchEvent(
                    new CustomEvent("cc-mobile-nav", { detail: "email-accounts" })
                  );
                }}
                className="inline-flex max-w-full items-center gap-2 align-middle hover:opacity-80 transition-opacity"
              >
                {/* `aria-hidden`: the mark is decoration, so the heading
                    reads "Inbox", never "AInbox" (round 3). */}
                <span aria-hidden data-mailbox-mark className="flex shrink-0">
                  {viewAll ? (
                    <span className="flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full border border-border bg-muted text-muted-foreground">
                      <AppIcon name="Inbox" size={12} />
                    </span>
                  ) : selectedAccount ? (
                    <MailboxAvatar account={selectedAccount} />
                  ) : null}
                </span>
                <span className="truncate">{folderLabel(selectedFolder)}</span>
              </button>
            }
            subtitle={viewAll ? `All inboxes · ${pooledCount} mailboxes` : selectedAccount?.emailAddress}
            tools={
              <>
                {unreadCount > 0 && (
                  <span className="text-[10px] px-1.5 py-0.5 bg-primary/15 text-primary rounded-full">
                    {unreadCount} unread
                  </span>
                )}
                <Button variant="ghost" size="icon-sm" layout="" onClick={() => useEmailStore.getState().syncScope()} disabled={!selectedAccountId || syncing} aria-label="Refresh" title="Refresh">
                  <AppIcon name="RefreshCw" size={16} className={syncing ? "animate-spin" : ""} />
                </Button>
              </>
            }
          />
        )}

        {/* ── MOBILE: search ──
            Its own row: the top bar has no room to centre a scope dropdown,
            pills and an input beside the account chip. */}
        {isMobile && mobileView === "inbox" && (
          <div className="px-3 py-2 border-b border-border flex-shrink-0 bg-card">
            <SearchBar />
          </div>
        )}

        {/* ── Reconnect banner: account auth/sync is failing ──
            In All inboxes it names the first mailbox that needs it, so a
            second mailbox cannot fail out of sight (EM-T8d review). */}
        {attentionAccount && (() => {
          // EM-G8-f1: a Gmail mailbox gets no button while the capability
          // read says Gmail is not live. Outlook keeps its button.
          const action = reconnectAction(attentionAccount, liveConnect);
          return (
          <div className="flex items-start gap-2 px-3 py-2 border-b border-warning/30 bg-warning/10 flex-shrink-0">
            <AppIcon name="AlertCircle" size={14} className="text-warning mt-0.5 flex-shrink-0" />
            <div className="flex-1 min-w-0">
              {attentionAccount.needsReconnect ? (
                // Task 4211: a failed sign-in gets one plain sentence, with
                // the cause and the day. The raw sync error stays out.
                <p className="text-xs text-foreground break-words">
                  {reconnectSentence(attentionAccount, { canReconnect: action.kind === "button" })}
                </p>
              ) : (
                <>
                  <p className="text-xs text-foreground">
                    <span className="font-medium">{attentionAccount.emailAddress}</span>{" "}can&apos;t
                    reach the provider — message bodies, folders and statuses may be stale.
                  </p>
                  <p className="text-[11px] text-muted-foreground mt-0.5 truncate">
                    {attentionAccount.syncError || authErrors[attentionAccount.id] || "The connection may have expired. Reconnect to restore full access."}
                  </p>
                </>
              )}
            </div>
            {(() => {
              if (action.kind !== "button") {
                return (
                  <span className="text-[11px] text-muted-foreground flex-shrink-0 max-w-[40%]">
                    {action.text}
                  </span>
                );
              }
              return (
                <Button
                  variant="secondary"
                  size="sm"
                  icon="RefreshCw"
                  className="flex-shrink-0"
                  onClick={() => handleConnect(action.provider, attentionAccount.emailAddress)}
                >
                  {action.label}
                </Button>
              );
            })()}
          </div>
          );
        })()}

        {/* ── The sync banner (EM-S9, §14.4.6, D-EM-58) ──
            One row for each mailbox whose import runs, with its chip and a
            percent or a count. A row goes away when its phase ends. */}
        <SyncBanner
          rows={syncRows}
          onStop={(a) => void stopHistory(a)}
          stopping={historyStopping}
          ends={historyEndsShown}
          onStorage={(a) => setRemovingId(a.id)}
          onDismissEnd={(a) => setHistoryEndRows((rows) => rows.filter((r) => r.id !== a.id))}
          sortEnds={sortEndsShown}
          onSortHistory={openSortHistory}
          onDismissSortEnd={(a, end) => dismissSortEnd(a.id, endRun(end))}
          signInStepFor={(a, end) => signInStepOf(a, endRun(end))}
        />

        {/* ── Storage notice (EM-T6e, D2 and D3) ──
            Below the reconnect banner, which wins for its own mailbox. The
            action opens the dialog for the mailbox that the notice NAMES. */}
        {storageAccount && (
          <StorageNotice
            // A prefix: the rules step beside it keys on the bare id, and
            // after "Keep it as it is" both draw for one mailbox.
            key={`storage-notice-${storageAccount.id}`}
            account={storageAccount}
            named={accounts.length > 1}
            onRemove={() => setRemovingId(storageAccount.id)}
          />
        )}

        {/* ── Auto-run notice (task 2267, EM-G11c2) ──
            For the Gmail mailbox in view that has an enabled rule and no
            stored Auto-run choice. The rules step shows its own switch, so
            the notice waits until the setup ends. */}
        {selectedAccount && selectedAccount.provider === "gmail" && setupStage !== "rules" && (
          <AutoRunNotice key={`auto-run-notice-${selectedAccount.id}`} account={selectedAccount} />
        )}

        {/* ── The first import of the mailbox in view ──
            The panel draws only when the gateway reports progress
            (`import_phase`, EM-T6b). The sync banner names each other
            import. */}
        {importPanelAccount && (
          <OnboardingPanel
            key={importPanelAccount.id}
            address={importPanelAccount.emailAddress}
            mailbox={accounts.length > 1 ? importPanelAccount : undefined}
            progress={importProgress(importPanelAccount, { now: new Date() })}
          />
        )}

        {/* ── The storage step of the guided setup (EM-T6e, D6) ──
            For the mailbox in view, when its import stopped at the limit and
            the meter is still at it. "Keep it as it is" moves it on to the
            rules step. Not a modal. */}
        {selectedAccount && setupStage === "storage" && (
          <StorageStep
            key={`storage-step-${selectedAccount.id}`}
            account={selectedAccount}
            named={accounts.length > 1}
            onRemove={() => setRemovingId(selectedAccount.id)}
            onKeep={() => setStorageKept(keepStorage(selectedAccount.id))}
          />
        )}

        {/* ── The rules step of the guided setup (EM-T6d items 8 to 11) ──
            For the mailbox in view, once its import ended. Not a modal. */}
        {selectedAccount && setupStage === "rules" && (
          <OnboardingRulesStep
            key={selectedAccount.id}
            account={selectedAccount}
            onOpenAutomation={openFromSetup}
            onFinished={(updated) => {
              // The server's copy first, so a failed re-read cannot bring
              // the setup back (fix round 1, P3).
              replaceAccount(updated);
              void refreshAccounts();
            }}
            sorting={selectedAccount.rulesJob ? sortingRow(selectedAccount) : null}
            mailboxes={accounts}
          />
        )}

        {/* ── Unified action toolbar — spans the list + viewer columns, just
            below the top bar (desktop only; mobile keeps per-view toolbars). ── */}
        {!isMobile && <EmailToolbar />}

        {/* ── Quick-filter chips — one-click triage buckets (Needs reply,
            Follow-up, Newsletter, …) that replaced the old Rapid Inbox view.
            Hidden on the mobile detail screen (no list to filter there). ── */}
        {(!isMobile || mobileView === "inbox") && <QuickFilters />}

        {/* ── Content: email list + detail ── */}
        <div className="flex-1 flex min-w-0 overflow-hidden" {...(DESIGN_REFRESH ? { "data-rf-mail-panes": isMobile ? "phone" : "desk" } : {})}>
          {/* DESKTOP: email list pane */}
          {!isMobile && (
            <div
              className={`flex-shrink-0 border-r border-border glass:border-(color:--frame-line) transition-all duration-200 overflow-hidden ${
                listOpen ? "w-96" : "w-0"
              }`}
              {...(DESIGN_REFRESH ? { "data-rf-mail-pane": listOpen ? "list" : "list-off" } : {})}
            >
              {listOpen && (
                <EmailList
                  emails={emails}
                  selectedId={selectedEmailId}
                  onSelect={handleEmailSelect}
                  onCompose={() => openCompose()}
                  onToolbarAction={handleToolbarAction}
                  loading={emailsLoading}
                  total={emailsTotal}
                  onLoadMore={loadMoreEmails}
                  loadingMore={loadingMore}
                  onBackfill={backfillOlder}
                  backfilling={backfilling}
                  canBackfill={canBackfillFolder}
                />
              )}
            </div>
          )}

          {/* MOBILE: email list (full width) */}
          {isMobile && mobileView === "inbox" && (
            <div className="flex-1 min-w-0 overflow-y-auto">
              <EmailList
                emails={emails}
                selectedId={selectedEmailId}
                onSelect={handleEmailSelect}
                onCompose={() => openCompose()}
                onToolbarAction={handleToolbarAction}
                loading={emailsLoading}
                total={emailsTotal}
                onLoadMore={loadMoreEmails}
                loadingMore={loadingMore}
                onBackfill={backfillOlder}
                backfilling={backfilling}
                canBackfill={canBackfillFolder}
              />
            </div>
          )}

          {/* MOBILE: email detail (full width) */}
          {isMobile && mobileView === "detail" && (
            <div className="flex-1 min-w-0 overflow-y-auto">
              <EmailDetail email={selectedEmail} />
            </div>
          )}

          {/* DESKTOP: email detail pane */}
          {!isMobile && (
            <div className="flex-1 min-w-0 overflow-hidden" {...(DESIGN_REFRESH ? { "data-rf-mail-pane": "reader" } : {})}>
              <EmailDetail email={selectedEmail} />
            </div>
          )}
        </div>
      </div>

      </>
      )}

      </div>

      {/* Add-to-Tasks clarify popup */}
      {taskCapturePopupEmailId && (() => {
        const popupEmail = emails.find((e) => e.id === taskCapturePopupEmailId);
        const acctId = taskCapturePopupAccountId ?? popupEmail?.accountId ?? selectedAccountId;
        if (!acctId) return null;
        return (
          <TaskCaptureModal
            accountId={acctId}
            emailId={taskCapturePopupEmailId}
            onClose={closeTaskCapturePopup}
            onCaptured={notifyTaskCaptured}
          />
        );
      })()}

      {/* Captured-to-Tasks toast */}
      {taskCaptureNotice && (() => {
        const n = taskCaptureNotice;
        // A non-created notice with no task title is a plain message (draft/
        // error), not an "already in Tasks" idempotent hit.
        const isMessage = !n.created && !n.title.includes("“") &&
          (n.title.startsWith("Could not") || n.title.startsWith("Save"));
        // Friendly disposition label + why-it's-that.
        const dispLabel: Record<string, string> = {
          WAITING: n.assigneeName ? `Delegated to ${n.assigneeName}` : "Follow-up",
          NEXT: VIEW_TITLES.next,
          CALENDAR: "Scheduled",
          SOMEDAY: VIEW_TITLES.someday,
          INBOX: VIEW_TITLES.inbox,
        };
        const disp = n.disposition ? dispLabel[n.disposition] : null;
        const due = n.dueAt
          ? new Date(n.dueAt).toLocaleDateString(undefined, {
              month: "short", day: "numeric",
            })
          : null;
        return (
          <div className="fixed bottom-[calc(var(--phone-bar-h)+1rem)] sm:bottom-4 left-1/2 -translate-x-1/2 z-[80] flex items-center gap-3 bg-card border border-border shadow-xl rounded-lg px-4 py-2.5 text-xs">
            <span className="text-foreground">
              {isMessage ? (
                n.title
              ) : n.created ? (
                <>Captured to My work: &ldquo;{n.title}&rdquo;</>
              ) : (
                <>Already in My work: &ldquo;{n.title}&rdquo;</>
              )}
            </span>
            {n.created && disp && (
              <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 text-primary px-2 py-0.5 font-medium">
                {disp}
                {due ? ` · due ${due}` : ""}
              </span>
            )}
            <a href={tasksLink("/tasks")} className="text-primary font-medium hover:opacity-80">
              Open My work
            </a>
            <button
              onClick={() => useEmailStore.getState().clearTaskCaptureNotice()}
              className="text-muted-foreground hover:text-foreground"
              aria-label="Dismiss"
            >
              ×
            </button>
          </div>
        );
      })()}

      {/* Undo-send toast — on mobile, sits above the fixed bottom nav bar */}
      {pendingSend && (
        <div className="fixed bottom-[calc(var(--phone-bar-h)+1rem)] sm:bottom-4 left-1/2 -translate-x-1/2 z-[80] flex items-center gap-3 bg-card border border-border shadow-xl rounded-lg px-4 py-2.5 text-xs">
          <span className="text-foreground">Sending message…</span>
          <button
            onClick={() => useEmailStore.getState().undoSend()}
            className="text-primary font-medium hover:opacity-80"
          >
            Undo
          </button>
        </div>
      )}

      <ComposePanel
        open={composeOpen}
        onClose={closeCompose}
        accountId={composeAccountId ?? ""}
        defaultFromId={composeDefaults?.fromAccountId}
        onSend={async (params) => {
          // The From row of the composer chose the mailbox (EM-T8c).
          const sender = params.accountId || composeAccountId;
          if (!sender) return;
          await sendEmail({ ...params, accountId: sender });
        }}
        defaultTo={composeDefaults?.to}
        defaultSubject={composeDefaults?.subject}
        defaultCc={composeDefaults?.cc}
        replyToBody={composeDefaults?.replyToBody}
        kind={composeDefaults?.kind}
        keptBody={composeDefaults?.keptBody}
        unsavedEdit={composeDefaults?.unsavedEdit}
        aiFilled={composeDefaults?.aiFilled}
        handOver={composeDefaults?.handOver}
        storedFiles={composeDefaults?.storedFiles}
        quote={composeDefaults?.quote}
        replyToMessageId={composeDefaults?.replyToMessageId}
        messageId={composeDefaults?.messageId}
        initialAttachments={composeDefaults?.attachments}
        initialArtifacts={composeDefaults?.artifacts}
        initialSendError={composeDefaults?.sendError}
      />

      {/* Add a mailbox — the same choices as the empty state */}
      <Modal
        open={showAddModal}
        onClose={() => {
          setShowAddModal(false);
          // The next "Add account" opens the list, not the retry's step.
          setRangeStepQuery("");
        }}
        title="Connect a mailbox"
        icon="Mail"
        size="sm"
      >
        <div className="px-3 py-3">
          <ConnectChoices
            initialProvider={rangeStepProvider}
            onConnect={(provider, importMonths) => {
              setShowAddModal(false);
              handleConnect(provider, undefined, importMonths);
            }}
            onDone={() => setShowAddModal(false)}
            availability={connectProviders}
          />
        </div>
      </Modal>

      <MailboxEditDialog
        account={editingMailbox}
        onSave={saveMailboxEdit}
        onClose={() => setEditingMailbox(null)}
      />

      <ImportOlderMailDialog
        account={importingOlder}
        onImport={importOlderMail}
        onClose={() => setImportingOlder(null)}
        history={
          importingOlder && mailHistory.on(importingOlder.id)
            ? {
                stats: mailHistory.stats(importingOlder.id),
                onExtend: extendHistory,
                onProcessPast: processPastFor,
              }
            : null
        }
      />

      {/* "Remove older mail from Metorite" (EM-T6e). Both routes take the id
          of the mailbox that the notice or the step named (D3). */}
      <RemoveOlderMailDialog
        account={removingAccount}
        named={accounts.length > 1}
        onClose={() => setRemovingId(null)}
        onRemoved={(id, result) => {
          // The meter of the answer first, so a failed re-read still shows
          // it (A14). The store is read at call time, because a removal can
          // run for two minutes and the list can change meanwhile.
          const current = useEmailStore.getState().accounts.find((a) => a.id === id);
          if (current) replaceAccount(withRemovalMeter(current, result));
          void refreshAccounts();
        }}
        onRefresh={async (id) => (await refreshAccounts())?.find((a) => a.id === id) ?? null}
      />

      <DisconnectDialog
        account={disconnecting}
        accounts={accounts}
        onDisconnect={deleteAccount}
        onClose={() => setDisconnecting(null)}
      />
    </div>
  );
}

function IconBtn({
  icon: Icon,
  label,
  onClick,
  active,
}: {
  icon: React.ElementType;
  label: string;
  onClick: () => void;
  active?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      title={label}
      className={`p-1.5 rounded transition-colors ${
        active === false
          ? "text-muted-foreground hover:text-foreground hover:bg-secondary"
          : active
            ? "text-primary bg-primary/10 hover:bg-primary/15"
            : "text-muted-foreground hover:text-foreground hover:bg-secondary"
      }`}
    >
      <Icon size={15} />
    </button>
  );
}
