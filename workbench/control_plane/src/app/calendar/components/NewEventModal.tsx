"use client";

/**
 * The New event window (MEET-2, `calendar_events_reminders.md` §6.1 and §8.5).
 *
 * One `Modal`. From the top: Title, When, Guests, Call, Send from, and Notes and Place under
 * "More". The button says what happens: "Send invite to 3 people", or "Save" with no guest.
 *
 * The guest part, the call and the account show only when the gateway says the send is on
 * (`send-options` answers 200). With the flag off the window is a plain event: Title, When and
 * More. With no account it says how to connect, and Save still works. The window closes at
 * once on Save: the parent draws the event and sends the request (`useCreatedEvents`).
 *
 * Keyboard: the form is one `<form>` of native fields. Tab walks it in the order above, and
 * Enter in a field presses the button. The cursor starts in Title.
 *
 * **Change (MEET-3, §8.5 rule 21).** With `edit`, the window opens with the values of a sent
 * meeting. The account and the call show as plain text, because a change cannot move them. The
 * button says "Send update to 3 people", and a confirm asks "Tell 3 people about the change?"
 * with "Send update" and "Keep as it was" before anything goes.
 */
import { useCallback, useId, useMemo, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import Input, { Textarea } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import Modal from "@/components/ui/Modal";
import Switch from "@/components/ui/Switch";
import { useCachedResource } from "@/lib/useCachedResource";
import { RecipientInput } from "@/app/email/components/RecipientInput";

import { useCalendarConnections, useConnect } from "../lib/useCalendarConnect";
import { PROVIDER_NAME, type ConnectionsList } from "../lib/calendarConnections";
import type { ExternalView } from "../lib/externalEntries";
import { getSendOptions, type CallChoice, type MeetingBody, type SendOptions } from "../lib/meetingSend";
import {
  TITLE_MAX,
  callOptions,
  checkEvent,
  chooseAccount,
  clashLine,
  effectiveCall,
  initialForm,
  newAddressMark,
  parseGuests,
  pickAccount,
  recallSendFrom,
  rememberSendFrom,
  submitLabel,
  whenOf,
  type EventErrors,
  type EventForm,
  type SendAccount,
} from "../lib/newEvent";
import type { Provider } from "../lib/calendarIds";
import {
  callLine,
  changeConfirm,
  formFromView,
  patchOf,
  peopleToTell,
  sendFromLine,
  updateLabel,
  type MeetingPatch,
} from "../lib/meetingChange";
import { productName } from "@/lib/brand";

/** What the window shows for the guest part. */
export type MeetingMode = "off" | "loading" | "unknown" | "no_account" | "permission" | "reconnect" | "ready";

export const NO_ACCOUNT_LINE = "Connect Google or Outlook to send invites.";
export const PERMISSION_BUTTON = `Let ${productName()} send invites`;
export const OPTIONS_LOADING_LINE = "Checking what this account can send…";
export const OPTIONS_FAILED_LINE = "We could not check what this account can send. The event can still be saved with no guest.";

export function permissionLine(provider: Provider): string {
  return `${productName()} may not send invites from this ${PROVIDER_NAME[provider]} account yet.`;
}

export function reconnectLine(provider: Provider): string {
  return `Connect ${PROVIDER_NAME[provider]} again to send invites.`;
}

/** The accounts that can send: connected, and a Google or Outlook one. */
export function sendAccounts(list: ConnectionsList | null | undefined): SendAccount[] {
  if (!list || !list.enabled) return [];
  return list.connections
    .filter((c) => c.status === "connected")
    .map((c) => ({ id: c.id, provider: c.provider, email: c.account_email }));
}

/** The mode of the guest part, from the account list and the answer of `send-options`. */
export function meetingMode(
  list: ConnectionsList | null | undefined,
  accounts: readonly SendAccount[],
  options: SendOptions | null | undefined,
  failed = false,
): MeetingMode {
  if (!list || !list.enabled) return "off";
  if (accounts.length === 0) return list.connections.length === 0 ? "no_account" : "reconnect";
  // `null` is a 404: the send flag is off. `undefined` is a read in flight,
  // or a read that failed (review P2: never hide the guests with no reason).
  if (options === null) return "off";
  if (options === undefined) return failed ? "unknown" : "loading";
  if (options.status !== "connected") return "reconnect";
  if (options.needsPermission) return "permission";
  return "ready";
}

export interface NewEventViewProps {
  form: EventForm;
  zone: string;
  errors: EventErrors;
  mode: MeetingMode;
  accounts: readonly SendAccount[];
  provider: Provider | null;
  options: SendOptions | null;
  /** The provider of the account that needs a new sign-in, when no account can send. */
  reconnect?: Provider | null;
  /** Providers that the Connect press offers. */
  connectable: readonly Provider[];
  known: ReadonlySet<string>;
  clash: string | null;
  connectError: string | null;
  connecting: Provider | null;
  onChange: (patch: Partial<EventForm>) => void;
  onKnown: (emails: string[]) => void;
  onAccount: (id: string) => void;
  /** `again` marks a Reconnect: it skips the consent panel (OB-16c). */
  onConnect: (p: Provider, again?: boolean) => void;
  onSubmit: () => void;
  onClose: () => void;
  /** Read `send-options` again, after a failed read. */
  onRetryOptions?: () => void;
  titleRef?: React.Ref<HTMLInputElement>;
  /** MEET-3: a change of a sent meeting. The account and the call show as plain text. */
  edit?: { sendFrom: string; call: string; label: string } | null;
}

const LABEL = "text-xs font-medium text-foreground";

/** The form, with no hook of its own, so a test can draw each state. */
export function NewEventView(p: NewEventViewProps) {
  const ids = useId();
  const { form, errors, mode } = p;
  const guests = useMemo(() => parseGuests(form.guestsText), [form.guestsText]);
  const call = effectiveCall(form, p.provider, p.options);
  const callList = callOptions(p.provider, p.options);
  const label = p.edit ? p.edit.label : submitLabel(mode === "ready" ? guests.guests.length : 0);
  // "Connect again" names the account that needs it, never a provider that the member never connected.
  const connectTarget = p.provider ?? p.reconnect ?? p.connectable[0] ?? null;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        p.onSubmit();
      }}
      noValidate
      className="flex min-h-0 flex-col gap-3 overflow-y-auto p-3"
    >
      <div className="flex flex-col gap-1">
        <label htmlFor={`${ids}-title`} className={LABEL}>
          Title
        </label>
        <Input
          ref={p.titleRef}
          id={`${ids}-title`}
          inputSize="sm"
          value={form.title}
          maxLength={TITLE_MAX}
          placeholder="What is it?"
          onChange={(e) => p.onChange({ title: e.target.value })}
          aria-invalid={errors.title ? true : undefined}
          aria-describedby={errors.title ? `${ids}-title-err` : undefined}
        />
        {errors.title && (
          <p id={`${ids}-title-err`} className="text-xs text-destructive">
            {errors.title}
          </p>
        )}
      </div>

      <div className="flex flex-col gap-1">
        <span id={`${ids}-when`} className={LABEL}>
          When
        </span>
        <div role="group" aria-labelledby={`${ids}-when`} className="flex flex-wrap items-center gap-2">
          <Input
            inputSize="sm"
            type="date"
            value={form.date}
            onChange={(e) => p.onChange({ date: e.target.value })}
            aria-label="Date"
            aria-invalid={errors.when ? true : undefined}
            aria-describedby={errors.when ? `${ids}-when-err` : undefined}
            className="w-36 shrink-0"
          />
          {!form.allDay && (
            <div className="flex shrink-0 gap-2">
              <Input
                inputSize="sm"
                type="time"
                value={form.start}
                onChange={(e) => p.onChange({ start: e.target.value })}
                aria-label="Start"
                aria-invalid={errors.when ? true : undefined}
                aria-describedby={errors.when ? `${ids}-when-err` : undefined}
                className="w-32 shrink-0"
              />
              <Input
                inputSize="sm"
                type="time"
                value={form.end}
                onChange={(e) => p.onChange({ end: e.target.value })}
                aria-label="End"
                aria-invalid={errors.when ? true : undefined}
                aria-describedby={errors.when ? `${ids}-when-err` : undefined}
                className="w-32 shrink-0"
              />
            </div>
          )}
          <span className="flex items-center gap-1.5 text-xs text-foreground">
            <Switch checked={form.allDay} onChange={(v) => p.onChange({ allDay: v })} label="All day" />
            All day
          </span>
        </div>
        {errors.when ? (
          <p id={`${ids}-when-err`} className="text-xs text-destructive">
            {errors.when}
          </p>
        ) : (
          <p className="text-[11px] text-muted-foreground">Time zone: {p.zone.replace(/_/g, " ")}</p>
        )}
        {p.clash && (
          <p role="status" className="text-xs text-warning">
            {p.clash}
          </p>
        )}
      </div>

      {mode === "ready" && (
        <>
          <div className="flex flex-col gap-1">
            <span id={`${ids}-guests`} className={LABEL}>
              Guests
            </span>
            {/* The field of the email composer, in the frame of an `Input`. */}
            <div className="cc-control rounded-lg border border-border bg-background px-2 py-1 focus-within:border-primary/50 glass:rounded-full glass:border-input glass:bg-field glass:px-3">
              <RecipientInput
                ariaLabel="Guests"
                value={form.guestsText}
                onChange={(v) => p.onChange({ guestsText: v })}
                onKnown={p.onKnown}
                placeholder="Type a name or an address"
                wrapperClassName="relative min-w-0"
                className="w-full rounded bg-transparent text-[11px] text-foreground outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            {errors.guests && (
              <p role="alert" className="text-xs text-destructive">
                {errors.guests}
              </p>
            )}
            {guests.guests.length > 0 && (
              <ul aria-label="People you invite" className="flex flex-col gap-1">
                {guests.guests.map((g) => {
                  const mark = newAddressMark(g.email, p.known);
                  return (
                    <li key={g.email} className="flex flex-wrap items-center gap-1.5 text-xs text-foreground">
                      <span className="break-all">{g.name ? `${g.name} ` : ""}{g.name ? `<${g.email}>` : g.email}</span>
                      {mark && (
                        <span data-send-row-mark="new">
                          <Badge tone="warning" size="xs">
                            {mark}
                          </Badge>
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {p.edit ? (
            <div className="flex flex-col gap-0.5 text-xs text-muted-foreground">
              <p>{p.edit.sendFrom}</p>
              <p>{p.edit.call}</p>
            </div>
          ) : (
          <div className="flex flex-col gap-1">
            <span id={`${ids}-call`} className={LABEL}>
              Call
            </span>
            <div role="radiogroup" aria-labelledby={`${ids}-call`} className="flex flex-wrap gap-2">
              {callList.map((c) => (
                <Button
                  key={c.value}
                  type="button"
                  role="radio"
                  aria-checked={call === c.value}
                  variant="secondary"
                  size="sm"
                  selected={call === c.value}
                  disabled={c.disabled}
                  aria-describedby={c.reason ? `${ids}-call-${c.value}-why` : undefined}
                  onClick={() => p.onChange({ callPick: c.value as CallChoice, callNote: null })}
                >
                  {c.label}
                </Button>
              ))}
            </div>
            {callList
              .filter((c) => c.reason)
              .map((c) => (
                <p key={c.value} id={`${ids}-call-${c.value}-why`} className="text-[11px] text-muted-foreground">
                  {c.label} is off. {c.reason}
                </p>
              ))}
            {call === "link" && (
              <>
                <Input
                  inputSize="sm"
                  type="url"
                  value={form.link}
                  onChange={(e) => p.onChange({ link: e.target.value })}
                  aria-label="Link of your call"
                  placeholder="https://"
                  aria-invalid={errors.link ? true : undefined}
                  aria-describedby={errors.link ? `${ids}-link-err` : undefined}
                />
                {errors.link && (
                  <p id={`${ids}-link-err`} className="text-xs text-destructive">
                    {errors.link}
                  </p>
                )}
              </>
            )}
            {/* The note says the call changed to the call of the new account. It holds only while that call is the one in use. */}
            {form.callNote && (call === "meet" || call === "teams") && (
              <p role="status" className="text-[11px] text-muted-foreground">
                {form.callNote}
              </p>
            )}
          </div>
          )}

          {p.edit && call === "link" && (
            <Input
              inputSize="sm"
              type="url"
              value={form.link}
              onChange={(e) => p.onChange({ link: e.target.value })}
              aria-label="Link of your call"
              placeholder="https://"
              aria-invalid={errors.link ? true : undefined}
            />
          )}

          {!p.edit && p.accounts.length >= 2 && (
            <div className="flex flex-col gap-1">
              <span id={`${ids}-from`} className={LABEL}>
                Send from
              </span>
              <SelectButton
                label="Send from"
                value={form.accountId ?? ""}
                options={p.accounts.map((a) => ({ value: a.id, label: a.email, hint: PROVIDER_NAME[a.provider] }))}
                onChange={p.onAccount}
                widthClass="max-w-full"
              />
            </div>
          )}
        </>
      )}

      {mode === "loading" && <p className="text-xs text-muted-foreground">{OPTIONS_LOADING_LINE}</p>}

      {mode === "unknown" && (
        <div className="flex flex-col gap-1.5">
          <p role="alert" className="text-xs text-muted-foreground">{OPTIONS_FAILED_LINE}</p>
          {p.onRetryOptions && (
            <div>
              <Button type="button" variant="secondary" size="sm" onClick={p.onRetryOptions}>
                Try again
              </Button>
            </div>
          )}
        </div>
      )}

      {mode === "no_account" && (
        <div className="flex flex-col gap-1.5">
          <p className="text-xs text-muted-foreground">{NO_ACCOUNT_LINE}</p>
          <div className="flex flex-wrap gap-2">
            {p.connectable.map((c) => (
              <Button key={c} type="button" variant="secondary" size="sm" loading={p.connecting === c} onClick={() => p.onConnect(c)}>
                Connect {PROVIDER_NAME[c]}
              </Button>
            ))}
          </div>
          {p.connectError && (
            <p role="alert" className="text-xs text-destructive">
              {p.connectError}
            </p>
          )}
        </div>
      )}

      {(mode === "permission" || mode === "reconnect") && connectTarget && (
        <div className="flex flex-col gap-1.5">
          <p className="text-xs text-muted-foreground">
            {mode === "permission" ? permissionLine(connectTarget) : reconnectLine(connectTarget)}
          </p>
          <div>
            <Button type="button" variant="secondary" size="sm" loading={p.connecting === connectTarget} onClick={() => p.onConnect(connectTarget, mode === "reconnect")}>
              {mode === "permission" ? PERMISSION_BUTTON : `Connect ${PROVIDER_NAME[connectTarget]} again`}
            </Button>
          </div>
          {p.connectError && (
            <p role="alert" className="text-xs text-destructive">
              {p.connectError}
            </p>
          )}
        </div>
      )}

      <CollapsibleSection label="More" defaultOpen={!!(form.notes || form.place)}>
        <div className="flex flex-col gap-2 pt-1">
          <div className="flex flex-col gap-1">
            <label htmlFor={`${ids}-notes`} className={LABEL}>
              Notes
            </label>
            <Textarea
              id={`${ids}-notes`}
              inputSize="sm"
              rows={3}
              value={form.notes}
              onChange={(e) => p.onChange({ notes: e.target.value })}
            />
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={`${ids}-place`} className={LABEL}>
              Place
            </label>
            <Input
              id={`${ids}-place`}
              inputSize="sm"
              value={form.place}
              onChange={(e) => p.onChange({ place: e.target.value })}
            />
          </div>
        </div>
      </CollapsibleSection>

      <div className="flex justify-end gap-2 pt-1">
        <Button type="button" variant="secondary" size="sm" onClick={p.onClose}>
          {p.edit ? "Close" : "Cancel"}
        </Button>
        <Button type="submit" variant="primary" size="sm" disabled={mode === "loading"}>
          {label}
        </Button>
      </div>
    </form>
  );
}

export interface NewEventModalProps {
  /** The grid's wall clock. */
  zone: string;
  /** The date and the time of the pressed slot, or the next half hour. */
  at: { date: string; time: string };
  /** My events on the grid, for the clash line. */
  busy: readonly ExternalView[];
  /** The window closed with a save. The parent draws the event and sends it. */
  onSave: (body: MeetingBody) => void;
  onClose: () => void;
  /** MEET-3: change this sent meeting. `at` is then ignored. */
  edit?: ExternalView | null;
  /** MEET-3: the member pressed "Send update" in the confirm. */
  onUpdate?: (view: ExternalView, patch: MeetingPatch) => void;
}

export function NewEventModal({ zone, at, busy, onSave, onClose, edit = null, onUpdate }: NewEventModalProps) {
  const connections = useCalendarConnections();
  const list = connections.data;
  const allAccounts = useMemo(() => sendAccounts(list), [list]);
  // A change keeps its account: the window reads no account and no send options.
  const accounts = edit ? [] : allAccounts;
  const [before] = useState<EventForm | null>(() => (edit ? formFromView(edit, zone) : null));
  const [form, setForm] = useState<EventForm>(() => before ?? initialForm(at, zone, null));
  const [confirm, setConfirm] = useState<MeetingPatch | null>(null);
  // The account: the member's pick, else the last one used, else the first.
  const accountId = form.accountId && accounts.some((a) => a.id === form.accountId)
    ? form.accountId
    : pickAccount(accounts, recallSendFrom());
  const account = accounts.find((a) => a.id === accountId) ?? null;
  const sendOptions = useCachedResource<SendOptions | null>(
    account ? `calendar:send-options:${account.id}` : null,
    () => getSendOptions(account?.id ?? ""),
  );
  const mode = edit ? "ready" : meetingMode(list, accounts, account ? sendOptions.data : null, !!sendOptions.error);
  const options = sendOptions.data ?? null;
  const provider = account?.provider ?? null;
  const live: EventForm = { ...form, accountId };
  const [errors, setErrors] = useState<EventErrors>({});
  const [known, setKnown] = useState<ReadonlySet<string>>(
    // A guest of a sent meeting already has the invite, so the window never marks one as new.
    () => new Set((edit?.meeting?.guests ?? []).map((g) => g.toLowerCase())),
  );
  const titleRef = useRef<HTMLInputElement>(null);
  const { connecting, error: connectError, connect } = useConnect();
  const rememberKnown = useCallback((emails: string[]) => {
    setKnown((prev) => {
      const next = new Set(prev);
      for (const e of emails) next.add(e.toLowerCase());
      return next;
    });
  }, []);
  const times = whenOf(live, zone);
  const clash = times ? clashLine(edit ? busy.filter((v) => v.id !== edit.id) : busy, times.startMs, times.endMs, zone) : null;
  const dead = account ? null : (list?.connections.find((c) => c.status === "needs_reconnect") ?? list?.connections[0] ?? null);
  const connectable = (["google", "outlook"] as const).filter((p) => list?.providers[p]?.available);

  const submit = () => {
    const check = checkEvent(live, zone, { available: mode === "ready", provider, options });
    setErrors(check.errors);
    if (!check.body) {
      if (check.errors.title) titleRef.current?.focus();
      return;
    }
    if (edit && before) {
      // Rule 21: nothing goes before the confirm. No change closes the window.
      const patch = patchOf(before, live, zone);
      if (!patch) onClose();
      else setConfirm(patch);
      return;
    }
    if (check.body.connection_id) rememberSendFrom(check.body.connection_id);
    onSave(check.body);
  };

  if (edit && confirm) {
    const words = changeConfirm(edit, confirm);
    return (
      <ConfirmDialog
        open
        title={words.title}
        subject={words.subject}
        body={words.body}
        confirmLabel={words.confirmLabel}
        cancelLabel={words.cancelLabel}
        icon="Send"
        confirmVariant="primary"
        onConfirm={() => onUpdate?.(edit, confirm)}
        onCancel={onClose}
      />
    );
  }

  const editFacts = edit
    ? {
        sendFrom: sendFromLine(edit),
        call: callLine(edit),
        label: updateLabel(peopleToTell(edit.meeting?.guests ?? [], parseGuests(live.guestsText).guests.map((g) => g.email))),
      }
    : null;

  return (
    <Modal open onClose={onClose} size="md" icon={edit ? "CalendarClock" : "CalendarPlus"} title={edit ? "Change meeting" : "New event"} initialFocus={titleRef}>
      <NewEventView
        form={live}
        zone={zone}
        errors={errors}
        mode={mode}
        accounts={accounts}
        provider={provider}
        options={options}
        reconnect={dead?.provider ?? null}
        connectable={connectable}
        known={known}
        clash={clash}
        connectError={connectError}
        connecting={connecting}
        onChange={(patch) => setForm((f) => ({ ...f, accountId, ...patch }))}
        onKnown={rememberKnown}
        onAccount={(id) => setForm((f) => chooseAccount({ ...f, accountId }, accounts, id, provider, options))}
        onConnect={(p, again) => void connect(p, undefined, again, again ? (account ?? dead)?.id : undefined)}
        onSubmit={submit}
        onClose={onClose}
        onRetryOptions={sendOptions.refresh}
        titleRef={titleRef}
        edit={editFacts}
      />
    </Modal>
  );
}
