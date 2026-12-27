"use client";

/**
 * Box tokens in Integrations, AI agents (WS-55 EA-19d, spec §10.9 questions
 * 3, 4 and 5). The pieces that `AgentsView.tsx` places:
 *
 * - `ConnectBoxDialog`: the form, then the token ONCE with the steps for the box.
 * - `BoxTokenModal`: the same one-time panel for a Rotate and a Rotate now.
 * - `BoxMarks`: the Box badge, the expiry chip and the new-address mark of a row.
 * - `RevokeAllBoxes`: the admin button, with its confirm dialog.
 *
 * ⚠️ The raw token lives in the state of one inner component, which unmounts
 * when the dialog closes. It is in no URL, no storage, no log and no cached
 * list. The decisions and the requests are in `../lib/box.ts`.
 *
 * The panel also shows "Waiting for the box..." and then "Connected, seen just
 * now" (BOX-ON-1). That poll is in `./BoxSeen.tsx` and `../lib/boxSeen.ts`. This
 * file holds no timer, and `BoxConnect.test.tsx` fences that.
 */

import { useEffect, useRef, useState, type MutableRefObject } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import Tabs from "@/components/Tabs";
import { Switch } from "@/components/ui/Switch";
import { useToast } from "@/components/ui/Toast";
import { statusAccent } from "@/lib/statusAccent";

import {
  BOX_DAYS_DEFAULT,
  BOX_DAYS_MAX,
  BOX_NAME_HINT,
  BOX_NAME_MAX,
  BOX_OFF_MESSAGE,
  BOX_TOKEN_CARE,
  BOX_TOKEN_WARNING,
  EMPTY_BOX_FORM,
  MACHINE_HISTORY_NOTE,
  MACHINE_OS_LABELS,
  MACHINE_OS_ORDER,
  RUNNER_ALONE_NOTE,
  RUNNER_DETAIL,
  RUNNER_LABEL,
  buildMachineCommands,
  probeMachineReporter,
  runnerAvailable,
  setRunner,
  type MachineOs,
  boxScopeRows,
  boxSteps,
  buildBoxCommand,
  daysProblem,
  expiryView,
  formProblem,
  isBox,
  mintBoxToken,
  nameProblem,
  newAddress,
  probeBoxTokens,
  revokeAllBoxTokens,
  revokeAllCopy,
  revokedText,
  toggleBoxScope,
  type BoxForm,
  type IssuedBoxToken,
} from "../lib/box";
import type { AgentConnection } from "../lib/agents";
import { BoxSeenStatus, useBoxSeen } from "./BoxSeen";

export function useCopy(): (text: string, what: string, onCopied?: () => void) => void {
  const toast = useToast();
  return (text, what, onCopied) => {
    void navigator.clipboard
      .writeText(text)
      .then(() => {
        onCopied?.();
        toast.show({ key: "agents:box-copy", variant: "success", title: `${what} copied` });
      })
      .catch(() => toast.show({ key: "agents:box-copy", variant: "error", title: "Could not copy" }));
  };
}

// ── The row marks ──────────────────────────────────────────────────────────

/** The Box badge, and the expiry chip, beside the host of a box row. */
export function BoxBadges({ row, now }: { row: AgentConnection; now?: number }) {
  if (!isBox(row)) return null;
  const expiry = expiryView(row.expires_at, now);
  const accent = expiry.color ? statusAccent({ color: expiry.color }) : null;
  return (
    <>
      <span data-testid="box-badge">
        <Badge tone="info" icon="Server">
          Box
        </Badge>
      </span>
      {accent ? (
        <span
          data-testid="box-expiry"
          data-expiry-color={expiry.color}
          className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${accent.chip}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${accent.dot}`} aria-hidden />
          {expiry.text}
        </span>
      ) : null}
    </>
  );
}

/** The new-address mark: a warning pill with the address, and what to do. */
export function NewAddressMark({ row, now, own = true }: { row: AgentConnection; now?: number; own?: boolean }) {
  const mark = newAddress(row, now, own);
  if (!mark) return null;
  const accent = statusAccent({ color: "amber" });
  return (
    <div data-testid="box-new-address" className="flex flex-col gap-1">
      <span
        className={`inline-flex w-fit max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${accent.chip}`}
      >
        <Icon name="TriangleAlert" size={12} className="shrink-0" />
        <span className="truncate">New address: {mark.addr}</span>
      </span>
      <p className="text-xs text-muted-foreground">{mark.hint}</p>
    </div>
  );
}

// ── The one-time panel ─────────────────────────────────────────────────────

/**
 * The five steps for a box, each command with its own copy button. A command
 * wraps, so the member reads all that they run.
 */
export function BoxSteps({ command, rotate = false }: { command: string | null; rotate?: boolean }) {
  const copy = useCopy();
  return (
    <div className="flex flex-col gap-2">
      <span className="text-xs font-medium text-muted-foreground">Connect the box</span>
      <ol data-testid="box-steps" className="flex list-decimal flex-col gap-3 pl-5 text-sm text-foreground">
        {boxSteps(command, rotate).map((step) => (
          <li key={step.id} data-testid={`box-step-${step.id}`} className="marker:text-muted-foreground">
            <div className="flex min-w-0 flex-col gap-1.5">
              <span>{step.title}</span>
              {step.commands.map((c) => (
                <div key={c.command} className="flex items-center gap-2">
                  <code
                    data-testid="box-step-command"
                    className="min-w-0 flex-1 whitespace-pre-wrap break-words rounded-md border border-border bg-muted px-2.5 py-1.5 font-mono text-xs"
                  >
                    {c.command}
                  </code>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    icon="Copy"
                    onClick={() => copy(c.command, "Command")}
                    aria-label={c.label}
                  />
                </div>
              ))}
              {step.note ? <span className="text-xs text-muted-foreground">{step.note}</span> : null}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** The token in a read-only field, with Copy and the two warnings. Used in each panel that shows a token. */
export function TokenField({
  issued,
  holdRef,
  label,
  onCopied,
}: {
  issued: IssuedBoxToken;
  holdRef?: MutableRefObject<boolean>;
  /** FORGE-8d-1: the name of this token, for a panel that shows two. */
  label?: string;
  onCopied?: () => void;
}) {
  const copy = useCopy();
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">{label ?? `Token for ${issued.name}`}</span>
      <div className="flex items-center gap-2">
        <Input
          readOnly
          value={issued.token}
          aria-label={label ?? "Box token"}
          data-testid="box-token-value"
          autoComplete="off"
          spellCheck={false}
          onFocus={(e) => e.currentTarget.select()}
          className="min-w-0 flex-1 font-mono"
        />
        <Button
          variant="secondary"
          size="sm"
          icon="Copy"
          onClick={() =>
            copy(issued.token, "Token", () => {
              if (holdRef) holdRef.current = false;
              onCopied?.();
            })
          }
          aria-label={label ? `Copy the ${label.toLowerCase()}` : "Copy the token"}
        >
          Copy
        </Button>
      </div>
      <p data-testid="box-token-warning" className="flex items-start gap-1.5 text-xs text-warning">
        <Icon name="TriangleAlert" size={14} className="mt-px shrink-0" />
        <span>{BOX_TOKEN_WARNING}</span>
      </p>
      <p data-testid="box-token-care" className="text-xs text-muted-foreground">
        {BOX_TOKEN_CARE}
      </p>
    </div>
  );
}

/** The token, once, with Copy, the warnings and the steps for the box. */
export function BoxTokenPanel({
  issued,
  onDone,
  holdRef,
  rotate = false,
  rotateNow = false,
}: {
  issued: IssuedBoxToken;
  onDone: () => void;
  /** Set true while the token is shown and not copied, so a close can ask first. */
  holdRef?: MutableRefObject<boolean>;
  /** A rotation: the connect command replaces the old entry. */
  rotate?: boolean;
  /** Rotate now: the old token is dead, so a call is a call with the new token. */
  rotateNow?: boolean;
}) {
  // BOX-ON-1: the poll gets the id of the connection and never the token.
  const seen = useBoxSeen(issued.connection_id, rotate);
  useEffect(() => {
    if (holdRef) holdRef.current = true;
    return () => {
      if (holdRef) holdRef.current = false;
    };
  }, [holdRef]);
  return (
    <div data-testid="box-token-panel" className="flex flex-col gap-4">
      <TokenField issued={issued} holdRef={holdRef} />
      <BoxSteps command={buildBoxCommand(rotate)} rotate={rotate} />
      <BoxSeenStatus state={seen} rotate={rotate} now={rotateNow} />
      <div className="flex justify-end">
        <Button variant="primary" size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

/**
 * MCAP-5a. The panel of a machine reporter token: ONE command per OS. The
 * command holds the token, so there is no second token field, and the token
 * shows in this one place until the dialog closes. It never reaches a URL, a
 * log or storage.
 */
export function MachineReporterPanel({
  issued,
  onDone,
  holdRef,
}: {
  issued: IssuedBoxToken;
  onDone: () => void;
  holdRef?: MutableRefObject<boolean>;
}) {
  const copy = useCopy();
  const [os, setOs] = useState<MachineOs>("linux");
  const commands = buildMachineCommands(issued.token, issued.name);
  const command = commands?.[os] ?? null;
  useEffect(() => {
    if (holdRef) holdRef.current = true;
    return () => {
      if (holdRef) holdRef.current = false;
    };
  }, [holdRef]);
  return (
    <div data-testid="machine-panel" className="flex flex-col gap-4">
      {command ? (
        <div className="flex flex-col gap-2">
          <span className="text-xs font-medium text-muted-foreground">Run this on {issued.name}</span>
          <Tabs
            variant="segmented"
            chrome="inline"
            tabs={MACHINE_OS_ORDER.map((o) => ({ id: o, label: MACHINE_OS_LABELS[o] }))}
            activeTab={os}
            onTabChange={(id) => setOs(id as MachineOs)}
          />
          <div className="flex items-start gap-2">
            <code
              data-testid="machine-command"
              tabIndex={0}
              className="max-h-[40vh] min-w-0 flex-1 overflow-y-auto whitespace-pre-wrap break-all rounded-md border border-border bg-muted px-2.5 py-1.5 font-mono text-xs"
            >
              {command}
            </code>
            <Button
              variant="secondary"
              size="sm"
              icon="Copy"
              aria-label="Copy the machine command"
              onClick={() =>
                copy(command, "Command", () => {
                  if (holdRef) holdRef.current = false;
                })
              }
            >
              Copy
            </Button>
          </div>
          <p data-testid="box-token-warning" className="flex items-start gap-1.5 text-xs text-warning">
            <Icon name="TriangleAlert" size={14} className="mt-px shrink-0" />
            <span>The command holds the token. {BOX_TOKEN_WARNING}</span>
          </p>
          <p data-testid="box-token-care" className="text-xs text-muted-foreground">
            {BOX_TOKEN_CARE} The machine shows on the Agents map within 2 minutes.
          </p>
          <p data-testid="machine-history-note" className="text-xs text-muted-foreground">
            {MACHINE_HISTORY_NOTE}
          </p>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          <p data-testid="machine-no-command" className="text-xs text-muted-foreground">
            This address has no machine command yet. Ask your administrator.
          </p>
          <TokenField issued={issued} holdRef={holdRef} />
        </div>
      )}
      <div className="flex justify-end">
        <Button variant="primary" size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

export const CLOSE_ASK_TITLE = "Close anyway?";
export const CLOSE_ASK_BODY = "You will not see this token again. Close anyway?";

/**
 * Escape, an outside press and Done all ask first while a token is shown and
 * not yet copied. `holdRef` is set by `BoxTokenPanel`. Render `dialog` once.
 * `body` is for a dialog that holds more than one token.
 */
export function useTokenCloseGuard(close: () => void, body: string = CLOSE_ASK_BODY) {
  const holdRef = useRef(false);
  const [asking, setAsking] = useState(false);
  const request = () => {
    if (holdRef.current) setAsking(true);
    else close();
  };
  const dialog = (
    <ConfirmDialog
      open={asking}
      title={CLOSE_ASK_TITLE}
      body={body}
      confirmLabel="Close anyway"
      confirmVariant="destructive"
      icon="TriangleAlert"
      onConfirm={() => {
        setAsking(false);
        holdRef.current = false;
        close();
      }}
      onCancel={() => setAsking(false)}
    />
  );
  return { holdRef, request, dialog };
}

/** The panel in a dialog, for a rotation. `issued` null means closed. */
export function BoxTokenModal({
  issued,
  onClose,
  now = false,
}: {
  issued: IssuedBoxToken | null;
  onClose: () => void;
  /** The rotation was Rotate now. */
  now?: boolean;
}) {
  const guard = useTokenCloseGuard(onClose);
  return (
    <>
      <Modal open={issued !== null} onClose={guard.request} title="New box token" icon="KeyRound" size="lg">
        <div className="p-4">
          {issued ? (
            <BoxTokenPanel issued={issued} onDone={guard.request} holdRef={guard.holdRef} rotate rotateNow={now} />
          ) : null}
        </div>
      </Modal>
      {guard.dialog}
    </>
  );
}

// ── The connect dialog ─────────────────────────────────────────────────────

export function ConnectForm({
  onClose,
  onMade,
  onDone,
  holdRef,
  reporter,
}: {
  onClose: () => void;
  onMade: () => void;
  /** Done on the token panel. Defaults to `onClose`. */
  onDone?: () => void;
  holdRef?: MutableRefObject<boolean>;
  /** Is the box-health flag on? Unset: the form reads it once. A render with no effects sets it. */
  reporter?: boolean;
}) {
  const [form, setForm] = useState<BoxForm>(EMPTY_BOX_FORM);
  const [flagOn, setFlagOn] = useState<boolean>(reporter ?? false);
  useEffect(() => {
    if (reporter !== undefined) return;
    let live = true;
    void probeMachineReporter().then((on) => {
      if (live) setFlagOn(on);
    });
    return () => {
      live = false;
    };
  }, [reporter]);
  const showRunner = runnerAvailable(flagOn);
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [off, setOff] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The raw token. It lives here only, and it goes when this component unmounts.
  const [issued, setIssued] = useState<IssuedBoxToken | null>(null);

  if (issued && form.runner) {
    return <MachineReporterPanel issued={issued} onDone={onDone ?? onClose} holdRef={holdRef} />;
  }
  if (issued) return <BoxTokenPanel issued={issued} onDone={onDone ?? onClose} holdRef={holdRef} />;

  const nameError = touched ? nameProblem(form.name) : null;
  const daysError = daysProblem(form.days);
  const scopeError = touched && !nameProblem(form.name) && !daysProblem(form.days) ? formProblem(form) : null;

  async function submit(): Promise<void> {
    setTouched(true);
    if (formProblem(form)) return;
    setBusy(true);
    setError(null);
    const result = await mintBoxToken(form);
    setBusy(false);
    if (result.ok) {
      setIssued(result.value);
      onMade();
    } else if (result.off) {
      setOff(true);
    } else {
      setError(result.message);
    }
  }

  if (off) {
    return (
      <div className="flex flex-col gap-4">
        <p data-testid="box-off" className="text-sm text-foreground">
          {BOX_OFF_MESSAGE}
        </p>
        <div className="flex justify-end">
          <Button variant="secondary" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    );
  }

  return (
    <form
      data-testid="box-form"
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <label className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-muted-foreground">Name of the box</span>
        <Input
          value={form.name}
          maxLength={BOX_NAME_MAX}
          placeholder="build-server"
          aria-invalid={nameError ? true : undefined}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          onBlur={() => setTouched(true)}
          autoFocus
        />
        {nameError ? (
          <span data-testid="box-name-error" className="text-xs text-destructive">
            {nameError}
          </span>
        ) : (
          <span data-testid="box-name-hint" className="text-xs text-muted-foreground">
            {BOX_NAME_HINT}
          </span>
        )}
      </label>

      {showRunner || form.runner ? (
        <label className="flex items-start gap-3">
          <Switch checked={form.runner} onChange={(next) => setForm(setRunner(form, next))} />
          <span className="min-w-0">
            <span className="block text-sm text-foreground">{RUNNER_LABEL}</span>
            <span className="block text-xs text-muted-foreground">
              {RUNNER_DETAIL} {form.runner ? RUNNER_ALONE_NOTE : "Off by default."}
            </span>
          </span>
        </label>
      ) : null}

      <fieldset
        disabled={form.runner}
        className="flex flex-col gap-2"
        aria-invalid={scopeError ? true : undefined}
        aria-describedby={scopeError ? "box-scope-error" : undefined}
      >
        <legend className="mb-1 text-xs font-medium text-muted-foreground">What the box may do</legend>
        {boxScopeRows().map((row) => (
          <label key={row.scope} className="flex items-start gap-3">
            <Switch
              checked={form.scopes.includes(row.scope)}
              disabled={form.runner}
              onChange={() => setForm({ ...form, scopes: toggleBoxScope(form.scopes, row.scope) })}
            />
            <span className="min-w-0">
              <span className="block text-sm text-foreground">{row.label}</span>
              <span className="block text-xs text-muted-foreground">{row.detail}</span>
            </span>
          </label>
        ))}
        {scopeError ? (
          <span id="box-scope-error" data-testid="box-scope-error" className="text-xs text-destructive">
            {scopeError}
          </span>
        ) : null}
      </fieldset>

      <label className="flex items-start gap-3">
        <Switch
          checked={form.includePersonal}
          disabled={form.runner}
          onChange={(next) => setForm({ ...form, includePersonal: next })}
        />
        <span className="min-w-0">
          <span className="block text-sm text-foreground">Personal projects</span>
          <span className="block text-xs text-muted-foreground">
            Let the box see your personal projects. Off by default.
          </span>
        </span>
      </label>

      <label className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-muted-foreground">Days until the token expires</span>
        <Input
          type="number"
          min={1}
          max={BOX_DAYS_MAX}
          value={Number.isFinite(form.days) ? form.days : ""}
          aria-invalid={daysError ? true : undefined}
          onChange={(e) => setForm({ ...form, days: e.target.value === "" ? NaN : Number(e.target.value) })}
          className="w-28"
        />
        <span className={`text-xs ${daysError ? "text-destructive" : "text-muted-foreground"}`}>
          {daysError ?? `${BOX_DAYS_DEFAULT} days is the usual choice. The most is ${BOX_DAYS_MAX}.`}
        </span>
      </label>

      {error ? (
        <p data-testid="box-error" role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}

      <div className="flex justify-end gap-2">
        <Button variant="secondary" size="sm" type="button" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button variant="primary" size="sm" type="submit" loading={busy}>
          Make token
        </Button>
      </div>
    </form>
  );
}

/**
 * The "Connect a box" button and its dialog. It probes once on mount. With the
 * flag off the gateway answers 404 and the button is not drawn. Until the probe
 * answers it draws nothing, so the button never flashes. Any other outcome
 * shows it. `initialEnabled` skips the probe, for a render without effects.
 */
export function ConnectBoxButton({ onMade, initialEnabled }: { onMade: () => void; initialEnabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [enabled, setEnabled] = useState<boolean | null>(initialEnabled ?? null);
  const guard = useTokenCloseGuard(() => setOpen(false));
  useEffect(() => {
    if (initialEnabled !== undefined) return;
    let live = true;
    void probeBoxTokens().then((on) => {
      if (live) setEnabled(on);
    });
    return () => {
      live = false;
    };
  }, [initialEnabled]);
  if (!enabled) return null;
  return (
    <>
      <Button variant="secondary" size="sm" icon="Server" onClick={() => setOpen(true)}>
        Connect a box
      </Button>
      <Modal open={open} onClose={guard.request} title="Connect a box" icon="Server" size="lg">
        {/* Mounted only while open, so the token leaves state on close. */}
        {open ? (
          <div className="p-4">
            <ConnectForm
              onClose={() => setOpen(false)}
              onDone={guard.request}
              onMade={onMade}
              holdRef={guard.holdRef}
            />
          </div>
        ) : null}
      </Modal>
      {guard.dialog}
    </>
  );
}

// ── Revoke all (admin) ─────────────────────────────────────────────────────

/** "Revoke all box tokens". The caller shows it to an admin only. */
export function RevokeAllBoxes({ onDone }: { onDone: () => void }) {
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const copy = revokeAllCopy();

  async function confirm(): Promise<void> {
    setBusy(true);
    const result = await revokeAllBoxTokens();
    setBusy(false);
    setAsking(false);
    if (result.ok) {
      toast.show({ key: "agents:box-revoke-all", variant: "success", title: revokedText(result.value) });
      onDone();
    } else {
      toast.show({
        key: "agents:box-revoke-all",
        variant: "error",
        title: "The box tokens were not revoked",
        description: result.message,
      });
    }
  }

  return (
    <>
      <Button variant="secondary" size="sm" icon="Unplug" onClick={() => setAsking(true)}>
        Revoke all box tokens
      </Button>
      <ConfirmDialog
        open={asking}
        title={copy.title}
        body={copy.body}
        confirmLabel="Revoke all"
        confirmVariant="destructive"
        icon="Unplug"
        busy={busy}
        onConfirm={() => void confirm()}
        onCancel={() => (busy ? undefined : setAsking(false))}
      />
    </>
  );
}
