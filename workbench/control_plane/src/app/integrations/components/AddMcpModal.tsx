"use client";

/**
 * The "MCP server" form of the Add menu (spec §3.4).
 *
 * It posts to the existing `POST /api/integrations/mcp`. The auth header value
 * is write-only: the field is a password field, the state is dropped when the
 * form closes, and nothing in the console draws it again. A refusal from the
 * server's URL guard (a private address, a non-https URL) shows as the server
 * wrote it.
 *
 * WS-STU I8a: Studio's Connect in place opens the form with the server name
 * of the draft filled in (`initialName`). The member types the address and
 * any key here, in this form only. The page then sends the browser back to
 * Studio (`backToStudio` says so in the form).
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";

import * as api from "../lib/api";
import { useGrantRefusal } from "../lib/grantRefusal";
import {
  ALWAYS_CONFIRM_HELP,
  ALWAYS_CONFIRM_LABEL,
  DESCRIPTION_HINT,
  EMPTY_MCP_FORM,
  mcpBody,
  mcpFormReady,
  prefilledMcpForm,
  READ_ONLY_KEY_HELP,
  READ_ONLY_KEY_LABEL,
  tickFormSwitch,
  type McpForm,
} from "../lib/connections";
import {
  NAMES_UNKNOWN,
  addServerBlocked,
  headerPairError,
  replacedServer,
  replaceWarning,
  withTakenName,
} from "../lib/honest";
import { productName } from "@/lib/brand";

interface SwitchFieldProps {
  checked: boolean;
  disabled?: boolean;
  onChange: (next: boolean) => void;
  /** One more line under the help line, such as why the tick is disabled. */
  note?: string | null;
}

/**
 * One labelled tick on the shared Checkbox, with the help line under it.
 * The two switches of an MCP server draw this one control.
 */
function SwitchField({
  label,
  help,
  checked,
  disabled,
  onChange,
  note,
}: SwitchFieldProps & { label: string; help: string }) {
  const id = useId();
  const helpId = `${id}-help`;
  return (
    <div className="flex items-start gap-2">
      <Checkbox
        id={id}
        className="mt-0.5"
        checked={checked}
        disabled={disabled}
        aria-describedby={helpId}
        onChange={(e) => onChange(e.target.checked)}
      />
      <div className="flex min-w-0 flex-col gap-0.5">
        <label htmlFor={id} className="text-sm text-foreground">
          {label}
        </label>
        <span id={helpId} className="text-[11px] text-muted-foreground">
          {help}
          {/* Inside the described span, so a screen reader reads it with the help. */}
          {note ? (
            <span className="block" data-switch-note="">
              {note}
            </span>
          ) : null}
        </span>
      </div>
    </div>
  );
}

/**
 * The H-300 switch: "Always ask before any tool runs". The Add form and the
 * side panel both draw this one control.
 */
export function AlwaysConfirmField(props: SwitchFieldProps) {
  return <SwitchField label={ALWAYS_CONFIRM_LABEL} help={ALWAYS_CONFIRM_HELP} {...props} />;
}

/**
 * The MCP-C2 switch: "This key can only read". The Add form and the side
 * panel both draw this one control, under the H-300 switch.
 */
export function ReadOnlyKeyField(props: SwitchFieldProps) {
  return <SwitchField label={READ_ONLY_KEY_LABEL} help={READ_ONLY_KEY_HELP} {...props} />;
}

/** The warning and the tick before an add replaces a server of the same name. */
export function ReplaceServerNotice({
  name,
  agreed,
  onAgree,
}: {
  name: string;
  agreed: boolean;
  onAgree: (next: boolean) => void;
}) {
  return (
    <div role="alert" className="flex flex-col gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-foreground">
      <p>{replaceWarning(name)}</p>
      <label className="flex items-center gap-2">
        <Checkbox checked={agreed} onChange={(e) => onAgree(e.target.checked)} />
        <span>Replace the server {name}</span>
      </label>
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs text-muted-foreground">{label}</span>
      {children}
      {hint ? <span className="text-[11px] text-muted-foreground">{hint}</span> : null}
    </label>
  );
}

export function McpFormFields({
  form,
  onChange,
}: {
  form: McpForm;
  onChange: (next: McpForm) => void;
}) {
  const set = (key: keyof McpForm) => (e: React.ChangeEvent<HTMLInputElement>) =>
    onChange({ ...form, [key]: e.target.value });
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-2 gap-3">
        <Field label="Name">
          <Input value={form.name} onChange={set("name")} placeholder="brave-search" />
        </Field>
        <Field label="Label">
          <Input value={form.label} onChange={set("label")} placeholder="Brave Search" />
        </Field>
      </div>
      <Field label="Description (optional)" hint={DESCRIPTION_HINT}>
        <Input value={form.description} onChange={set("description")} placeholder="What the server offers" />
      </Field>
      <Field label="URL" hint="Use an https address. Private and local addresses are refused.">
        <Input
          value={form.url}
          onChange={set("url")}
          placeholder="https://mcp.example.com/sse"
          inputMode="url"
        />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Auth header name (optional)">
          <Input value={form.headerName} onChange={set("headerName")} placeholder="Authorization" />
        </Field>
        <Field label="Auth header value" hint="Write-only. It is never shown again.">
          <Input
            type="password"
            autoComplete="off"
            value={form.headerValue}
            onChange={set("headerValue")}
            placeholder="Bearer …"
          />
        </Field>
      </div>
      <Field label="Agent scope" hint="Agent names, separated by commas. Use * for all agents.">
        <Input value={form.agentScope} onChange={set("agentScope")} />
      </Field>
      {/* A tick of one switch clears the other (MCP-C2). */}
      <AlwaysConfirmField
        checked={form.alwaysConfirm}
        onChange={(next) => onChange(tickFormSwitch(form, "always_confirm", next))}
      />
      <ReadOnlyKeyField
        checked={form.readOnlyKey}
        onChange={(next) => onChange(tickFormSwitch(form, "read_only_key", next))}
      />
    </div>
  );
}

export default function AddMcpModal({
  onClose,
  onAdded,
  initialName,
  backToStudio = false,
  existingNames = [],
}: {
  onClose: () => void;
  onAdded: () => void;
  /** I8a: the server name that Studio's draft names. A name off the gateway's rule is dropped. */
  initialName?: string;
  /** I8a: the add returns the browser to Studio, so the form says so. */
  backToStudio?: boolean;
  /**
   * The MCP server names the org has. A name from this list replaces that
   * server. Null while the list is not read, and then no add goes out.
   */
  existingNames?: readonly string[] | null;
}) {
  const [form, setForm] = useState<McpForm>(() => prefilledMcpForm(initialName ?? ""));
  const grantRefusal = useGrantRefusal();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Task 4624: the member ticks this before an add may replace a server.
  const [replaceAgreed, setReplaceAgreed] = useState<string | null>(null);
  // Task 5186: a name that the gateway said is taken, though the list did not hold it.
  const [taken, setTaken] = useState<string | null>(null);
  const names = withTakenName(existingNames, taken);
  const replaces = replacedServer(form.name, names ?? []);
  const headerError = headerPairError(form.headerName, form.headerValue);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      // Only a replace that the member confirmed may replace. Every other add is create-only.
      const replacing = replaces !== null && replaceAgreed === replaces;
      if ((await api.addMcpServer(mcpBody(form), { replacing })) === "taken") {
        // The list was stale. The form now shows the replace ask, and nothing was written.
        setTaken(form.name.trim());
        return;
      }
      // The header value leaves memory with the form.
      setForm(EMPTY_MCP_FORM);
      onAdded();
    } catch (err) {
      // Task 5189: a grant that changed reads the access again, and says so.
      setError(grantRefusal(err) ?? (err instanceof Error ? err.message : "The request failed."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Add an MCP server"
      description="Agents can use its tools after you add it."
      size="md"
      closeLabel="Close"
    >
      <div className="flex flex-col gap-4 p-4">
        <McpFormFields form={form} onChange={setForm} />
        {headerError ? (
          <p role="alert" className="rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {headerError}
          </p>
        ) : null}
        {existingNames === null ? (
          <p role="status" className="text-xs text-muted-foreground">
            {NAMES_UNKNOWN}
          </p>
        ) : null}
        {replaces ? (
          <ReplaceServerNotice
            name={replaces}
            agreed={replaceAgreed === replaces}
            onAgree={(next) => setReplaceAgreed(next ? replaces : null)}
          />
        ) : null}
        {backToStudio ? (
          <p role="note" className="text-xs text-muted-foreground">
            After you add the server, {productName()} takes you back to your app in Studio.
          </p>
        ) : null}
        {error ? (
          <p role="alert" className="rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="sm"
            loading={saving}
            disabled={
              !mcpFormReady(form) ||
              addServerBlocked({
                headerName: form.headerName,
                headerValue: form.headerValue,
                name: form.name,
                existing: names,
                agreed: replaceAgreed,
              })
            }
            onClick={save}
          >
            {replaces ? "Replace server" : "Add server"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
