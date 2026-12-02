"use client";

/**
 * "Pair a local connector" in the Add menu of Connections (LNK-4, spec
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
 */

import { useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { useCachedResource } from "@/lib/useCachedResource";
import { relativeTime } from "@/lib/taskCard";

import { ACCESS_KEY } from "../lib/accessSave";
import * as api from "../lib/api";
import { PairError, approvePairing, lookupPairing } from "../lib/connectorApi";
import {
  CONNECTOR_NOTICE_PARAGRAPHS,
  CONNECTOR_NOTICE_TICK,
  CONNECTOR_NOTICE_VERSION,
} from "../lib/connectorNotice";
import {
  accessChoices,
  approveBlock,
  approveBody,
  defaultForm,
  formatCode,
  nameProblem,
  normaliseCode,
  successLine,
  type ApproveBlock,
  type ApproveForm,
  type Lookup,
} from "../lib/connectorPairing";
import {
  filterChoices,
  groupChoices,
  personChoices,
  toggleValue,
} from "../lib/whoCanUse";
import { Field } from "./AddMcpModal";
import { Picker, type PickList } from "./WhoCanUse";

const GROUPS_KEY = "integrations:access-groups";
const PEOPLE_KEY = "integrations:access-people";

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
  onCode,
  onLookup,
  onCancel,
}: {
  code: string;
  error: string | null;
  busy: boolean;
  disabled?: boolean;
  onCode: (next: string) => void;
  onLookup: () => void;
  onCancel: () => void;
}) {
  return (
    <form
      className="flex flex-col gap-4 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!disabled && normaliseCode(code)) onLookup();
      }}
    >
      <Field label="Code from the program" hint="The program on the customer's machine shows it. Case and the dash do not matter.">
        <Input
          value={code}
          onChange={(e) => onCode(formatCode(e.target.value))}
          placeholder="XXXX-XXXX"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          disabled={disabled}
        />
      </Field>
      {error ? <ErrorLine text={error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          variant="primary"
          size="sm"
          type="submit"
          loading={busy}
          disabled={disabled || normaliseCode(code) === null}
        >
          Look up
        </Button>
      </div>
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
  name: "Give the connector a valid name.",
  nobody: "Pick one team or person, or choose another option.",
  other_domain: "Confirm that you know this company.",
  notice: "Accept the data notice to approve.",
};

export function ApproveStep({
  lookup,
  form,
  accessOn,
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
  accessOn: boolean;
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
  const set = (patch: Partial<ApproveForm>) => onForm({ ...form, ...patch });
  const block = approveBlock(form, lookup, accessOn);
  const nameError = form.name ? nameProblem(form.name) : null;
  return (
    <div className="flex flex-col gap-4 p-4">
      <dl className="flex flex-col gap-1 rounded-lg border border-border px-3 py-2">
        <Fact label="Machine" value={lookup.machine} />
        <Fact label="Kind" value={lookup.kind} />
        <Fact label="Version" value={lookup.version} />
        <Fact label="Tally release" value={lookup.tally_release} />
        <Fact label="Companies" value={lookup.companies?.join(", ")} />
        <Fact label="Company domain" value={lookup.domain} />
        <Fact label="Source address" value={lookup.source_addr} />
        <Fact label="Started" value={when(lookup.started_at)} />
        <Fact label="Code expires" value={when(lookup.expires_at)} />
      </dl>

      {!lookup.domain_matches ? (
        <div role="alert" className="flex flex-col gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-foreground">
          <p className="flex items-start gap-2">
            <Icon name="AlertTriangle" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
            <span>
              The program named the company domain {lookup.domain}. Your organization is{" "}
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
        <Field label="Name" hint={nameError ?? "The registry name. You cannot change it later."}>
          <Input value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder="tally-office" />
        </Field>
        <Field label="Label (optional)">
          <Input value={form.label} onChange={(e) => set({ label: e.target.value })} placeholder="Office Tally" />
        </Field>
      </div>

      <div role="radiogroup" aria-label="Who can use it" className="flex flex-col gap-1.5">
        <span className="text-xs font-semibold text-foreground">Who can use it</span>
        {accessChoices(accessOn).map((c) => (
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
        {!accessOn ? (
          <p className="text-[11px] text-muted-foreground">
            Your organization has no per-person access yet, or you lack the permission admin:access:manage. An admin who holds it can limit this connector after you approve.
          </p>
        ) : null}
      </div>

      {accessOn && form.mode === "chosen" ? (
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
        <h3 className="text-xs font-semibold text-foreground">Data notice</h3>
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

      {error ? <ErrorLine text={error} /> : null}
      {block && !busy ? <p className="text-[11px] text-muted-foreground">{BLOCK_NOTE[block]}</p> : null}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" disabled={busy} onClick={onBack}>
          Back
        </Button>
        <Button variant="primary" size="sm" loading={busy} disabled={block !== null} onClick={onApprove}>
          Approve
        </Button>
      </div>
    </div>
  );
}

// ── Step 3: done ──────────────────────────────────────────────────────────

export function DoneStep({ machine, onClose }: { machine: string; onClose: () => void }) {
  return (
    <div className="flex flex-col gap-4 p-4">
      <p role="status" className="text-sm text-foreground">
        {successLine(machine)}
      </p>
      <div className="flex justify-end">
        <Button variant="primary" size="sm" onClick={onClose}>
          Done
        </Button>
      </div>
    </div>
  );
}

// ── The dialog ────────────────────────────────────────────────────────────

export default function ConnectorPairModal({
  onClose,
  onPaired,
}: {
  onClose: () => void;
  /** The connection list reads again after an approval. */
  onPaired: () => void;
}) {
  const { access } = useAccess();
  // §3.9 (d): the access read answers null for an org off the flag, and for
  // an admin without `admin:access:manage`. Only Everyone is offered then.
  const rules = useCachedResource(ACCESS_KEY, api.getIntegrationAccess);
  const accessOn = rules.data !== undefined && rules.data !== null;
  const teamsRead = useCachedResource(GROUPS_KEY, api.getAccessGroups);
  const peopleRead = useCachedResource(PEOPLE_KEY, api.getAccessPeople);

  const [code, setCode] = useState("");
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const [form, setForm] = useState<ApproveForm | null>(null);
  const [noticeVersion, setNoticeVersion] = useState(CONNECTOR_NOTICE_VERSION);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [off, setOff] = useState(false);
  const [doneMachine, setDoneMachine] = useState<string | null>(null);

  async function runLookup() {
    const typed = normaliseCode(code);
    if (!typed) return;
    setBusy(true);
    setError(null);
    try {
      const found = await lookupPairing(typed);
      setLookup(found);
      setForm(defaultForm(access.email ?? "", found.machine, accessOn));
    } catch (err) {
      if (err instanceof PairError && err.failure.kind === "off") setOff(true);
      setError(err instanceof Error ? err.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runApprove() {
    if (!lookup || !form || approveBlock(form, lookup, accessOn)) return;
    setBusy(true);
    setError(null);
    try {
      await approvePairing(approveBody(code, form, noticeVersion));
      setDoneMachine(lookup.machine);
      onPaired();
    } catch (err) {
      if (err instanceof PairError) {
        const f = err.failure;
        // 409 notice_changed: the server holds a newer version. The admin
        // reads the notice again and approves once more with that version.
        if (f.kind === "notice_changed" && f.noticeVersion) {
          setNoticeVersion(f.noticeVersion);
          setForm({ ...form, accepted: false });
        }
        if (f.kind === "wrong" || f.kind === "paused") {
          setLookup(null);
          setForm(null);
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
      title="Pair a local connector"
      description="Approve a program that runs on the customer's machine."
      size="md"
      closeLabel="Close"
    >
      {doneMachine ? (
        <DoneStep machine={doneMachine} onClose={onClose} />
      ) : lookup && form ? (
        <ApproveStep
          lookup={lookup}
          form={form}
          accessOn={accessOn}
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
          onCode={setCode}
          onLookup={runLookup}
          onCancel={onClose}
        />
      )}
    </Modal>
  );
}
