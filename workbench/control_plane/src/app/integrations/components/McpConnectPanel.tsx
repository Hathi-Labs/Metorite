"use client";

/**
 * The connect panel of one catalog MCP card (INT-UX, §3.10.4).
 *
 * The form opens filled in. "Add and connect" adds the server through the one
 * add route (`POST /integrations/mcp`). A key server is then tested, and the
 * panel shows the result and the next step. An OAuth server goes to the
 * sign-in dialog of Connected (IN-8c), which is the one consent dialog. When a
 * sign-in is off for the org, the panel says so and names no flag.
 *
 * The words and the form body are pure functions in `lib/catalog.ts`.
 */

import { useRouter } from "next/navigation";
import { useEffect, useId, useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { useViewMode } from "@/components/ViewModeProvider";
import type { McpCatalogEntry } from "@/lib/connectors";
import { productName } from "@/lib/brand";

import * as api from "../lib/api";
import { useGrantRefusal } from "../lib/grantRefusal";
import {
  NOT_CONNECTED_YET,
  REPLACED_NOT_CONNECTED,
  SIGNIN_LINE,
  SIGNIN_OFF,
  cardForm,
  freeVariant,
  ownAddressLine,
  ownServerUrl,
  removeCopy,
  serverName,
  testOutcome,
} from "../lib/catalog";
import { mcpBody, mcpName, tickFormSwitch, type Connection } from "../lib/connections";
import { NAMES_UNKNOWN, addServerBlocked, replacedServer, withTakenName } from "../lib/honest";
import type { ResultCard } from "../lib/apiConnect";
import { connectResultCard, mcpCardProvider, resultCardEnabled } from "../lib/connectResult";
import { AlwaysConfirmField, Field, ReplaceServerNotice } from "./AddMcpModal";
import { ConnectResultCardView } from "./ApiConnect";

export interface PanelResult {
  ok: boolean;
  text: string;
  /**
   * The row that the panel may remove, after a failed or unfinished add. Null
   * when the add replaced a server of the org: the panel never removes that one.
   */
  rowId: string | null;
}

/** The form of the panel. Pure: the container holds each state. */
export function McpConnectForm({
  entry,
  variantId,
  name,
  token,
  address = "",
  alwaysConfirm,
  busy,
  off,
  checking = false,
  error,
  existingNames,
  agreed,
  onVariant,
  onName,
  onToken,
  onAddress,
  onAlwaysConfirm,
  onAgree,
  onCancel,
  onSubmit,
}: {
  entry: McpCatalogEntry;
  variantId: string;
  name: string;
  token: string;
  /** The address of the member's own service, for an entry with `own_address`. */
  address?: string;
  alwaysConfirm: boolean;
  busy: boolean;
  /** The sign-in of this provider is off for the org. */
  off: boolean;
  /** The panel still reads whether the sign-in is on. */
  checking?: boolean;
  error: string | null;
  existingNames: readonly string[] | null;
  agreed: string | null;
  onVariant: (id: string) => void;
  onName: (next: string) => void;
  onToken: (next: string) => void;
  onAddress?: (next: string) => void;
  onAlwaysConfirm: (next: boolean) => void;
  onAgree: (name: string | null) => void;
  onCancel: () => void;
  onSubmit: () => void;
}) {
  const base = useId();
  const variant = entry.variants.find((v) => v.id === variantId) ?? entry.variants[0];
  const replaces = replacedServer(name, existingNames ?? []);
  const header = entry.header;
  const own = entry.own_address;
  const blocked =
    off ||
    checking ||
    !name.trim() ||
    (entry.signin === "key" && !token.trim()) ||
    (own !== undefined && ownServerUrl(entry, address) === null) ||
    addServerBlocked({
      headerName: header?.name ?? "",
      headerValue: token,
      name,
      existing: existingNames,
      agreed,
    });
  return (
    <form
      className="flex flex-col gap-3 p-4"
      data-mcp-card-form={entry.id}
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (!busy && !blocked) onSubmit();
      }}
    >
      <p className="break-words text-xs text-muted-foreground">{SIGNIN_LINE[entry.signin]}</p>
      {own ? <p className="break-words text-xs text-foreground">{own.needs}</p> : null}
      {entry.note ? <p className="break-words text-xs text-foreground">{entry.note}</p> : null}
      {entry.variants.length > 1 ? (
        <div className="flex flex-col gap-1">
          <span className="text-xs text-muted-foreground">Server</span>
          <SelectButton
            label="Server"
            value={variant.id}
            defaultValue={entry.variants[0].id}
            options={entry.variants.map((v) => ({ value: v.id, label: v.label }))}
            onChange={onVariant}
            widthClass="w-full"
            disabled={busy}
          />
        </div>
      ) : null}
      <Field label="Name" hint="The assistant sees this name. Use small letters, digits and hyphens.">
        <Input value={name} onChange={(e) => onName(e.target.value)} disabled={busy} spellCheck={false} />
      </Field>
      {own ? (
        <Field label={own.label} hint={ownAddressLine(entry, address)}>
          <Input
            type="url"
            inputMode="url"
            value={address}
            placeholder={own.placeholder}
            onChange={(e) => onAddress?.(e.target.value)}
            disabled={busy}
            spellCheck={false}
          />
        </Field>
      ) : (
        <div className="flex flex-col gap-1" data-address="">
          <span className="text-xs text-muted-foreground">Address</span>
          <span className="break-all rounded-lg bg-secondary px-3 py-2 text-xs text-foreground">{variant.url}</span>
          <span className="text-[11px] text-muted-foreground">
            The vendor page names this address. Checked on {entry.checked}.
          </span>
        </div>
      )}
      {header ? (
        <div className="flex flex-col gap-1">
          <label htmlFor={`${base}-token`} className="text-xs text-muted-foreground">
            Token
          </label>
          <Input
            id={`${base}-token`}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={token}
            disabled={busy}
            aria-describedby={`${base}-token-hint`}
            onChange={(e) => onToken(e.target.value)}
          />
          <span id={`${base}-token-hint`} className="break-words text-[11px] text-muted-foreground">
            {header.hint}
          </span>
        </div>
      ) : null}
      <AlwaysConfirmField checked={alwaysConfirm} disabled={busy} onChange={onAlwaysConfirm} />
      <a
        href={entry.docs_url}
        target="_blank"
        rel="noopener noreferrer"
        className="cc-control self-start rounded text-xs text-primary hover:underline"
      >
        Open the {entry.label} setup page
      </a>
      {existingNames === null ? (
        <p role="status" className="text-xs text-muted-foreground">
          {NAMES_UNKNOWN}
        </p>
      ) : null}
      {replaces ? (
        <ReplaceServerNotice
          name={replaces}
          agreed={agreed === replaces}
          onAgree={(next) => onAgree(next ? replaces : null)}
        />
      ) : null}
      {off ? (
        <p role="status" className="rounded-lg bg-secondary px-3 py-2 text-xs text-foreground" data-way-off="">
          {SIGNIN_OFF(entry.label)}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" size="sm" icon="LogIn" loading={busy} disabled={busy || blocked}>
          {busy ? "Connecting…" : replaces ? "Replace and connect" : "Add and connect"}
        </Button>
      </div>
    </form>
  );
}

/** The result of the add: what happened, then what the member can do. */
export function McpConnectResult({
  result,
  busy,
  onDone,
  onBack,
  backLabel = "Change the token",
  onRetest = null,
  onRemove,
  card = null,
  onStudio,
}: {
  /** IN-9b: the one result card of a connect that worked. Null while the flag is off. */
  card?: ResultCard | null;
  onStudio?: (href: string) => void;
  result: PanelResult;
  busy: boolean;
  onDone: () => void;
  onBack: (() => void) | null;
  backLabel?: string;
  onRetest?: (() => void) | null;
  onRemove: () => void;
}) {
  return (
    <div className="flex flex-col gap-3 p-4" data-mcp-card-result={result.ok ? "ok" : "problem"}>
      <p
        role={result.ok ? "status" : "alert"}
        className={`rounded-lg px-3 py-2 text-xs ${
          result.ok ? "bg-success/10 text-foreground" : "bg-destructive/10 text-destructive"
        }`}
      >
        {result.text}
      </p>
      {result.ok && card ? (
        <ConnectResultCardView
          card={card}
          onNext={(href) => onStudio?.(href)}
          className="mt-0 mx-0"
          connection={result.rowId ? { id: result.rowId, kind: "mcp" } : null}
        />
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        {!result.ok && result.rowId ? (
          <Button variant="ghost" size="sm" disabled={busy} onClick={onRemove}>
            Remove the server
          </Button>
        ) : null}
        {!result.ok && onBack ? (
          <Button variant="secondary" size="sm" disabled={busy} onClick={onBack}>
            {backLabel}
          </Button>
        ) : null}
        {!result.ok && onRetest ? (
          <Button variant="secondary" size="sm" icon="RefreshCw" loading={busy} disabled={busy} onClick={onRetest}>
            Test again
          </Button>
        ) : null}
        <Button variant="primary" size="sm" disabled={busy} onClick={onDone}>
          {result.ok ? "Done" : "Close"}
        </Button>
      </div>
    </div>
  );
}

export default function McpConnectPanel({
  entry,
  existingNames,
  onClose,
  onSignin,
  onChanged,
  onTested,
}: {
  entry: McpCatalogEntry;
  existingNames: readonly string[] | null;
  onClose: () => void;
  /** Go to the sign-in dialog of the new server. */
  onSignin: (name: string) => void;
  /** The list of connections changed. */
  onChanged: () => void;
  /** A Test of this server passed, or an add or a failed Test ended an old pass. */
  onTested: (name: string, passed: boolean) => void;
}) {
  const { isMobile } = useViewMode();
  const router = useRouter();
  const grantRefusal = useGrantRefusal();
  // "Add another" opens on a name that the org does not use yet.
  const [variantId, setVariantId] = useState(() => freeVariant(entry, existingNames ?? []).id);
  const [name, setName] = useState(() => serverName(entry, freeVariant(entry, existingNames ?? [])));
  const [token, setToken] = useState("");
  const [address, setAddress] = useState("");
  const [alwaysConfirm, setAlwaysConfirm] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [off, setOff] = useState(false);
  const [checking, setChecking] = useState(entry.signin === "oauth_own_app");
  // True once an add of this panel replaced a server that the org had.
  const [replacedOld, setReplacedOld] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The name that this panel added. A second try replaces it with no question.
  const [mine, setMine] = useState<string | null>(null);
  const [agreed, setAgreed] = useState<string | null>(null);
  // Task 5186: a name that the gateway said is taken, though the list did not hold it.
  const [taken, setTaken] = useState<string | null>(null);
  const names = withTakenName(existingNames, taken);
  const [result, setResult] = useState<PanelResult | null>(null);

  // §3.10.4 rule 1: the own app is checked before the add.
  useEffect(() => {
    if (entry.signin !== "oauth_own_app") return;
    let live = true;
    api
      .mcpOwnAppOff(entry.id)
      .then((v) => {
        if (live) setOff(v);
      })
      .catch(() => undefined)
      .finally(() => {
        if (live) setChecking(false);
      });
    return () => {
      live = false;
    };
  }, [entry]);

  function pickVariant(id: string) {
    const next = entry.variants.find((v) => v.id === id) ?? entry.variants[0];
    const current = entry.variants.find((v) => v.id === variantId) ?? entry.variants[0];
    // A name that the member typed stays.
    if (name === serverName(entry, current)) setName(serverName(entry, next));
    setVariantId(next.id);
  }

  async function submit() {
    const variant = entry.variants.find((v) => v.id === variantId) ?? entry.variants[0];
    let form = { ...cardForm(entry, variant, token, address), name: name.trim() };
    if (alwaysConfirm !== null) form = tickFormSwitch(form, "always_confirm", alwaysConfirm);
    setBusy(true);
    setError(null);
    const replaced = replacedOld || (form.name !== mine && (names ?? []).includes(form.name));
    // A second try of this panel's own add replaces it with no question. A
    // server of the org is replaced only after the tick. Every other add is
    // create-only (task 5186).
    const replacing = form.name === mine || ((names ?? []).includes(form.name) && agreed === form.name);
    try {
      if ((await api.addMcpServer(mcpBody(form), { replacing })) === "taken") {
        // The list was stale. The form now shows the replace ask, and nothing was written.
        setTaken(form.name);
        return;
      }
      // A new add ends any pass of this name. Only its own Test proves it.
      onTested(form.name, false);
      setMine(form.name);
      setReplacedOld(replaced);
      onChanged();
      await finish(form.name, replaced);
    } catch (err) {
      // Task 5189: a grant that changed reads the access again, and says so.
      setError(grantRefusal(err) ?? (err instanceof Error ? err.message : "The request failed. Try again."));
    } finally {
      setBusy(false);
    }
  }

  /** After the add: the Test of a key server, or the sign-in of an OAuth one. */
  async function finish(added: string, replaced: boolean) {
    const rows: Connection[] = (await api.getConnections().catch(() => null)) ?? [];
    const row = rows.find((r) => r.kind === "mcp" && mcpName(r) === added) ?? null;
    if (entry.signin === "key") {
      const test = await api.testMcp(added).catch((err: unknown) => ({
        ok: false,
        tools: null,
        error: err instanceof api.IntegrationsError ? (err.code ?? null) : null,
      }));
      if (test.ok) setToken("");
      onTested(added, test.ok);
      setResult({ ok: test.ok, text: testOutcome(test, entry), rowId: replaced ? null : (row?.id ?? null) });
      return;
    }
    if (row?.can_connect) {
      onSignin(added);
      return;
    }
    setResult({
      ok: false,
      text: !row
        ? `The server is added. Open Connected to finish. ${productName()} cannot read the list now.`
        : replaced
          ? REPLACED_NOT_CONNECTED
          : NOT_CONNECTED_YET,
      rowId: replaced ? null : (row?.id ?? null),
    });
  }

  // IN-9b: the card reads the connector list. Dark until the flag is on.
  const card =
    result?.ok && mine && resultCardEnabled()
      ? connectResultCard(mcpCardProvider(mine), { label: entry.label })
      : null;

  async function retest() {
    if (!mine) return;
    setBusy(true);
    try {
      await finish(mine, replacedOld);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!result?.rowId) return;
    setBusy(true);
    try {
      await api.disconnect(result.rowId);
      onChanged();
      onClose();
    } catch (err) {
      const text = grantRefusal(err) ?? (err instanceof Error ? err.message : "The server was not removed. Try again.");
      setResult({ ...result, text });
    } finally {
      setConfirmRemove(false);
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      onClose={() => {
        if (!busy) onClose();
      }}
      title={`Connect ${entry.label}`}
      description={entry.line}
      size="md"
      placement={isMobile ? "sheet" : "center"}
      closeLabel={`Close Connect ${entry.label}`}
    >
      <div className="min-h-0 overflow-y-auto">
        {result ? (
          <McpConnectResult
            result={result}
            busy={busy}
            onDone={onClose}
            onBack={entry.signin === "key" ? () => setResult(null) : null}
            backLabel={entry.own_address ? "Change the address or the token" : undefined}
            onRetest={entry.signin === "key" ? () => void retest() : null}
            onRemove={() => setConfirmRemove(true)}
            card={card}
            onStudio={(href) => router.push(href)}
          />
        ) : (
          <McpConnectForm
            entry={entry}
            variantId={variantId}
            name={name}
            token={token}
            address={address}
            alwaysConfirm={alwaysConfirm ?? false}
            busy={busy}
            off={off}
            checking={checking}
            error={error}
            existingNames={names === null ? null : names.filter((n) => n !== mine)}
            agreed={agreed}
            onVariant={pickVariant}
            onName={setName}
            onToken={setToken}
            onAddress={setAddress}
            onAlwaysConfirm={setAlwaysConfirm}
            onAgree={setAgreed}
            onCancel={onClose}
            onSubmit={() => void submit()}
          />
        )}
      </div>
      {mine ? (
        <ConfirmDialog
          open={confirmRemove}
          {...removeCopy(mine)}
          confirmVariant="destructive"
          busy={busy}
          onConfirm={() => void remove()}
          onCancel={() => {
            if (!busy) setConfirmRemove(false);
          }}
        />
      ) : null}
    </Modal>
  );
}
