"use client";

/**
 * API connections in the console (API-5, `api_connections.md` §2.9 and §2.11).
 *
 * Four parts, one file, because they are one flow:
 *
 * - `ConnectApiModal` is "Connect an API". The API keys view opens it in
 *   place of "Add API" when the gateway serves Zoho Books to this admin. It
 *   lists the T1 APIs of the connector list first. Connect asks the BFF for
 *   the Zoho consent URL, and the browser goes there. Under the list, the old
 *   custom path stays.
 * - API-11: Salesforce is listed only when its status route answers. Its
 *   Connect opens `SalesforceConnectForm` in the same dialog: the My Domain,
 *   the consumer key and the consumer secret. After a connect, the browser
 *   goes to `?api_connected=salesforce`, and the result card shows there.
 * - `ApiConnectReturn` lives in the Connections view, where Zoho sends the
 *   browser back. `?api_pick=` opens the pick sheet. `?api_connected=` reads
 *   the gateway status, and shows the result card only when the status says
 *   connected. `?api_connect_error=` shows its one sentence. Then the address
 *   is cleared.
 * - `ConnectResultCardView` is the result card of IN-9. It is never a modal.
 * - `UsedBySection` is the "used by" list of IN-10 in the connection sheet.
 *
 * `lib/apiConnect.ts` holds every decision and every word. This file only
 * draws them. Fences: `lib/apiConnect.test.ts` and `ApiConnect.test.tsx`.
 */

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { useViewMode } from "@/components/ViewModeProvider";
import type { Connector } from "@/lib/connectors";

import * as api from "../lib/api";
import type { Connection } from "../lib/connections";
import { cardWithApps } from "../lib/connectResult";
import { appNames, hasUsersList, usersKey } from "../lib/usedBy";
import { useCachedResource } from "@/lib/useCachedResource";
import {
  BOOKS_PROVIDER,
  CUSTOM_API_LINE,
  EMPTY_SALESFORCE_FORM,
  SALESFORCE_CONNECTED_HREF,
  SALESFORCE_DOMAIN_HINT,
  SALESFORCE_PROVIDER,
  SALESFORCE_SECRET_HINT,
  SALESFORCE_STEPS,
  apiReturn,
  chatLaterLine,
  listedApis,
  pickErrorText,
  pickIsOver,
  resultCardView,
  returnDecision,
  salesforceErrorText,
  salesforceFormError,
  t1Apis,
  withoutApiReturn,
  type BooksChoice,
  type BooksStatus,
  type PickCopy,
  type ResultCard,
  type SalesforceForm,
  type SalesforceStatus,
  type UsedBy,
} from "../lib/apiConnect";
import { connectionAct, type AttentionKeys, type ConnectionAct } from "../lib/connectionActs";
import { viewHref } from "../lib/views";
import { ActChip } from "./ConnectionList";
import { productName } from "@/lib/brand";

// ── The row of one T1 API ─────────────────────────────────────────────────

export function ApiConnectorRow({
  connector,
  act,
  busy,
  disabled,
  error,
  onConnect,
}: {
  connector: Connector;
  /** The one state and act of the connection (`connectionActs.ts`). */
  act: ConnectionAct;
  busy?: boolean;
  disabled?: boolean;
  error?: string | null;
  onConnect: () => void;
}) {
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-border bg-card p-3" data-api-connector={connector.id}>
      <div className="flex flex-wrap items-start gap-3">
        <Icon name="Plug" className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
        {/* At phone width the button goes under the words, so neither is squeezed. */}
        <div className="min-w-0 flex-1 basis-56">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-foreground">{connector.label}</span>
            {act.chip ? <ActChip chip={act.chip} /> : null}
          </div>
          <p className="break-words text-xs text-muted-foreground">{connector.unlocks}</p>
          {act.line ? (
            <p className="break-words text-xs text-muted-foreground" data-act-line="">
              {act.line}
            </p>
          ) : null}
          {chatLaterLine(connector) ? (
            <p className="break-words text-xs text-muted-foreground" data-chat-later="">
              {chatLaterLine(connector)}
            </p>
          ) : null}
        </div>
        <Button
          variant={act.kind === "manage" ? "secondary" : "primary"}
          size="sm"
          icon={act.icon}
          loading={busy}
          disabled={disabled}
          onClick={onConnect}
          data-api-connect={act.kind}
        >
          {act.label}
        </Button>
      </div>
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </li>
  );
}

/**
 * The words of the modal: whose rights each connection carries (D-API-3). Each
 * line names its API, so the Zoho sign-in never reads as the Salesforce one.
 */
export const CONNECT_API_NOTE =
  `Zoho Books: ${productName()} signs in to Zoho as you. The connection reads what your Zoho account can read.`;

/** API-11: the Salesforce line. It shows only when Salesforce is listed. */
export const CONNECT_SALESFORCE_NOTE =
  `Salesforce: ${productName()} signs in with the app that your org makes. The connection reads what its Run As user can read.`;

/** The last line: who may use a connection in the chat. */
export const CONNECT_ADMINS_NOTE = "When the chat can read a connection, only admins can use it there.";

/** The body of "Connect an API": the T1 list, then the old custom path. */
export function ConnectApiBody({
  apis,
  status,
  salesforce = null,
  busyId,
  error,
  errorFor = BOOKS_PROVIDER,
  onConnect,
  onManage,
  onCustom,
}: {
  apis: readonly Connector[];
  status: BooksStatus | null;
  /** API-11: the Salesforce status, or null while its route does not answer. */
  salesforce?: SalesforceStatus | null;
  busyId: string | null;
  error: string | null;
  /**
   * AROH-API-CONNECT (task 6361): the provider that `error` belongs to. Only
   * its row shows it. The start error is the Zoho one, so the Salesforce row
   * never reads "no Zoho sign-in" (Salesforce has its own form and errors).
   */
  errorFor?: string;
  onConnect: (id: string) => void;
  /** Go to the connections list. A live connection asks for no sign-in. */
  onManage: () => void;
  onCustom: () => void;
}) {
  const none: AttentionKeys = { attention: "none" };
  const actOf = (c: Connector): ConnectionAct => {
    const found = c.id === BOOKS_PROVIDER ? status : c.id === SALESFORCE_PROVIDER ? salesforce : null;
    return (found && connectionAct(found, c.label, found.status !== null)) ?? connectionAct(none, c.label, false)!;
  };
  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex flex-col gap-1 text-xs text-muted-foreground">
        <p>{CONNECT_API_NOTE}</p>
        {listedApis(apis, salesforce).some((c) => c.id === SALESFORCE_PROVIDER) ? (
          <p>{CONNECT_SALESFORCE_NOTE}</p>
        ) : null}
        <p>{CONNECT_ADMINS_NOTE}</p>
      </div>
      <ul className="flex flex-col gap-2" aria-label={`APIs that ${productName()} connects`}>
        {listedApis(apis, salesforce).map((c) => {
          const act = actOf(c);
          return (
          <ApiConnectorRow
            key={c.id}
            connector={c}
            act={act}
            busy={busyId === c.id}
            disabled={busyId !== null && busyId !== c.id}
            error={busyId === null && c.id === errorFor ? error : null}
            onConnect={() => (act.kind === "manage" ? onManage() : onConnect(c.id))}
          />
          );
        })}
      </ul>
      <div className="flex flex-col gap-2 border-t border-border pt-3">
        <p className="text-xs text-muted-foreground">{CUSTOM_API_LINE}</p>
        <div>
          <Button variant="secondary" size="sm" icon="Plus" onClick={onCustom}>
            Add another API
          </Button>
        </div>
      </div>
    </div>
  );
}

// ── The Salesforce form (API-11) ──────────────────────────────────────────

type SalesforceFieldError = { field: keyof SalesforceForm; text: string } | null;

function FormField({
  id,
  label,
  hint,
  error,
  children,
}: {
  id: string;
  label: string;
  hint?: string;
  error?: string | null;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </label>
      {children}
      {error ? (
        <span id={`${id}-error`} role="alert" className="break-words text-[11px] text-destructive">
          {error}
        </span>
      ) : hint ? (
        <span id={`${id}-hint`} className="break-words text-[11px] text-muted-foreground">
          {hint}
        </span>
      ) : null}
    </div>
  );
}

/**
 * The Salesforce form: the steps in Salesforce, then the My Domain, the
 * consumer key and the consumer secret. A field error sits under its field.
 * A refusal of the gateway sits under the form.
 */
export function SalesforceConnectForm({
  form,
  busy,
  fieldError,
  error,
  onChange,
  onBack,
  onSubmit,
}: {
  form: SalesforceForm;
  busy: boolean;
  fieldError: SalesforceFieldError;
  error: string | null;
  onChange: (next: SalesforceForm) => void;
  onBack: () => void;
  onSubmit: () => void;
}) {
  const base = useId();
  const ids = { domain: `${base}-domain`, clientId: `${base}-key`, clientSecret: `${base}-secret` };
  const field = (key: keyof SalesforceForm) => ({
    id: ids[key],
    value: form[key],
    disabled: busy,
    "aria-invalid": fieldError?.field === key ? true : undefined,
    "aria-describedby": fieldError?.field === key ? `${ids[key]}-error` : `${ids[key]}-hint`,
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => onChange({ ...form, [key]: e.target.value }),
  });
  return (
    <form
      className="flex flex-col gap-4 p-4"
      data-salesforce-form=""
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (!busy) onSubmit();
      }}
    >
      <div className="flex flex-col gap-1">
        <p className="text-xs text-muted-foreground">Do these steps in Salesforce first.</p>
        <ol className="flex list-decimal flex-col gap-1 pl-5 text-xs text-foreground">
          {SALESFORCE_STEPS.map((step) => (
            <li key={step} className="break-words">
              {step}
            </li>
          ))}
        </ol>
      </div>
      <FormField id={ids.domain} label="My Domain" hint={SALESFORCE_DOMAIN_HINT}
        error={fieldError?.field === "domain" ? fieldError.text : null}>
        <Input {...field("domain")} inputMode="url" autoComplete="off" spellCheck={false}
          placeholder="acme.my.salesforce.com" />
      </FormField>
      <FormField id={ids.clientId} label="Consumer key"
        error={fieldError?.field === "clientId" ? fieldError.text : null}>
        <Input {...field("clientId")} autoComplete="off" spellCheck={false} />
      </FormField>
      <FormField id={ids.clientSecret} label="Consumer secret" hint={SALESFORCE_SECRET_HINT}
        error={fieldError?.field === "clientSecret" ? fieldError.text : null}>
        <Input {...field("clientSecret")} type="password" autoComplete="off" spellCheck={false} />
      </FormField>
      {error ? (
        <p role="alert" className="break-words text-xs text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={onBack}>
          Back to the list
        </Button>
        <Button type="submit" variant="primary" size="sm" icon="LogIn" loading={busy} disabled={busy}
          data-salesforce-submit="">
          {busy ? "Connecting…" : "Connect Salesforce"}
        </Button>
      </div>
    </form>
  );
}

/** "Connect an API", in the one dialog primitive. */
export function ConnectApiModal({
  status,
  onClose,
  onCustom,
  focus = null,
}: {
  status: BooksStatus | null;
  onClose: () => void;
  onCustom: () => void;
  /** INT-UX: a catalog card names its provider, and Salesforce opens its form at once. */
  focus?: string | null;
}) {
  const { isMobile } = useViewMode();
  const router = useRouter();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // API-11: the Salesforce status. Null while its route does not answer, so
  // the list holds no Salesforce row and no form can open.
  const [salesforce, setSalesforce] = useState<SalesforceStatus | null>(null);
  const [sfOpen, setSfOpen] = useState(focus === SALESFORCE_PROVIDER);
  const [sfForm, setSfForm] = useState<SalesforceForm>(EMPTY_SALESFORCE_FORM);
  const [sfFieldError, setSfFieldError] = useState<SalesforceFieldError>(null);
  const [sfError, setSfError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api
      .getSalesforceStatus()
      .then((s) => {
        if (live) setSalesforce(s);
      })
      .catch(() => {
        if (live) setSalesforce(null);
      });
    return () => {
      live = false;
    };
  }, []);

  async function connectSalesforce() {
    const problem = salesforceFormError(sfForm);
    setSfFieldError(problem);
    setSfError(null);
    if (problem) return;
    setBusyId(SALESFORCE_PROVIDER);
    try {
      const done = await api.connectSalesforce(sfForm);
      setSfForm(EMPTY_SALESFORCE_FORM);
      if (done.connected) {
        // The result card shows in the Connections view, as after a Zoho return.
        router.push(SALESFORCE_CONNECTED_HREF);
        onClose();
        return;
      }
      setSfError(salesforceErrorText(null));
    } catch (err) {
      setSfError(err instanceof Error ? err.message : salesforceErrorText(null));
    } finally {
      setBusyId(null);
    }
  }

  async function connect(id: string) {
    if (id === SALESFORCE_PROVIDER) {
      if (salesforce === null) return;
      setError(null);
      setSfOpen(true);
      return;
    }
    // Zoho Books is the one T1 API with a consent flow (API-2).
    if (id !== BOOKS_PROVIDER) return;
    setBusyId(id);
    setError(null);
    try {
      const url = await api.startBooks();
      // The URL is the gateway's, checked by the BFF: https, no user info.
      window.location.assign(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : `${productName()} cannot start the Zoho sign-in. Try again.`);
      setBusyId(null);
    }
  }

  return (
    <Modal
      open
      onClose={() => {
        if (busyId === null) onClose();
      }}
      title={sfOpen ? "Connect Salesforce" : "Connect an API"}
      description={
        sfOpen
          ? `${productName()} signs in with your org's own app.`
          : `Connect a system that ${productName()} knows.`
      }
      size="md"
      placement={isMobile ? "sheet" : "center"}
      closeLabel="Close Connect an API"
    >
      {sfOpen && salesforce !== null ? (
        <SalesforceConnectForm
          form={sfForm}
          busy={busyId === SALESFORCE_PROVIDER}
          fieldError={sfFieldError}
          error={sfError}
          onChange={setSfForm}
          onBack={() => {
            setSfOpen(false);
            setSfFieldError(null);
            setSfError(null);
          }}
          onSubmit={() => void connectSalesforce()}
        />
      ) : (
        <ConnectApiBody
          apis={t1Apis()}
          status={status}
          salesforce={salesforce}
          busyId={busyId}
          error={error}
          onConnect={(id) => void connect(id)}
          onManage={() => {
            router.push(viewHref("connections", {}, true));
            onClose();
          }}
          onCustom={onCustom}
        />
      )}
    </Modal>
  );
}

// ── The pick of a Zoho Books organization ─────────────────────────────────

export function BooksPickBody({
  choices,
  copy,
  pickingId,
  error,
  over,
  restarting,
  onPick,
  onStartAgain,
}: {
  choices: readonly BooksChoice[];
  /** The words of the sheet, and the mark of the organization used before (`pickCopy`). */
  copy: PickCopy;
  pickingId: string | null;
  error: string | null;
  /** True when the pick cannot go on, so the sheet offers a new connect. */
  over: boolean;
  /** True while the new connect starts: the button waits, and a second click does nothing. */
  restarting?: boolean;
  onPick: (id: string) => void;
  onStartAgain: () => void;
}) {
  return (
    <div className="flex flex-col gap-3 p-4">
      <p className="text-xs text-muted-foreground">{copy.line}</p>
      {/* A refused pick has its own line and step, so the note goes. */}
      {copy.note && !over ? (
        <p className="break-words rounded-lg bg-secondary px-3 py-2 text-xs text-foreground" data-books-previous="">
          {copy.note}
        </p>
      ) : null}
      <ul className="flex flex-col gap-2" aria-label="Zoho Books organizations">
        {choices.map((c) => (
          <li
            key={c.id}
            className="flex items-center gap-3 rounded-lg border border-border bg-card p-3"
            data-books-choice={c.id}
          >
            <Icon name="Building2" className="h-4 w-4 shrink-0 text-muted-foreground" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="min-w-0 break-words text-sm text-foreground">{c.name}</span>
                {copy.marked === c.id ? <Badge size="md">{copy.markLabel}</Badge> : null}
              </div>
              <div className="text-[11px] text-muted-foreground">Organization ID {c.id}</div>
            </div>
            <Button
              variant="secondary"
              size="sm"
              loading={pickingId === c.id}
              disabled={over || (pickingId !== null && pickingId !== c.id)}
              onClick={() => onPick(c.id)}
            >
              Use this one
            </Button>
          </li>
        ))}
      </ul>
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
      {over ? (
        <div>
          <Button
            variant="primary"
            size="sm"
            icon="LogIn"
            loading={restarting}
            disabled={restarting}
            onClick={onStartAgain}
            data-books-start-again=""
          >
            Connect Zoho Books again
          </Button>
        </div>
      ) : null}
    </div>
  );
}

// ── The result card (IN-9) ────────────────────────────────────────────────

export function ConnectResultCardView({
  card,
  onNext,
  onDismiss,
  className = "mx-4 mt-3",
  connection = null,
}: {
  card: ResultCard;
  /**
   * IN-10c: the row that the connect made. With it, the card reads what uses
   * the connection and lists the apps. Without it, or with the route dark, a
   * mailbox row or a failed read, the card stays as it was made.
   */
  connection?: Pick<Connection, "id" | "kind"> | null;
  onNext: (href: string) => void;
  /** Absent in a panel that closes by itself: then no close button draws. */
  onDismiss?: () => void;
  /** The outer spacing. The console view uses the default. */
  className?: string;
}) {
  const usersId = connection && hasUsersList(connection) ? connection.id : null;
  const users = useCachedResource(usersId ? usersKey(usersId) : null, () =>
    api.getConnectionUsers(usersId ?? ""),
  );
  const view = resultCardView(cardWithApps(card, appNames(users.data)));
  return (
    <section
      role="status"
      aria-label={view.title}
      className={`${className} flex items-start gap-3 rounded-lg border border-border bg-card p-3`}
      data-result-card={card.provider}
    >
      <Icon name="CircleCheck" className="mt-0.5 h-4 w-4 shrink-0 text-success" />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <p className="text-sm font-medium text-foreground">{view.title}</p>
        {view.lines.map((line) => (
          <p key={line} className="break-words text-xs text-muted-foreground">
            {line}
          </p>
        ))}
        {view.next ? (
          <div className="pt-1">
            <Button variant="secondary" size="sm" icon="ArrowRight" onClick={() => onNext(view.next!.href)}>
              {view.next.label}
            </Button>
          </div>
        ) : null}
      </div>
      {onDismiss ? (
        <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close the result" onClick={onDismiss} />
      ) : null}
    </section>
  );
}

// ── Used by (IN-10) ───────────────────────────────────────────────────────

export function UsedBySection({ usedBy }: { usedBy: UsedBy }) {
  return (
    <div className="flex flex-col gap-1" data-used-by="">
      <span className="text-xs text-muted-foreground">Used by</span>
      {usedBy.names.length > 0 ? (
        <>
          {usedBy.line ? <p className="text-sm text-foreground">{usedBy.line}</p> : null}
          <ul className="flex flex-col gap-0.5 text-sm text-foreground">
            {usedBy.names.map((n, i) => (
              <li key={`${i}:${n}`} className="break-words">
                {n}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-sm text-foreground">{usedBy.line}</p>
      )}
      {usedBy.more ? <p className="text-xs text-muted-foreground">{usedBy.more}</p> : null}
    </div>
  );
}

// ── The return from Zoho ──────────────────────────────────────────────────

/**
 * Reads the return of the Zoho Books consent in the Connections view. Only
 * the gateway status decides: a link that names a return does nothing for an
 * org that the flag does not hold, because the status route is then 404.
 */
export function ApiConnectReturn({
  onConnected,
  rows = [],
}: {
  onConnected: () => void;
  /** IN-10c: the connection list, so the card finds the row of its provider. */
  rows?: readonly Connection[];
}) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const toast = useToast();
  const { isMobile } = useViewMode();
  const ret = apiReturn(searchParams);
  const handled = useRef<string | null>(null);
  const [pick, setPick] = useState<{ handle: string; choices: BooksChoice[]; copy: PickCopy } | null>(null);
  const [pickingId, setPickingId] = useState<string | null>(null);
  const [pickError, setPickError] = useState<string | null>(null);
  const [pickOver, setPickOver] = useState(false);
  const [card, setCard] = useState<ResultCard | null>(null);
  const [restarting, setRestarting] = useState(false);

  const clear = () =>
    router.replace(withoutApiReturn(pathname || "/integrations", new URLSearchParams(searchParams)), {
      scroll: false,
    });

  const key = ret ? searchParams.toString() : null;
  useEffect(() => {
    if (!ret || key === null || handled.current === key) return;
    handled.current = key;
    let live = true;
    let done = false;
    void (async () => {
      let status: BooksStatus | SalesforceStatus | null = null;
      try {
        status =
          ret.kind === "pick"
            ? await api.getBooksPick(ret.pick)
            : ret.kind === "connected" && ret.provider === SALESFORCE_PROVIDER
              ? await api.getSalesforceStatus()
              : await api.getBooksStatus();
      } catch {
        status = null;
      }
      if (!live) return;
      done = true;
      // `returnDecision` holds every rule. A null status (the route is dark,
      // or this member may not manage it) does nothing at all.
      const next = returnDecision(ret, status);
      if (next.kind === "pick" && ret.kind === "pick") {
        setPick({ handle: ret.pick, choices: next.choices, copy: next.copy });
        return;
      }
      if (next.kind === "card") {
        setCard(next.card);
        onConnected();
      } else if (next.kind === "toast") {
        toast.show({ key: "integrations-api-connect", variant: "error", title: next.text });
      }
      clear();
    })();
    return () => {
      live = false;
      // A cleanup before the answer drops that answer, so the next run reads
      // again. React runs each effect twice in development.
      if (!done) handled.current = null;
    };
    // `clear` and `toast` change on each render. The key holds the one return.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  // P2 of the review: a tab that closes with the sheet open asks the gateway
  // to revoke the pending token. Best effort: a beacon, never a wait.
  const openHandle = pick?.handle ?? null;
  useEffect(() => {
    if (openHandle === null) return;
    const onHide = () => api.cancelBooksBeacon(openHandle);
    window.addEventListener("pagehide", onHide);
    return () => window.removeEventListener("pagehide", onHide);
  }, [openHandle]);

  async function choose(id: string) {
    if (!pick) return;
    setPickingId(id);
    setPickError(null);
    try {
      const status = await api.pickBooks(pick.handle, id);
      setPick(null);
      clear();
      if (status.connected && status.card) {
        setCard(status.card);
        onConnected();
      }
    } catch (err) {
      const code = (err as api.IntegrationsError | null)?.code;
      setPickError(err instanceof Error ? err.message : pickErrorText(code));
      setPickOver(pickIsOver(code));
    } finally {
      setPickingId(null);
    }
  }

  async function startAgain() {
    setRestarting(true);
    try {
      window.location.assign(await api.startBooks());
    } catch (err) {
      setPickError(err instanceof Error ? err.message : pickErrorText(null));
      setRestarting(false);
    }
  }

  return (
    <>
      {card ? (
        <ConnectResultCardView
          card={card}
          onNext={(href) => router.push(href)}
          onDismiss={() => setCard(null)}
          connection={rows.find((r) => r.provider === card.provider) ?? null}
        />
      ) : null}
      {pick ? (
        <Modal
          open
          onClose={() => {
            if (pickingId !== null || restarting) return;
            // P2: the admin leaves the pick, so the gateway revokes its token.
            // Best effort: closing never waits for it.
            if (pick && !pickOver) void api.cancelBooks(pick.handle);
            setPick(null);
            setPickError(null);
            setPickOver(false);
            clear();
          }}
          title="Pick a Zoho Books organization"
          description={`${productName()} saves nothing until you pick one.`}
          size="md"
          placement={isMobile ? "sheet" : "center"}
          closeLabel="Close the pick"
        >
          <BooksPickBody
            choices={pick.choices}
            copy={pick.copy}
            pickingId={pickingId}
            error={pickError}
            over={pickOver}
            restarting={restarting}
            onPick={(id) => void choose(id)}
            onStartAgain={() => void startAgain()}
          />
        </Modal>
      ) : null}
    </>
  );
}
