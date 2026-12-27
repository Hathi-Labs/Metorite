"use client";

/**
 * "Connect a computer" (LCJ-2: it read "Pair a local connector") in the Add menu of Connections (LNK-4, spec
 * §3.8.4 and §3.8.8). No view is added.
 *
 * Three steps in one dialog. The admin types the code that the program on the
 * customer's machine shows. The approval screen then shows what the program
 * sent. The admin names the connector, picks who may use it and accepts the
 * data notice. Last, the done step says that the customer confirms on the
 * machine.
 *
 * The rules are in `lib/connectorPairing.ts`, the words of the notice in
 * `lib/connectorNotice.ts`, and the requests in `lib/connectorApi.ts`. The
 * access picker is the one of `WhoCanUse.tsx`.
 *
 * LCJ-1 (task 5677): `ConnectGuideModal.tsx` reuses this dialog. It sets the
 * title, puts its guide above and below the code field, and gives the line
 * of the done step. With no such prop, every screen stays as LNK-4 drew it.
 */

import { useEffect, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import Input from "@/components/ui/Input";
import Modal, { type ModalSize } from "@/components/ui/Modal";
import { useCachedResource } from "@/lib/useCachedResource";
import { relativeTime } from "@/lib/taskCard";

import * as api from "../lib/api";
import { PairError, approvePairing, lookupPairing } from "../lib/connectorApi";
import { CONNECTOR_NOTICE_DRAFT_MARK, CONNECTOR_NOTICE_PARAGRAPHS, CONNECTOR_NOTICE_TICK } from "../lib/connectorNotice";
import type { Connection } from "../lib/connections";
import {
  EXPIRED_TEXT,
  KIND_FACT_LABEL,
  URL_CLASH_TEXT,
  accessChoices,
  approveBlock,
  approveBody,
  connectTitle,
  countdown,
  defaultForm,
  reconnectForm,
  downloadUrl,
  editForm,
  formatCode,
  isBcKind,
  isExpired,
  kindLabel,
  nameClash,
  namePlaceholders,
  nameProblem,
  normaliseCode,
  programName,
  freeName,
  replaceWarning,
  successLine,
  type AccessState,
  type ApproveBlock,
  type ApproveForm,
  type Lookup,
  type NameClash,
} from "../lib/connectorPairing";
import {
  filterChoices,
  groupChoices,
  personChoices,
  toggleValue,
} from "../lib/whoCanUse";
import { acceptedStampOf } from "../lib/connectorLink";
import { Field } from "./AddMcpModal";
import ConnectorDownloadButton from "./ConnectorDownloadButton";
import { Picker, type PickList } from "./WhoCanUse";

const ACCESS_STATE_KEY = "integrations:link-access-state";
const GROUPS_KEY = "integrations:access-groups";
const PEOPLE_KEY = "integrations:access-people";

/**
 * One scroll body with a pinned footer, as `WhoCanUseBody` draws it. The popup
 * of `Modal` is `overflow-hidden`, so a tall step must scroll inside itself.
 * The footer holds the error line and the buttons, so they always show.
 */
function StepShell({ body, footer }: { body: React.ReactNode; footer: React.ReactNode }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div data-step-body="" className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
        {body}
      </div>
      <div data-step-footer="" className="flex shrink-0 flex-col gap-2 border-t border-border px-4 py-3">
        {footer}
      </div>
    </div>
  );
}

function ErrorLine({ text }: { text: string }) {
  return (
    <p role="alert" className="rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
      {text}
    </p>
  );
}

// ── Step 1: the code ──────────────────────────────────────────────────────

export function CodeStep({
  code,
  error,
  busy,
  disabled = false,
  blocked = null,
  downloadHref = null,
  downloadMacos = false,
  intro = null,
  outro = null,
  codeFocus = false,
  onRetry,
  onCode,
  onLookup,
  onCancel,
}: {
  code: string;
  /** LCJ-5: the code box takes the focus when the dialog opens ("Connect again"). */
  codeFocus?: boolean;
  error: string | null;
  busy: boolean;
  disabled?: boolean;
  /** The access read failed. The form stays shut until a read works. */
  blocked?: string | null;
  /** LNK-5: where the installer downloads. Null draws no button (the signal is off). */
  downloadHref?: string | null;
  /** CONN-11f: the macOS button shows too. */
  downloadMacos?: boolean;
  /** LCJ-1: the guide above the code field. Null draws nothing. */
  intro?: React.ReactNode;
  /** LCJ-1: the guide below the code field. Null draws nothing. */
  outro?: React.ReactNode;
  onRetry?: () => void;
  onCode: (next: string) => void;
  onLookup: () => void;
  onCancel: () => void;
}) {
  // LCJ-5: "Connect again" asks for the code. On a cold open the box is still
  // disabled while the access read loads, so the Modal cannot focus it. Focus
  // it once, as soon as it is enabled.
  const codeRef = useRef<HTMLInputElement>(null);
  const focusedOnce = useRef(false);
  const codeShut = disabled || Boolean(blocked);
  useEffect(() => {
    if (!codeFocus || codeShut || focusedOnce.current) return;
    focusedOnce.current = true;
    codeRef.current?.focus();
  }, [codeFocus, codeShut]);
  return (
    <form
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault();
        if (!disabled && !blocked && normaliseCode(code)) onLookup();
      }}
    >
      <StepShell
        body={
          <>
            {intro}
            <Field label={`Code from the ${programName()}`} hint={`The ${programName()} on that computer shows it. Case and the dash do not matter.`}>
              <Input
                value={code}
                onChange={(e) => onCode(formatCode(e.target.value))}
                placeholder="XXXX-XXXX"
                ref={codeRef}
                autoFocus={codeFocus}
                data-code-input=""
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                disabled={disabled || Boolean(blocked)}
              />
            </Field>
            {downloadHref ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2">
                <p className="min-w-0 text-xs text-muted-foreground">
                  {`Is the ${programName()} not on that computer yet? Install it first. It then shows the code.`}
                </p>
                <ConnectorDownloadButton href={downloadHref} macos={downloadMacos} />
              </div>
            ) : null}
            {blocked ? (
              <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
                <span className="min-w-0 break-words">{blocked}</span>
                <Button type="button" variant="secondary" size="sm" icon="RefreshCw" onClick={onRetry}>
                  Try again
                </Button>
              </div>
            ) : null}
            {outro}
          </>
        }
        footer={
          <>
      {error ? <ErrorLine text={error} /> : null}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          variant="primary"
          size="sm"
          type="submit"
          loading={busy}
          disabled={disabled || Boolean(blocked) || normaliseCode(code) === null}
        >
          Look up
        </Button>
      </div>
          </>
        }
      />
    </form>
  );
}

// ── Step 2: the approval ──────────────────────────────────────────────────

function Fact({ label, value }: { label: string; value: string | null | undefined }) {
  if (!value) return null;
  return (
    <div className="flex gap-2 text-xs">
      <dt className="w-28 shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words text-foreground">{value}</dd>
    </div>
  );
}

function when(iso: string | null): string | null {
  if (!iso) return null;
  const rel = relativeTime(iso);
  return rel ? `${new Date(iso).toLocaleString()} (${rel})` : null;
}

const BLOCK_NOTE: Record<ApproveBlock, string> = {
  expired: EXPIRED_TEXT,
  rows_unknown: "Could not read the connections. Try again.",
  notice_stale: "Reload the page to read the new data notice.",
  name_url: URL_CLASH_TEXT,
  replace: `Confirm that you replace the ${programName()}.`,
  name: "Give the connection a valid name.",
  nobody: "Pick one team or person, or choose another option.",
  other_domain: "Confirm that you know this company.",
  notice: "Accept the data notice to approve.",
};

export function ApproveStep({
  lookup,
  form,
  access,
  clash,
  nowMs,
  noticeStale,
  ended,
  rowsUnknown,
  teams,
  members,
  query,
  error,
  busy,
  onForm,
  onQuery,
  onApprove,
  onBack,
}: {
  lookup: Lookup;
  form: ApproveForm;
  access: AccessState;
  /** The row of the same name, if any. */
  clash: NameClash;
  nowMs: number;
  /** The server holds a newer notice. This page must reload. */
  noticeStale: boolean;
  /** The server said the code is wrong, used or expired. */
  ended: boolean;
  /** The connection list did not read. Approve stays off. */
  rowsUnknown: boolean;
  teams: PickList;
  members: PickList;
  query: string;
  error: string | null;
  busy: boolean;
  onForm: (next: ApproveForm) => void;
  onQuery: (value: string) => void;
  onApprove: () => void;
  onBack: () => void;
}) {
  const set = (patch: Partial<ApproveForm>) => onForm(editForm(form, patch));
  const expired = ended || isExpired(lookup, nowMs);
  const left = countdown(lookup, nowMs);
  const block = approveBlock(form, lookup, access, { clash, expired, noticeStale, rowsUnknown });
  const nameError = form.name ? nameProblem(form.name) : null;
  return (
    <StepShell
      body={
        <>
      <dl className="flex flex-col gap-1 rounded-lg border border-border px-3 py-2">
        <Fact label="Computer" value={lookup.machine} />
        <Fact label={KIND_FACT_LABEL} value={kindLabel(lookup.kind)} />
        <Fact label="Version" value={lookup.version} />
        {isBcKind(lookup.kind) ? null : <Fact label="Tally release" value={lookup.tally_release} />}
        <Fact label="Companies" value={lookup.companies?.join(", ")} />
        <Fact label="Company domain" value={lookup.domain} />
        <Fact label="Source address" value={lookup.source_addr} />
        <Fact label="Started" value={when(lookup.started_at)} />
        <Fact label="Code expires" value={when(lookup.expires_at)} />
      </dl>
      {expired ? (
        <p role="alert" className="text-xs text-destructive">
          {EXPIRED_TEXT}
        </p>
      ) : left ? (
        <p role="status" className="text-xs text-muted-foreground">
          Code ends in {left}
        </p>
      ) : null}

      {!lookup.domain_matches ? (
        <div role="alert" className="flex flex-col gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-foreground">
          <p className="flex items-start gap-2">
            <Icon name="AlertTriangle" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
            <span>
              The {programName()} named the company domain {lookup.domain}. Your organization is{" "}
              {lookup.org_domain ?? "not set"}. Approve only if you know this company.
            </span>
          </p>
          <label className="flex items-center gap-2">
            <Checkbox checked={form.confirmOther} onChange={(e) => set({ confirmOther: e.target.checked })} />
            <span>I know this company</span>
          </label>
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-3">
        <Field label="Name" hint={nameError ?? "Filled in for you. It shows in Connections, and you cannot change it later."}>
          <Input value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder={namePlaceholders(lookup.kind).name} />
        </Field>
        <Field label="Label (optional)">
          <Input value={form.label} onChange={(e) => set({ label: e.target.value })} placeholder={namePlaceholders(lookup.kind).label} />
        </Field>
      </div>

      {clash.kind === "link" ? (
        <div role="alert" className="flex flex-col gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-foreground">
          <p>{replaceWarning(clash, form.name, lookup.machine)}</p>
          <label className="flex items-center gap-2">
            <Checkbox checked={form.confirmReplace} onChange={(e) => set({ confirmReplace: e.target.checked })} />
            <span>{`I understand the ${programName()} there stops`}</span>
          </label>
        </div>
      ) : null}
      {clash.kind === "url" ? <ErrorLine text={URL_CLASH_TEXT} /> : null}

      <div role="radiogroup" aria-label="Who can use it" className="flex flex-col gap-1.5">
        <span className="text-xs font-semibold text-foreground">Who can use it</span>
        {accessChoices(access).map((c) => (
          <Button
            key={c.value}
            variant="secondary"
            size="none"
            layout="flex flex-col items-start"
            role="radio"
            aria-checked={form.mode === c.value}
            selected={form.mode === c.value}
            disabled={busy}
            onClick={() => set({ mode: c.value })}
            className="gap-0.5 px-3 py-2 text-left"
          >
            <span className="text-sm font-medium text-foreground">{c.label}</span>
            <span className="text-xs text-muted-foreground">{c.description}</span>
          </Button>
        ))}
        {access === "off" ? (
          <p className="text-[11px] text-muted-foreground">
            Your organization has no per-person access rules. Each member whose role allows integrations can use this connection.
          </p>
        ) : null}
        {access === "no_manage" ? (
          <p className="text-[11px] text-muted-foreground">
            Choosing people needs the permission admin:access:manage. You do not hold it. An admin who holds it can open this connection to chosen people after you approve.
          </p>
        ) : null}
      </div>

      {access === "on" && form.mode === "chosen" ? (
        <div className="flex flex-col gap-3">
          <Picker
            title="Teams"
            list={teams}
            picked={form.groups}
            onToggle={(slug) => set({ groups: toggleValue(form.groups, slug) })}
            empty="No teams yet."
            disabled={busy}
          />
          <Picker
            title="People"
            list={members}
            picked={form.people}
            query={query}
            onQuery={onQuery}
            onToggle={(email) => set({ people: toggleValue(form.people, email) })}
            empty="No members yet."
            disabled={busy}
          />
        </div>
      ) : null}

      <section aria-label="Data notice" className="flex flex-col gap-2 rounded-lg border border-border px-3 py-2">
        <h3 className="flex flex-wrap items-baseline gap-2 text-xs font-semibold text-foreground">
          Data notice
          <span className="text-[11px] font-normal text-muted-foreground">{CONNECTOR_NOTICE_DRAFT_MARK}</span>
        </h3>
        {CONNECTOR_NOTICE_PARAGRAPHS.map((p) => (
          <p key={p} className="text-xs text-muted-foreground">
            {p}
          </p>
        ))}
        <label className="flex items-center gap-2 text-xs text-foreground">
          <Checkbox checked={form.accepted} onChange={(e) => set({ accepted: e.target.checked })} />
          <span>{CONNECTOR_NOTICE_TICK}</span>
        </label>
      </section>

        </>
      }
      footer={
        <>
      {error ? <ErrorLine text={error} /> : null}
      {block && !busy && block !== "expired" ? <p className="text-[11px] text-muted-foreground">{BLOCK_NOTE[block]}</p> : null}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" disabled={busy} onClick={onBack}>
          Back
        </Button>
        <Button variant="primary" size="sm" loading={busy} disabled={block !== null} onClick={onApprove}>
          Approve
        </Button>
      </div>
        </>
      }
    />
  );
}

// ── Step 3: done ──────────────────────────────────────────────────────────

export function DoneStep({
  machine,
  line = null,
  onClose,
}: {
  machine: string;
  /** LCJ-1: a line in place of the default one. Null keeps the LNK-4 line. */
  line?: React.ReactNode;
  onClose: () => void;
}) {
  return (
    <StepShell
      body={
        <p role="status" className="text-sm text-foreground">
          {line ?? successLine(machine)}
        </p>
      }
      footer={
        <div className="flex justify-end">
          <Button variant="primary" size="sm" onClick={onClose}>
            Done
          </Button>
        </div>
      }
    />
  );
}

// ── The dialog ────────────────────────────────────────────────────────────

export default function ConnectorPairModal({
  rows,
  download = false,
  downloadMacos = false,
  title = "Connect a computer",
  description = `Approve the ${programName()} that runs on the computer.`,
  size = "md",
  intro = null,
  outro = null,
  codeFocus = false,
  reconnectName = null,
  doneLine,
  anotherOf = null,
  onClose,
  onPaired,
}: {
  /** The connection rows, so a name that exists shows before the request. Null: the read failed. */
  rows: readonly Connection[] | null;
  /** LNK-5: `LINK_DOWNLOAD_ON` is on, as the page read it. */
  download?: boolean;
  /** CONN-11f: `LINK_DOWNLOAD_MACOS_ON` is on too, as the page read it. */
  downloadMacos?: boolean;
  /** LCJ-1: the words and the guide of a connect dialog. The defaults are LNK-4's. */
  title?: string;
  description?: string;
  size?: ModalSize;
  intro?: React.ReactNode;
  outro?: React.ReactNode;
  /** LCJ-5: the code box takes the focus when the dialog opens. */
  codeFocus?: boolean;
  /**
   * LCJ-5: "Connect again" pairs this link row again. The form starts on its name and label, so
   * the approval replaces the row (with the replace confirmation) and never adds a second one.
   */
  reconnectName?: string | null;
  /** LCJ-1: the line after the approval, from the approved name and machine. */
  doneLine?: (done: { machine: string; name: string; priorStamp: string | null }) => React.ReactNode;
  /** LCJ-6: "Add another office". The name of the row it adds to. The suggested name never equals a row name. */
  anotherOf?: string | null;
  onClose: () => void;
  /** The connection list reads again after an approval. */
  onPaired: () => void;
}) {
  const { access: who } = useAccess();
  // §3.9 (d): 404 is an org off the flag, 403 is an admin with no
  // `admin:access:manage`. A failed read is neither: the form stays shut.
  const rules = useCachedResource(ACCESS_STATE_KEY, api.getIntegrationAccessState);
  const access: AccessState | null = rules.data ?? null;
  // LNK-5: the page read the signal before it opened this dialog, so the box
  // never appears after the dialog draws and the buttons never move.
  const downloadHref = download ? downloadUrl() : null;
  const teamsRead = useCachedResource(GROUPS_KEY, api.getAccessGroups);
  const peopleRead = useCachedResource(PEOPLE_KEY, api.getAccessPeople);

  const [code, setCode] = useState("");
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const [form, setForm] = useState<ApproveForm | null>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [off, setOff] = useState(false);
  const [noticeStale, setNoticeStale] = useState(false);
  const [ended, setEnded] = useState(false);
  const [doneMachine, setDoneMachine] = useState<string | null>(null);
  const [doneName, setDoneName] = useState("");
  const [priorStamp, setPriorStamp] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  // The live countdown of the code. It runs only on the approval step.
  useEffect(() => {
    if (!lookup || doneMachine) return;
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, [lookup, doneMachine]);

  const blocked =
    access === null && !rules.loading
      ? `Could not read who can use integrations.${rules.error ? ` ${rules.error}` : ""}`
      : null;

  async function runLookup() {
    const typed = normaliseCode(code);
    if (!typed || access === null) return;
    setBusy(true);
    setError(null);
    try {
      const found = await lookupPairing(typed);
      setLookup(found);
      setNowMs(Date.now());
      setEnded(false);
      setNoticeStale(false);
      const first = defaultForm(who.email ?? "", found.machine, access, found.kind);
      // LCJ-6: another office takes a free name. LCJ-5: Connect again keeps the name of its row.
      setForm(anotherOf ? { ...first, name: freeName(first.name, rows) } : reconnectForm(first, rows, reconnectName, found.kind));
    } catch (err) {
      if (err instanceof PairError && err.failure.kind === "off") setOff(true);
      setError(err instanceof Error ? err.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runApprove() {
    if (!lookup || !form || access === null) return;
    const clash = nameClash(form.name, rows ?? []);
    if (approveBlock(form, lookup, access, {
        clash, expired: ended || isExpired(lookup, Date.now()), noticeStale, rowsUnknown: rows === null,
      })) {
      return;
    }
    setBusy(true);
    setError(null);
    // LCJ-1c: the stamp of the row of this name before the approval. A re-pair keeps the name.
    const prior = acceptedStampOf(rows, form.name);
    try {
      const approved = await approvePairing(approveBody(code, form));
      setDoneName(approved.name);
      // A name the server changed has no prior row.
      setPriorStamp(approved.name === form.name ? prior : null);
      setDoneMachine(lookup.machine);
      onPaired();
    } catch (err) {
      if (err instanceof PairError) {
        const f = err.failure;
        // A refusal never wipes the typed name, label or picks.
        if (f.kind === "notice_changed") setNoticeStale(true);
        if (f.kind === "wrong") setEnded(true);
        if (f.kind === "domain_mismatch") {
          // The lookup said the domain matched. Show the confirm box.
          setLookup({
            ...lookup,
            domain_matches: false,
            domain: f.domain ?? lookup.domain,
            org_domain: f.orgDomain ?? lookup.org_domain,
          });
        }
        setError(f.text);
      } else {
        setError(err instanceof Error ? err.message : "The request failed.");
      }
    } finally {
      setBusy(false);
    }
  }

  const keep = (stored: string[]) => Array.from(new Set(stored));
  const teams: PickList = {
    options: groupChoices(teamsRead.data ?? [], keep(form?.groups ?? []), teamsRead.data !== undefined),
    loading: teamsRead.loading,
    error: teamsRead.data === undefined ? teamsRead.error : null,
    onRetry: teamsRead.refresh,
  };
  const members: PickList = {
    options: filterChoices(
      personChoices(peopleRead.data ?? [], keep(form?.people ?? []), peopleRead.data !== undefined),
      "",
    ),
    loading: peopleRead.loading,
    error: peopleRead.data === undefined ? peopleRead.error : null,
    onRetry: peopleRead.refresh,
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={lookup && !doneMachine ? connectTitle(lookup.kind, lookup.machine) : title}
      description={description}
      size={size}
      closeLabel="Close"
      // LCJ-5: "Connect again" opens the dialog for the code. The Modal moves
      // the focus to its first control (Close), so `autoFocus` alone loses.
      initialFocus={
        codeFocus ? () => document.querySelector<HTMLElement>("[data-code-input]") ?? true : undefined
      }
    >
      {doneMachine ? (
        <DoneStep
          machine={doneMachine}
          line={doneLine ? doneLine({ machine: doneMachine, name: doneName, priorStamp }) : null}
          onClose={onClose}
        />
      ) : lookup && form && access ? (
        <ApproveStep
          lookup={lookup}
          form={form}
          access={access}
          clash={nameClash(form.name, rows ?? [])}
          rowsUnknown={rows === null}
          nowMs={nowMs}
          noticeStale={noticeStale}
          ended={ended}
          teams={teams}
          members={members}
          query={query}
          error={error}
          busy={busy}
          onForm={setForm}
          onQuery={setQuery}
          onApprove={runApprove}
          onBack={() => {
            setLookup(null);
            setForm(null);
            setError(null);
          }}
        />
      ) : (
        <CodeStep
          code={code}
          error={error}
          busy={busy}
          disabled={off || rules.loading}
          blocked={blocked}
          downloadHref={downloadHref}
          downloadMacos={download && downloadMacos}
          intro={intro}
          outro={outro}
          codeFocus={codeFocus}
          onRetry={rules.refresh}
          onCode={setCode}
          onLookup={runLookup}
          onCancel={onClose}
        />
      )}
    </Modal>
  );
}
