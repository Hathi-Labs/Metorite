"use client";

/**
 * The Connections view: every connection the company holds, in one list.
 *
 * The gateway builds the rows (`GET /integrations/connections`, IN-1). This
 * view filters them by app and status, opens one in a side panel, and runs the
 * acts the console owns: Disconnect, the MCP Test and the MCP "always
 * confirm" switch (H-300). Setup stays in the owning app (spec §3.1), so
 * every other action is a link.
 *
 * A 404 from the list route means the read model is not deployed yet. The
 * view then shows a line and the API keys view, so the page is never blank.
 *
 * ACC-2 (task 3988): each MCP and API row of the organization also shows "Who
 * can use". The control draws only when `GET /admin/integration-access`
 * answers. For an org off the flag (404) and for a viewer with no right (403)
 * nothing of it draws. `WhoCanUse.tsx` holds the parts. On a cold load the
 * list keeps its skeleton until the rules answer, for `ACCESS_WAIT_MS` at
 * most, so no row grows under the pointer.
 *
 * INT-UX (§3.10): a catalog card sends the browser to `?server=<name>`, and
 * this view opens that row. With `&signin=1` it also opens the one consent
 * dialog, and `&own=1` opens its "Use your own app" section.
 *
 * WS-54 IN-8c (D98): Connect and Reconnect of an OAuth MCP server open a
 * dialog first. It says that the connection acts as this admin for the
 * agents of every member. Its confirm asks the BFF for the consent URL, and
 * the browser goes there. The gateway sends the browser back to
 * `?mcp_connected=` or `?mcp_connect_error=`, and this view shows a toast and
 * clears the query.
 *
 * WS-20 WA-C4b: a company WhatsApp number whose sign-in Meta refused offers
 * "Connect again", which opens `WhatsAppReconnectDialog` with one token field.
 */

import { useRouter, useSearchParams } from "next/navigation";
import { usesOwnApp } from "../lib/catalog";
import { useEffect, useMemo, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import { GitHubAppReturn } from "@/components/GitHubAppConnect";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import FilterPills from "@/components/FilterPills";
import { useToast } from "@/components/ui/Toast";
import { invalidate } from "@/lib/dataCache";
import { useCachedResource } from "@/lib/useCachedResource";

import { ACCESS_KEY, clearAccessRule } from "../lib/accessSave";
import * as api from "../lib/api";
import { useGrantRefusal } from "../lib/grantRefusal";
import {
  appPills,
  companyNumberCopy,
  companyNumberToReconnect,
  connectDialogCopy,
  consentReturn,
  GRANT_REFUSED,
  disconnectCopy,
  disconnectFailure,
  filterConnections,
  heldSwitches,
  keyPanelService,
  mcpConnect,
  mcpName,
  numberAgainNote,
  serverToOpen,
  OWN_APP_NEEDED,
  ownClientBody,
  rowLabel,
  statusPills,
  switchesSavedText,
  testMessage,
  type AppFilter,
  type Connection,
  type HeldSwitches,
  type McpOAuthClient,
  type McpSwitches,
  type OwnAppInput,
  type StatusFilter,
  openAppLabel,
} from "../lib/connections";
import {
  ACCESS_WAIT_MS,
  CLEAR_CHANGED,
  RULE_GONE,
  SAVE_FAILED,
  clearCopy,
  ruleKnown,
  rowRule,
  savedTitle,
  unmatchedRules,
  waitsForRules,
  type AccessItem,
} from "../lib/whoCanUse";
import { SALESFORCE_PROVIDER, hasConsent, startErrorText, type ResultCard } from "../lib/apiConnect";
import { connectResultCard, mcpCardProvider, resultCardEnabled } from "../lib/connectResult";
import { mcpCatalog } from "@/lib/connectors";
import { ApiConnectReturn, ConnectApiModal, ConnectResultCardView } from "./ApiConnect";
import { McpOwnAppFields } from "./McpOwnApp";
import ApiKeysView, { BOOKS_STATUS_KEY } from "./ApiKeysView";
import CalendarConnectionsGroup from "./CalendarConnectionsGroup";
import ConnectionList from "./ConnectionList";
import ConnectionSheet from "./ConnectionSheet";
import WhatsAppReconnectDialog from "./WhatsAppReconnectDialog";
import WhoCanUseDialog, { AccessNotice, UnmatchedRules, WhoCanUseRow } from "./WhoCanUse";
import { viewHref } from "../lib/views";
import { hasUsersList, usersKey, usersStatus } from "../lib/usedBy";
import { productName } from "@/lib/brand";
import { needsKey } from "@/lib/shell/needs";
import { mcpBriefKey, mcpUseKey, panelRead } from "../lib/mcpUse";

export const CONNECTIONS_KEY = "integrations:connections";

/** Wake every watcher of the list after a write. */
export function invalidateConnections(): void {
  invalidate("integrations:");
}

/**
 * Wake only the watchers of the list itself (task 5868). The guide dialog
 * calls it every few seconds while it waits, so it must not re-read the
 * other `integrations:` keys of the page on each tick.
 */
export function refreshConnectionsList(): void {
  invalidate((key) => key === CONNECTIONS_KEY);
}

export default function ConnectionsView({
  canManage,
  catalog = false,
  shellWaits = false,
  guideOn = false,
  onLinkReconnect,
  onAddOffice,
  onOpenKey,
  onAddApi,
}: {
  canManage: boolean;
  /** INT-SHAPE rung 2: a key row opens the key panel of its service. The page passes it with the catalog on. */
  onOpenKey?: (service: string) => void;
  /** Open the form of an API that the catalog does not hold. */
  onAddApi?: () => void;
  /** LCJ-6: the page opens the pairing dialog for another office, while the link flag is on. */
  onAddOffice?: (name: string) => void;
  /** INT-UX: the page passes the shell switch. With it, Browse is the home. */
  catalog?: boolean;
  /** INT-SHAPE: the shell read did not answer yet, so `catalog` is not known. */
  shellWaits?: boolean;
  /** LCJ-5: the connect guide is on (`connect_guide` and `link_connectors`). */
  guideOn?: boolean;
  /** LCJ-5: "Connect again" of a link row. The page opens the guide dialog on the code step. */
  onLinkReconnect?: (row: Connection) => void;
}) {
  const router = useRouter();
  const toast = useToast();
  const res = useCachedResource(CONNECTIONS_KEY, api.getConnections);
  const [app, setApp] = useState<AppFilter>("all");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [savingConfirm, setSavingConfirm] = useState(false);
  const [savingDescription, setSavingDescription] = useState(false);
  // MCP-C2 review: a save of the switches that the list may not show yet.
  const [held, setHeld] = useState<HeldSwitches | null>(null);
  // The list on screen now, so a save that ends records the list it saw.
  const listRef = useRef<unknown>(res.data);
  useEffect(() => {
    listRef.current = res.data;
  }, [res.data]);
  // IN-8c: the dialog of a consent, and the start that it runs.
  const [askingConnect, setAskingConnect] = useState(false);
  // INT-SHAPE: a card or a row asked for the sign-in, so only the dialog opens. A panel that
  // mounts in the same frame marks the dialog `aria-hidden`, and a screen reader loses it.
  const [signInOnly, setSignInOnly] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [connectError, setConnectError] = useState<string | null>(null);
  // IN-8e: the company's own client. `null` while the gateway serves no form.
  const [ownForm, setOwnForm] = useState<McpOAuthClient | null>(null);
  const [ownInput, setOwnInput] = useState<OwnAppInput>({ clientId: "", secret: "" });
  const [ownOpen, setOwnOpen] = useState(false);
  const { access } = useAccess();
  const grantRefusal = useGrantRefusal();
  const searchParams = useSearchParams();
  // WS-20 WA-C4b: the company number whose token dialog is open.
  const [numberAgain, setNumberAgain] = useState<Connection | null>(null);
  const returned = useRef(false);
  const [returnCard, setReturnCard] = useState<ResultCard | null>(null);

  // The browser comes back from the consent with one of two params. Show
  // the outcome once, then clear the address so a reload shows nothing.
  // Review of #1023: anybody can craft the link, so wait for the list. The
  // toast shows only while the gateway serves MCP OAuth, and a success names
  // a row of the list (`consentReturn`).
  const loadedRows = res.data;
  useEffect(() => {
    if (returned.current || loadedRows === undefined) return;
    const outcome = consentReturn(searchParams, loadedRows);
    if (!outcome) return;
    returned.current = true;
    toast.show({
      key: "integrations-mcp-connect",
      variant: outcome.ok ? "success" : "error",
      title: outcome.title,
    });
    // IN-9b: a sign-in that worked also shows the one result card, dark.
    const server = searchParams.get("mcp_connected");
    if (outcome.ok && server && resultCardEnabled()) {
      const entry = mcpCatalog().find((e) => e.id === server);
      setReturnCard(connectResultCard(mcpCardProvider(server), { label: entry?.label }));
    }
    invalidateConnections();
    // INT-SHAPE: name the view always. `catalog` reads false until the shell read
    // answers, and the bare address would then become Browse and drop the panel.
    router.replace(viewHref("connections", {}, true), { scroll: false });
  }, [searchParams, router, toast, loadedRows]);

  // INT-UX: the server that a catalog card names, once per address, and only
  // when the list holds it. CSY-12: the bell row of a server that stopped
  // answering names it too (`?server=`), also with the catalog off. So the
  // panel, with its Test, opens in both. The sign-in ask stays a catalog act.
  const opened = useRef<string | null>(null);
  useEffect(() => {
    const target = serverToOpen(searchParams, loadedRows, catalog, canManage);
    if (!target) return;
    // The shell read says if the catalog is on. A sign-in waits for it, so a slow read does not drop the ask.
    if (shellWaits && searchParams.get("signin") === "1") return;
    const key = searchParams.toString();
    if (opened.current === key) return;
    opened.current = key;
    const { rowId, name, signIn } = target;
    setOpenId(rowId);
    if (signIn) {
      void askConnect(name, searchParams.get("own") === "1");
    }
    router.replace(viewHref("connections", {}, true), { scroll: false });
    // `askConnect` changes on each render. The key holds the one ask.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams, router, loadedRows, catalog, canManage, shellWaits]);

  // INT-RECON (task 5232): "Connect again" of a T1 API starts the sign-in that
  // "Connect an API" starts. Salesforce has a form, so its dialog opens.
  const [apiAgain, setApiAgain] = useState<string | null>(null);
  const [reconnecting, setReconnecting] = useState<string | null>(null);
  const books = useCachedResource(apiAgain ? BOOKS_STATUS_KEY : null, api.getBooksStatus);

  async function reconnectApi(provider: string) {
    if (provider === SALESFORCE_PROVIDER) {
      setOpenId(null);
      setApiAgain(provider);
      return;
    }
    setReconnecting(provider);
    try {
      // The URL is the gateway's, checked by the BFF: https, no user info.
      window.location.assign(await api.startBooks());
    } catch (err) {
      toast.show({
        key: "integrations-reconnect",
        variant: "error",
        title: err instanceof Error ? err.message : startErrorText(null),
      });
      setReconnecting(null);
    }
  }

  // ACC-2: the access rules. `null` for an org off the flag, and for a viewer
  // with no right: then no control draws.
  const rules = useCachedResource(ACCESS_KEY, api.getIntegrationAccess);
  const [ruling, setRuling] = useState<string | null>(null);
  const [clearing, setClearing] = useState<AccessItem | null>(null);
  const [clearBusy, setClearBusy] = useState(false);
  const [clearError, setClearError] = useState<string | null>(null);
  // The bound of the wait for the rules. It starts when the list arrives.
  const listArrived = Boolean(res.data);
  const [waitOver, setWaitOver] = useState(false);
  useEffect(() => {
    if (!listArrived) return;
    const timer = setTimeout(() => setWaitOver(true), ACCESS_WAIT_MS);
    return () => clearTimeout(timer);
  }, [listArrived]);
  const holding = !waitOver && waitsForRules(res.data, rules.data, rules.error);

  const all = res.data ?? [];
  const rows = useMemo(() => filterConnections(all, app, status), [all, app, status]);
  const open = all.find((r) => r.id === openId) ?? null;
  // IN-10a: what uses the open connection. A mailbox and a key row have no
  // list, so no read starts. `null` while the route is dark: nothing changes.
  const usersId = open && hasUsersList(open) ? open.id : null;
  const users = useCachedResource(usersId ? usersKey(usersId) : null, () =>
    api.getConnectionUsers(usersId ?? ""),
  );
  // CSY-9: what the chat reads about the open MCP server, and its chat use.
  // Both routes need the manage right, so a member reads neither.
  const chatName = open && canManage && open.kind === "mcp" ? mcpName(open) : null;
  const chatBrief = useCachedResource(chatName ? mcpBriefKey(chatName) : null, () =>
    api.getMcpBrief(chatName ?? ""),
  );
  const chatUse = useCachedResource(chatName ? mcpUseKey(chatName) : null, () => api.getMcpUse(chatName ?? ""));
  const ruled = rules.data?.services.find((i) => i.service === ruling) ?? null;
  const ruledRow = all.find((r) => rowRule(rules.data, r)?.service === ruling) ?? null;
  // A stored rule with no row shows under the whole list, never under a filter.
  const unfiltered = app === "all" && status === "all";
  const unmatched = unfiltered && !res.loading ? unmatchedRules(rules.data, all) : [];
  // The pair the panel draws while a save is not in the list yet. The hold
  // ends when the row shows the saved pair, after a newer read of a failed
  // save, or when the panel closes.
  const heldView = open ? heldSwitches(open, held, res.data) : null;
  const heldDone = held !== null && (heldView === null || heldView.done);
  useEffect(() => {
    if (heldDone) setHeld(null);
  }, [heldDone]);

  // The read model is not built yet: show the keys, not a blank page.
  if (res.data === null) {
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <p className="shrink-0 border-b border-border px-4 py-2 text-xs text-muted-foreground">
          The connections list is not ready yet. Your API keys are below.
        </p>
        {/* P3 of the API-5 review: a Zoho Books return never lands in silence. */}
        <ApiConnectReturn onConnected={invalidateConnections} />
        <ApiKeysView canRead canManage={canManage} />
      </div>
    );
  }

  /**
   * Task 5189: a grant changed while the page was open. `grantRefusal` reads
   * the member's access and the lists again, and gives the words that say so.
   * Any other error keeps its own words.
   */
  function refusedText(err: unknown, fallback = "The request failed."): string {
    return grantRefusal(err) ?? (err instanceof Error ? err.message : fallback);
  }

  /** WS-20 WA-C4b: save the new token. Null when it worked, else the words of the refusal. */
  async function reconnectNumber(row: Connection, token: string): Promise<string | null> {
    const id = companyNumberToReconnect(row, access);
    if (!id) return GRANT_REFUSED;
    try {
      await api.reconnectCompanyNumber(id, token);
    } catch (err) {
      return refusedText(err);
    }
    toast.show({
      key: "integrations-number-reconnect",
      variant: "success",
      title: companyNumberCopy(rowLabel(row)).done,
    });
    invalidateConnections();
    // The bell row of the number goes away at once, not at the next poll.
    invalidate(needsKey());
    return null;
  }

  async function disconnect() {
    if (!open) return;
    setBusy(true);
    try {
      await api.disconnect(open.id);
      // INT-RECON: the token is revoked, so Undo starts the sign-in again.
      const provider = open.provider;
      toast.show({
        key: "integrations-disconnect",
        variant: "success",
        title: `${rowLabel(open)} is disconnected.`,
        action: hasConsent(provider) ? { label: "Undo", onClick: () => void reconnectApi(provider) } : undefined,
        // A longer window, so the member can reach Undo.
        timeout: hasConsent(provider) ? 15_000 : undefined,
      });
      setConfirming(false);
      setOpenId(null);
      invalidateConnections();
    } catch (err) {
      setConfirming(false);
      // The row stays: nothing here removes it from the list.
      const refusal = err instanceof Error ? (err as api.IntegrationsError) : null;
      const denied = grantRefusal(err);
      const fail = denied ? { title: denied, href: null } : disconnectFailure(refusal, open, access.email);
      const href = fail.href;
      toast.show({
        key: "integrations-disconnect",
        variant: "error",
        title: fail.title,
        action: href
          ? { label: openAppLabel(open.owning_app), onClick: () => router.push(href) }
          : undefined,
      });
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    const name = open ? mcpName(open) : null;
    if (!open || !name) return;
    setTesting(true);
    try {
      const r = await api.testMcp(name);
      toast.show({
        key: "integrations-test",
        variant: r.ok ? "success" : "error",
        title: testMessage(r),
      });
      // IN-8c: the Test of an OAuth server refreshes as a run does, and a
      // dead token turns the row to `needs_reconnect`. Read the list again.
      // INT-WALK-2: the row now holds the result of this Test, so read it again.
      if (r.error === "token_expired" || open.test_state === true) invalidateConnections();
    } catch (err) {
      toast.show({
        key: "integrations-test",
        variant: "error",
        title: refusedText(err),
      });
    } finally {
      setTesting(false);
    }
  }

  async function setSwitches(next: McpSwitches) {
    const name = open ? mcpName(open) : null;
    if (!open || !name) return;
    const id = open.id;
    setSavingConfirm(true);
    try {
      // H-300 and MCP-C2: both switches go in one PATCH. The panel draws the
      // pair that the gateway saved until the list shows it.
      const saved = await api.setMcpSwitches(name, next);
      setHeld({ id, pair: saved, list: listRef.current });
      toast.show({
        key: "integrations-always-confirm",
        variant: "success",
        // A live run keeps the switches it read at the attach, so the words
        // speak of new chats only.
        title: switchesSavedText(saved),
      });
    } catch (err) {
      // The gateway can save before the answer fails (a BFF timeout), so the
      // stored pair is not known. The ticks wait for the next read.
      setHeld({ id, pair: null, list: listRef.current });
      toast.show({
        key: "integrations-always-confirm",
        variant: "error",
        title: refusedText(err),
      });
    } finally {
      // Both ways: read the list again, so the panel shows what is stored.
      invalidateConnections();
      setSavingConfirm(false);
    }
  }

  async function saveDescription(text: string) {
    const name = open ? mcpName(open) : null;
    if (!open || !name) return;
    setSavingDescription(true);
    try {
      await api.setMcpDescription(name, text);
      toast.show({
        key: "integrations-description",
        variant: "success",
        title: "Description saved. New chats read it.",
      });
    } catch (err) {
      toast.show({
        key: "integrations-description",
        variant: "error",
        title: refusedText(err),
      });
    } finally {
      // Both ways: read the list again, so the panel shows what is stored.
      invalidateConnections();
      setSavingDescription(false);
    }
  }

  async function startConnect() {
    const name = open ? mcpName(open) : null;
    if (!open || !name) return;
    setConnecting(true);
    setConnectError(null);
    try {
      const url = await api.startMcpOAuth(name, ownClientBody(ownForm, ownInput));
      // The URL is the gateway's, checked by the BFF: https, no user info.
      window.location.assign(url);
    } catch (err) {
      setConnectError(err instanceof Error ? err.message : `${productName()} cannot start the sign-in.`);
      // IN-8e: a server that refuses registration opens "Use your own app".
      const code = err instanceof api.IntegrationsError ? err.code : undefined;
      if (code && OWN_APP_NEEDED.has(code)) setOwnOpen(true);
      setConnecting(false);
    }
  }

  // IN-8e: read the form when the dialog opens. A 404 (the flag is off) or
  // a fault draws the dialog as before.
  async function askConnect(
    name: string | null = open ? mcpName(open) : null,
    ownFirst: boolean = false,
  ) {
    const openName = open ? mcpName(open) : null;
    setConnectError(null);
    setOwnForm(null);
    setOwnInput({ clientId: "", secret: "" });
    setOwnOpen(false);
    setAskingConnect(true);
    setSignInOnly(name !== openName);
    if (!name) return;
    const form = await api.getMcpOAuthClient(name).catch(() => null);
    setOwnForm(form);
    if (form) {
      setOwnInput({ clientId: form.clientId, secret: "" });
      setOwnOpen(ownFirst || Boolean(form.clientId));
    }
  }

  // Task 5189: the editor closes, because the member may no longer change the rule.
  function ruleDenied(text: string, err: unknown) {
    setRuling(null);
    toast.show({ key: "integrations-access", variant: "error", title: grantRefusal(err) ?? text });
  }

  // `lib/accessSave.ts` has already put the saved rule on screen.
  function ruleSaved(saved: AccessItem) {
    const label = ruledRow ? rowLabel(ruledRow) : saved.service;
    setRuling(null);
    toast.show({ key: "integrations-access", variant: "success", title: savedTitle(label, saved) });
  }

  async function clearRule() {
    if (!clearing) return;
    setClearBusy(true);
    setClearError(null);
    try {
      const outcome = await clearAccessRule(clearing);
      if (outcome.kind !== "saved") {
        // The confirm stays. Only a Cancel and a new open can pass this.
        setClearError(outcome.kind === "changed" ? CLEAR_CHANGED : RULE_GONE);
        return;
      }
      setClearing(null);
      toast.show({
        key: "integrations-access",
        variant: "success",
        title: savedTitle(outcome.item.service, outcome.item),
      });
    } catch (err) {
      setClearError(grantRefusal(err) ?? (err instanceof api.IntegrationsError ? err.message : SAVE_FAILED));
    } finally {
      setClearBusy(false);
    }
  }

  const clearWords = clearing ? clearCopy(clearing) : null;
  // Task 5189: the remove of an MCP server deletes its rule, so the confirm says so.
  const copy = open
    ? disconnectCopy(open, users.data ?? null, usersStatus(users), { rule: ruleKnown(rules.data, open) })
    : null;
  const connectMode = open ? mcpConnect(open, canManage) : null;
  const connectCopy =
    open && connectMode ? connectDialogCopy(open, access.email, connectMode) : null;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* INT-SHAPE: a filter shows only when it can narrow the list. "All" and
          one choice give the same rows. */}
      <>
        {appPills(all).length > 2 ? (
          <FilterPills
            items={appPills(all)}
            activeId={app}
            onChange={(id) => {
              setApp(id as AppFilter);
              setStatus("all");
            }}
          />
        ) : null}
        {statusPills(all, app).length > 2 || status !== "all" ? (
          <FilterPills
            items={statusPills(all, app)}
            activeId={status}
            onChange={(id) => setStatus(id as StatusFilter)}
          />
        ) : null}
      </>
      {/* WS-54 GH-3: GitHub sends the browser back here after the install. */}
      <GitHubAppReturn onConnected={invalidateConnections} />
      {/* API-5: Zoho sends the browser back here after the Books consent. */}
      <ApiConnectReturn onConnected={invalidateConnections} rows={all} />
      {/* IN-9b: the card of an MCP sign-in. It is never a modal. */}
      {returnCard ? (
        <ConnectResultCardView
          card={returnCard}
          onNext={(href) => router.push(href)}
          onDismiss={() => setReturnCard(null)}
          connection={
            all.find((r) => r.kind === "mcp" && mcpName(r) === returnCard.provider.slice("mcp:".length)) ?? null
          }
        />
      ) : null}
      {/* CE-10c (D96.1): the calendar connections, read-only, with a link to Calendar settings. */}
      <CalendarConnectionsGroup />
      {res.error && res.data === undefined ? (
        <p role="alert" className="border-b border-destructive/30 bg-destructive/10 px-4 py-2 text-xs text-destructive">
          {res.error}
        </p>
      ) : null}
      <AccessNotice list={rules.data} error={rules.error} onRetry={rules.refresh} />
      <ConnectionList
        rows={rows}
        total={all.length}
        loading={res.loading || holding}
        selectedId={openId}
        canManage={canManage}
        onApiReconnect={(row) => void reconnectApi(row.provider)}
        reconnecting={reconnecting}
        guideOn={guideOn}
        onLinkReconnect={onLinkReconnect}
        onMcpReconnect={(row) => {
          const name = mcpName(row);
          if (!name) return;
          setOpenId(row.id);
          void askConnect(name, usesOwnApp(name));
        }}
        numberToReconnect={(row) => companyNumberToReconnect(row, access)}
        onNumberReconnect={setNumberAgain}
        onOpen={(id) => {
          const row = all.find((r) => r.id === id);
          const service = row && onOpenKey ? keyPanelService(row) : null;
          if (service && onOpenKey) onOpenKey(service);
          else setOpenId(id);
        }}
        onClearFilters={() => {
          setApp("all");
          setStatus("all");
        }}
        rowExtra={(row) => {
          const item = rowRule(rules.data, row);
          return item ? (
            <WhoCanUseRow
              item={item}
              listReadable={rules.data?.readable !== false}
              label={rowLabel(row)}
              onOpen={() => setRuling(item.service)}
            />
          ) : null;
        }}
        footer={
          unmatched.length ? (
            <UnmatchedRules
              items={unmatched}
              onChange={(item) => setRuling(item.service)}
              onClear={(item) => {
                setClearError(null);
                setClearing(item);
              }}
            />
          ) : undefined
        }
      />
      {ruled && (
        <WhoCanUseDialog
          key={ruled.service}
          item={ruled}
          label={ruledRow ? rowLabel(ruledRow) : ruled.service}
          onClose={() => setRuling(null)}
          onSaved={ruleSaved}
          onDenied={ruleDenied}
        />
      )}
      {clearing && clearWords && (
        <ConfirmDialog
          open
          title={clearWords.title}
          body={clearWords.body}
          confirmLabel={clearWords.confirmLabel}
          confirmVariant="destructive"
          icon="RotateCcw"
          busy={clearBusy}
          onConfirm={clearRule}
          onCancel={() => {
            if (!clearBusy) setClearing(null);
          }}
        >
          {clearError ? (
            <p role="alert" className="break-words text-xs text-destructive">
              {clearError}
            </p>
          ) : null}
        </ConfirmDialog>
      )}
      {open && !(signInOnly && askingConnect && connectCopy) && (
        <ConnectionSheet
          row={open}
          canManage={canManage}
          viewer={access.email}
          busy={busy}
          testing={testing}
          onClose={() => {
            if (confirming || askingConnect || numberAgain) return;
            setOpenId(null);
          }}
          // INT-UX: the bare address is Browse with the catalog on, so a row link stays here.
          onNavigate={(href) =>
            router.push(catalog && href === "/integrations" ? viewHref("connections", {}, true) : href)
          }
          users={users.data ?? null}
          usersStatus={usersStatus(users)}
          chat={chatName ? { brief: panelRead(chatBrief), use: panelRead(chatUse) } : null}
          onDisconnect={() => setConfirming(true)}
          onTest={test}
          onSwitches={setSwitches}
          savingSwitches={savingConfirm || Boolean(heldView?.wait)}
          switches={heldView?.switches ?? null}
          onDescription={saveDescription}
          savingDescription={savingDescription}
          onConnect={() => void askConnect()}
          connecting={connecting}
          onApiReconnect={() => void reconnectApi(open.provider)}
          reconnecting={reconnecting === open.provider}
          onNumberReconnect={companyNumberToReconnect(open, access) ? () => setNumberAgain(open) : undefined}
          numberNote={numberAgainNote(open, access)}
          onAddOffice={onAddOffice ? () => onAddOffice(mcpName(open) ?? open.label) : undefined}
        />
      )}
      {/* Mounted only while open, so the token leaves the state on close. */}
      {numberAgain ? (
        <WhatsAppReconnectDialog
          name={rowLabel(numberAgain)}
          onSave={(token) => reconnectNumber(numberAgain, token)}
          onClose={() => setNumberAgain(null)}
        />
      ) : null}
      {/* The dialog waits for the status, so its row never reads "Connect" first. */}
      {apiAgain && (books.data !== undefined || books.error) ? (
        <ConnectApiModal
          focus={apiAgain === SALESFORCE_PROVIDER ? apiAgain : null}
          status={books.data ?? null}
          onClose={() => {
            setApiAgain(null);
            invalidateConnections();
          }}
          onCustom={() => {
            setApiAgain(null);
            if (onAddApi) onAddApi();
            else router.push(viewHref("keys", {}, catalog), { scroll: false });
          }}
        />
      ) : null}
      {open && connectCopy && (
        <ConfirmDialog
          open={askingConnect}
          title={connectCopy.title}
          body={connectCopy.body}
          note={connectCopy.note}
          confirmLabel={connectCopy.confirmLabel}
          confirmVariant="primary"
          icon="LogIn"
          busy={connecting}
          onConfirm={startConnect}
          onCancel={() => {
            if (connecting) return;
            setAskingConnect(false);
            setConnectError(null);
            if (signInOnly) setOpenId(null);
          }}
        >
          {ownForm ? (
            <McpOwnAppFields
              form={ownForm}
              value={ownInput}
              onChange={setOwnInput}
              open={ownOpen}
              onOpenChange={setOwnOpen}
              disabled={connecting}
            />
          ) : null}
          {connectError ? (
            <p role="alert" className="text-xs text-destructive">
              {connectError}
            </p>
          ) : null}
        </ConfirmDialog>
      )}
      {open && copy && (
        <ConfirmDialog
          open={confirming}
          title={copy.title}
          body={copy.body}
          confirmLabel={copy.confirmLabel}
          confirmVariant="destructive"
          busy={busy}
          onConfirm={disconnect}
          onCancel={() => setConfirming(false)}
        />
      )}
    </div>
  );
}
