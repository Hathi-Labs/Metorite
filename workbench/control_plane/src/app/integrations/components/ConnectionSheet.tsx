"use client";

/**
 * The side panel of one connection. It opens as a `Modal` drawer at the right
 * edge, as the CRM record sheet does.
 *
 * The panel shows every `detail` field and never a stored value (spec §3.3
 * rule 4). Setup belongs to the owning app, so "Open in <app>" and "Connect
 * again" are links. Only Disconnect, Test and the two switches of an MCP
 * server call the console's own routes: "always confirm" (H-300) and the
 * read-only key (MCP-C2). A tick of one switch clears the other, and one
 * PATCH carries both.
 *
 * WS-54 IN-8c (D98): an MCP server that takes an OAuth consent shows
 * "Acts as <admin> at <host>", and offers Connect or Reconnect to an admin.
 * The button opens the dialog of `ConnectionsView`, which starts the consent.
 *
 * MIR-2a: the `api:salesforce` row of an admin shows the Salesforce copy
 * (`SalesforceMirror`). The section draws nothing while its flag is off.
 *
 * SEM-16a: an MCP row of an admin shows the data model under the chat part
 * (`McpModelSection`). The section draws nothing while its flag is off.
 *
 * IN-10a: a registry or MCP row shows "Used by": each app, workflow and skill
 * that the member may open, the count sentence, and a count of the rest. It
 * draws nothing new while the used-by route is dark.
 */

import Link from "next/link";
import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { useViewMode } from "@/components/ViewModeProvider";

import type { McpBrief, McpUse, PanelRead } from "../lib/mcpUse";
import McpChatSection from "./McpChatSection";
import McpModelSection from "./McpModelSection";

import {
  APP_LABEL,
  CONNECT_LABEL,
  DESCRIPTION_HINT,
  MCP_DESCRIPTION_MAX,
  mcpDescription,
  mcpName,
  detailRows,
  errorMessage,
  lastSyncLabel,
  mcpDown,
  mcpSwitches,
  mcpTestState,
  panelPlan,
  rowLabel,
  scopeLabel,
  testStateLine,
  TEST_HINT,
  tickSwitch,
  type Connection,
  type McpSwitches,
  type NumberNote,
} from "../lib/connections";
import { Textarea } from "@/components/ui/Input";

import { SALESFORCE_PROVIDER, usedBy } from "../lib/apiConnect";
import { ASK_ADMIN_LINE, RECONNECT_LABEL, actOffer, hasConsent, rowAct, sourceName } from "../lib/connectionActs";
import { USERS_UNREAD_LINE, hasUsersList, usedByView, usersUnknown, type ConnectionUsers, type UsersStatus } from "../lib/usedBy";

import { linkStateLine } from "../lib/connectorLink";
import { companiesNote } from "../lib/connectorPairing";
import { AlwaysConfirmField, ReadOnlyKeyField } from "./AddMcpModal";
import { UsedBySection } from "./ApiConnect";
import { ActChip, ConnectionState, HealthLine } from "./ConnectionList";
import LinkTroublePanel from "./LinkTroublePanel";
import SalesforceMirror from "./SalesforceMirror";

/**
 * CSY-7: the description of an MCP server, edited in place. The chat reads
 * it. A member who cannot manage sees the text and no field. The parent
 * keys it by the saved text, so a save or a fresh read resets the draft.
 */
export function DescriptionEditor({
  saved,
  canEdit,
  saving,
  onSave,
}: {
  saved: string;
  canEdit: boolean;
  saving?: boolean;
  onSave?: (text: string) => void;
}) {
  const [draft, setDraft] = useState(saved);
  if (!canEdit) {
    return saved ? (
      <div className="flex flex-col gap-1" data-mcp-description="">
        <span className="text-xs text-muted-foreground">Description</span>
        <p className="break-words text-sm text-foreground">{saved}</p>
      </div>
    ) : null;
  }
  const dirty = draft.trim() !== saved.trim();
  return (
    <div className="flex flex-col gap-1" data-mcp-description="">
      <label className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">Description</span>
        <Textarea
          rows={3}
          value={draft}
          maxLength={MCP_DESCRIPTION_MAX}
          disabled={saving}
          onChange={(e) => setDraft(e.target.value)}
        />
        <span className="text-[11px] text-muted-foreground">{DESCRIPTION_HINT}</span>
      </label>
      <div>
        <Button
          variant="secondary"
          size="sm"
          loading={saving}
          disabled={!dirty || !onSave}
          onClick={() => onSave?.(draft.trim())}
        >
          Save description
        </Button>
      </div>
    </div>
  );
}

export interface SheetBodyProps {
  row: Connection;
  canManage: boolean;
  /** The address of the member who reads the panel, for "You manage this connection." */
  viewer?: string;
  busy?: boolean;
  testing?: boolean;
  now?: number;
  onNavigate: (href: string) => void;
  onDisconnect: () => void;
  onTest: () => void;
  /**
   * The admin ticks a switch of an MCP server: "always confirm" (H-300) or
   * the read-only key (MCP-C2). It gets the pair after the tick, with the
   * other switch cleared when the tick turned one on.
   */
  onSwitches?: (next: McpSwitches) => void;
  /** True while that change is on its way, or while the ticks wait for a read. */
  savingSwitches?: boolean;
  /**
   * The pair to draw while the list does not show a save yet
   * (`heldSwitches`). A tick builds from it. Absent, the row's own pair.
   */
  switches?: McpSwitches | null;
  /** CSY-7: the admin saves the description of an MCP server. */
  onDescription?: (text: string) => void;
  /** True while the description is on its way. */
  savingDescription?: boolean;
  /** IN-8c: the admin asks to connect or reconnect an OAuth MCP server. */
  onConnect?: () => void;
  /** True while the consent starts, before the browser leaves. */
  connecting?: boolean;
  /**
   * IN-10a: what uses this connection, from the used-by route. `null` or
   * absent while the route is dark: the panel shows what it showed before.
   */
  users?: ConnectionUsers | null;
  usersStatus?: UsersStatus;
  /** INT-RECON: start the sign-in of a T1 API row again. */
  onApiReconnect?: () => void;
  /** True while that sign-in starts. */
  reconnecting?: boolean;
  /**
   * CSY-9: the two chat reads of an MCP server, for an admin. Absent for a
   * member or another kind of row: the panel draws no chat part.
   */
  chat?: { brief: PanelRead<McpBrief>; use: PanelRead<McpUse> } | null;
  /** LCJ-6: the admin adds another office. Set only while the link flag is on. */
  onAddOffice?: () => void;
  /**
   * WS-20 WA-C4b: open the token dialog of a company WhatsApp number. Set only
   * for a marked number and a person who may connect it (`companyNumberToReconnect`).
   */
  onNumberReconnect?: () => void;
  /** WS-20 WA-C4b: the way back of a marked number with no button for this viewer. */
  numberNote?: NumberNote | null;
}

/** LCJ-6: the two link-row acts. Own component, so the note state is a hook of its own. */
function OfficeActions({ onAddOffice }: { onAddOffice: () => void }) {
  const [companiesOpen, setCompaniesOpen] = useState(false);
  return (
    <>
      <Button variant="secondary" size="sm" icon="Plus" onClick={onAddOffice} data-add-office="">
        Add another office
      </Button>
      <Button
        variant="secondary"
        size="sm"
        icon="Building2"
        aria-expanded={companiesOpen}
        onClick={() => setCompaniesOpen((v) => !v)}
        data-change-companies=""
      >
        Change the companies
      </Button>
      {companiesOpen ? (
        <p className="w-full rounded-lg bg-secondary px-3 py-2 text-xs text-muted-foreground" data-companies-note="">
          {companiesNote()}
        </p>
      ) : null}
    </>
  );
}


export function SheetBody({
  row,
  canManage,
  viewer,
  busy,
  testing,
  now,
  onNavigate,
  onDisconnect,
  onTest,
  onSwitches,
  savingSwitches,
  switches: heldPair,
  onDescription,
  savingDescription,
  onConnect,
  connecting,
  users,
  usersStatus,
  onApiReconnect,
  reconnecting,
  chat,
  onAddOffice,
  onNumberReconnect,
  numberNote,
}: SheetBodyProps) {
  const plan = panelPlan(row, canManage, viewer);
  const switches = row.kind === "mcp" && heldPair ? heldPair : mcpSwitches(row);
  const switchLocked = !onSwitches || savingSwitches;
  const offer = actOffer(row, canManage);
  const act = rowAct(row);
  const error = act ? "" : errorMessage(row.last_error) || testStateLine(row);
  // IN-10a: a registry or MCP row lists what uses it, from the route. While
  // the route is dark, an API connection keeps its line of API-5.
  const uses = usersUnknown(row, usersStatus)
    ? { names: [], line: USERS_UNREAD_LINE }
    : users && hasUsersList(row)
      ? usedByView(users)
      : usedBy(row);
  const fields = [
    { label: "App", value: APP_LABEL[row.owning_app] },
    { label: "Scope", value: scopeLabel(row) },
    { label: "Last sync", value: lastSyncLabel(row.last_sync_at, now) },
    ...detailRows(row),
  ];
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
      <div className="flex items-center gap-2">
        {act?.chip ? (
          <ActChip chip={act.chip} />
        ) : (
          <ConnectionState status={row.status} test={mcpTestState(row)} down={mcpDown(row)} />
        )}
        <span className="text-xs text-muted-foreground">{sourceName(row.provider)}</span>
      </div>
      {/* CSY-12: the chat's view of the server, beside its Test button. */}
      <HealthLine row={row} now={now} />
      {plan.actsAs ? (
        <p className="flex items-start gap-1.5 text-xs text-foreground" data-acts-as="">
          <Icon name="UserCheck" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 break-words">{plan.actsAs}</span>
        </p>
      ) : null}
      {plan.link && linkStateLine(row, now) ? (
        <p className="text-xs text-muted-foreground" data-link-state="">
          {linkStateLine(row, now)}
        </p>
      ) : null}
      {act?.line ? (
        <p className="break-words text-xs text-muted-foreground" data-act-line="">
          {act.line}
        </p>
      ) : null}
      {error ? (
        <p className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {error}
        </p>
      ) : null}
      {plan.test && mcpTestState(row) === "untested" ? (
        <p className="text-xs text-muted-foreground" data-test-hint="">
          {TEST_HINT}
        </p>
      ) : null}
      <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-2 text-sm">
        {fields.map((f) => (
          <div key={f.label} className="contents">
            <dt className="text-xs text-muted-foreground">{f.label}</dt>
            <dd className="min-w-0 break-words text-foreground">{f.value}</dd>
          </div>
        ))}
      </dl>
      {uses ? <UsedBySection usedBy={uses} /> : null}
      {row.kind === "mcp" ? (
        <DescriptionEditor
          key={`${row.id}:${mcpDescription(row)}`}
          saved={mcpDescription(row)}
          canEdit={canManage && Boolean(onDescription)}
          saving={savingDescription}
          onSave={onDescription}
        />
      ) : null}
      {plan.alwaysConfirm && switches ? (
        <AlwaysConfirmField
          checked={switches.always_confirm}
          disabled={plan.alwaysConfirm !== "edit" || switchLocked}
          onChange={(next) => onSwitches?.(tickSwitch(switches, "always_confirm", next))}
        />
      ) : null}
      {plan.readOnlyKey && switches ? (
        <ReadOnlyKeyField
          checked={switches.read_only_key}
          disabled={plan.readOnlyKey !== "edit" || switchLocked}
          onChange={(next) => onSwitches?.(tickSwitch(switches, "read_only_key", next))}
          note={plan.readOnlyKeyNote}
        />
      ) : null}
      {row.kind === "mcp" && canManage && chat ? (
        <McpChatSection
          brief={chat.brief}
          use={chat.use}
          switches={switches}
          keyEditable={plan.readOnlyKey === "edit"}
          now={now}
        />
      ) : null}
      {row.kind === "mcp" && canManage && chat && mcpName(row) ? (
        <McpModelSection name={mcpName(row) ?? ""} label={row.label} canManage={canManage} />
      ) : null}
      {numberNote ? (
        <p className="break-words rounded-lg bg-secondary px-3 py-2 text-xs text-muted-foreground" data-number-note="">
          {numberNote.before}
          {numberNote.link.href ? (
            <Link href={numberNote.link.href} className="text-primary hover:underline">
              {numberNote.link.label}
            </Link>
          ) : (
            numberNote.link.label
          )}
          {numberNote.after}
        </p>
      ) : plan.memberNote ? (
        <p className="rounded-lg bg-secondary px-3 py-2 text-xs text-muted-foreground">{plan.memberNote}</p>
      ) : null}
      {offer === "ask" ? (
        <p className="text-xs text-muted-foreground" data-api-reconnect="ask">{ASK_ADMIN_LINE}</p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {plan.link && canManage && onAddOffice ? <OfficeActions onAddOffice={onAddOffice} /> : null}
        {offer === "button" ? (
          <Button variant="primary" size="sm" icon="LogIn" loading={reconnecting} disabled={reconnecting}
            onClick={onApiReconnect} data-api-reconnect="button">
            {act?.label}
          </Button>
        ) : null}
        {act?.kind === "manage" && canManage && onApiReconnect && hasConsent(row.provider) ? (
          // Nothing asks for it. It replaces the sign-in, for example before a
          // secret ends, and the old one works until the new one is proven.
          <Button variant="secondary" size="sm" icon="RefreshCw" loading={reconnecting} disabled={reconnecting}
            onClick={onApiReconnect} data-api-renew="">
            Sign in again
          </Button>
        ) : null}
        {plan.connect && onConnect ? (
          <Button
            variant={plan.connect === "reconnect" && row.status !== "needs_reconnect" ? "secondary" : "primary"}
            size="sm"
            icon={plan.connect === "reconnect" ? "RefreshCw" : "LogIn"}
            loading={connecting}
            onClick={onConnect}
            data-mcp-connect={plan.connect}
          >
            {CONNECT_LABEL[plan.connect]}
          </Button>
        ) : null}
        {onNumberReconnect ? (
          <Button variant="primary" size="sm" icon="RefreshCw" onClick={onNumberReconnect} data-number-reconnect="">
            {RECONNECT_LABEL}
          </Button>
        ) : null}
        {!offer && plan.reconnect && plan.reconnectHref ? (
          <Button variant="primary" size="sm" icon="RefreshCw" onClick={() => onNavigate(plan.reconnectHref!)}>
            Connect again
          </Button>
        ) : null}
        {plan.openLabel && plan.href ? (
          <Button variant="secondary" size="sm" icon="ExternalLink" onClick={() => onNavigate(plan.href!)}>
            {plan.openLabel}
          </Button>
        ) : null}
        {plan.test ? (
          <Button variant="secondary" size="sm" icon="Activity" loading={testing} onClick={onTest}>
            Test
          </Button>
        ) : null}
        {plan.disconnect ? (
          <Button variant="destructive" size="sm" icon="Unplug" loading={busy} onClick={onDisconnect}>
            Disconnect
          </Button>
        ) : null}
      </div>
      <LinkTroublePanel row={row} canManage={canManage} linkOn={Boolean(onAddOffice)} />
      {row.provider === SALESFORCE_PROVIDER && canManage ? <SalesforceMirror now={now} /> : null}
    </div>
  );
}

export default function ConnectionSheet(props: SheetBodyProps & { onClose: () => void }) {
  const { isMobile } = useViewMode();
  const { onClose, ...body } = props;
  return (
    <Modal
      open
      onClose={onClose}
      title={rowLabel(body.row)}
      description={APP_LABEL[body.row.owning_app]}
      size="md"
      placement={isMobile ? "sheet" : "end"}
      closeLabel="Close connection"
      className="h-full"
    >
      <SheetBody {...body} />
    </Modal>
  );
}
