"use client";

/**
 * "Add a group", and "Bring in a newer file" of a group that is here (TC-4).
 *
 * Who does what: an admin exports a group on the phone, gives the file, names
 * who reads it, and sees how many messages came in, with a notice to post in
 * the group. The steps are in `lib/dialog.ts`.
 *
 * An upload can take a minute. It is sent once, and while a file is held or
 * sent, a press outside does not close the dialog.
 */

import { useEffect, useMemo, useReducer, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";

import { addGroup, asTeamChatError, bringInFile, type DateOrder, type TeamChat } from "../lib/api";
import {
  dialogStep,
  mayClose,
  missing,
  ranOutOfTime,
  startDialog,
  startShared,
  stepNumber,
} from "../lib/dialog";
import { MAX_NAME, refuseFile } from "../lib/fileName";
import {
  KEEP_CHOICES,
  cameInLine,
  groupNotice,
  CREDITS_LINE,
  keepOf,
  leftOutLine,
  nameOf,
  zoneLine,
  type Keep,
  type Person,
} from "../lib/words";
import { phoneZones } from "../lib/zones";
import PeoplePicker from "./PeoplePicker";

const ADDING = dialogStep(true);
const BRINGING = dialogStep(false);

export default function FileDialog({
  chat,
  me,
  filesOn,
  shared,
  onClose,
  onSaved,
  onOpen,
}: {
  /** The group that gets a newer file, or null to add a group. */
  chat: TeamChat | null;
  me: Person;
  /** Metorite keeps the photos and the files too, so the notice says it. */
  filesOn: boolean;
  /** The file of the share sheet (TC-L7), or null when it did not arrive. */
  shared?: File | null;
  onClose: () => void;
  /** The messages are in. `added` is the new group, and `isNew` says if any message is new. */
  onSaved: (added: TeamChat | null, isNew: boolean) => void;
  /** Open the group that the dialog added. */
  onOpen: (chatId: string) => void;
}) {
  const adding = chat === null;
  const sharedCode = shared ? refuseFile(shared) : "share_lost";
  const [state, dispatch] = useReducer(adding ? ADDING : BRINGING, me, (first) =>
    shared === undefined ? startDialog(first) : startShared(adding, first, shared?.name ?? "", sharedCode),
  );
  const [file, setFile] = useState<File | null>(sharedCode === null ? (shared ?? null) : null);
  const sending = useRef(false);

  // My name comes from the directory, after the dialog opens.
  useEffect(() => {
    dispatch({ type: "named", person: me });
  }, [me]);

  function pick(picked: File | undefined) {
    if (!picked) return;
    const code = refuseFile(picked);
    if (code) {
      dispatch({ type: "refused", code });
      return;
    }
    setFile(picked);
    dispatch({ type: "picked", fileName: picked.name });
  }

  async function send(dateOrder?: DateOrder) {
    if (sending.current || !file || state.mayFinish) return;
    dispatch({ type: "send" });
    if (adding && missing(state)) return;
    sending.current = true;
    try {
      if (chat) {
        const { counts } = await bringInFile(chat.id, file, dateOrder);
        dispatch({ type: "sent", counts });
        onSaved(null, counts.added > 0);
      } else {
        const { chat: added, counts } = await addGroup({
          file,
          title: state.title,
          emails: state.people.map((p) => p.email),
          keep: state.keep,
          tz: state.zone,
          dateOrder,
        });
        dispatch({ type: "sent", counts, chat: added });
        onSaved(added, true);
      }
    } catch (err) {
      const error = asTeamChatError(err);
      const names = error.emails.map((email) =>
        nameOf(state.people.find((p) => p.email === email) ?? { email, name: "" }),
      );
      dispatch({ type: "refused", code: error.code, names });
      // The messages can be in, so the list reads again.
      if (ranOutOfTime(error.code)) onSaved(null, false);
    } finally {
      sending.current = false;
    }
  }

  // Each step puts the focus on its first thing, and an error on its field.
  // On a phone that is never a text field, so the keyboard stays down.
  const steps = useRef<HTMLDivElement>(null);
  const lastStep = useRef<string | null>(null);
  const firstThing = () => steps.current?.querySelector<HTMLElement>("[data-step-focus]") ?? null;
  useEffect(() => {
    const moved = lastStep.current !== state.step;
    lastStep.current = state.step;
    if (!moved && state.error === null) return;
    const wrong = steps.current?.querySelector<HTMLElement>('[aria-invalid="true"]');
    (wrong ?? firstThing())?.focus({ preventScroll: true });
  }, [state.step, state.error]);

  const closes = mayClose(state);
  const error = (place: string) => (state.error?.place === place ? state.error.words : null);
  const result = state.result;

  return (
    <Modal
      open
      onClose={() => {
        if (closes) onClose();
      }}
      showClose={closes}
      title={adding ? "Add a group" : `Bring in a newer file for ${chat.title}`}
      description={adding ? `Step ${stepNumber(state.step)} of 3` : undefined}
      size="md"
      className="max-h-[calc(100dvh-2rem)]"
      initialFocus={() => firstThing() ?? true}
    >
      <div ref={steps} className="flex min-h-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
          {state.step === "file" ? <FileStep error={error("file")} onPick={pick} /> : null}

          {state.step === "details" ? (
            <form
              id="team-chat-details"
              className="flex flex-col gap-4"
              onSubmit={(e) => {
                e.preventDefault();
                void send();
              }}
            >
              <div className="flex flex-col gap-1.5">
                <p
                  data-step-focus=""
                  tabIndex={-1}
                  className="flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-xs text-foreground"
                >
                  <Icon name="FileText" size={14} className="shrink-0 text-muted-foreground" aria-hidden />
                  <span className="min-w-0 flex-1 truncate">{state.fileName}</span>
                </p>
                {adding ? (
                  <ZoneLine zone={state.zone} onChange={(value) => dispatch({ type: "zone", value })} />
                ) : null}
              </div>
              {adding ? (
                <>
                  <div className="flex flex-col gap-1.5">
                    <label htmlFor="team-chat-name" className="text-xs font-medium text-foreground">
                      Name
                    </label>
                    <Input
                      id="team-chat-name"
                      inputSize="md"
                      autoComplete="off"
                      maxLength={MAX_NAME}
                      placeholder="Dispatch"
                      value={state.title}
                      aria-invalid={error("title") ? true : undefined}
                      aria-describedby={error("title") ? "team-chat-name-error" : undefined}
                      data-refused={error("title") ? "true" : undefined}
                      onChange={(e) => dispatch({ type: "title", value: e.target.value })}
                    />
                    {error("title") ? (
                      <p id="team-chat-name-error" role="alert" className="text-xs text-destructive">
                        {error("title")}
                      </p>
                    ) : null}
                  </div>
                  <PeoplePicker
                    people={state.people}
                    me={me.email}
                    error={error("people")}
                    onChange={(value) => dispatch({ type: "people", value })}
                  />
                  <div className="flex flex-col gap-1.5">
                    <label htmlFor="team-chat-keep" className="text-xs font-medium text-foreground">
                      Keep messages for
                    </label>
                    <KeepSelect
                      id="team-chat-keep"
                      value={state.keep}
                      onChange={(value) => dispatch({ type: "keep", value })}
                    />
                  </div>
                </>
              ) : (
                <p className="text-xs text-muted-foreground">
                  The group keeps the messages that it has. Only the new ones come in.
                </p>
              )}
              <p className="text-xs text-muted-foreground">{CREDITS_LINE}</p>
              {error("form") ? (
                <p role="alert" className="text-xs text-destructive">
                  {error("form")}
                </p>
              ) : null}
            </form>
          ) : null}

          {state.step === "sending" ? <Sending /> : null}

          {state.step === "date" ? (
            <div className="flex flex-col gap-4 py-2">
              <div className="flex flex-col gap-1">
                <p className="text-sm text-foreground">Is 4/5 the 4th of May or the 5th of April?</p>
                <p className="text-xs text-muted-foreground">
                  Phones write a date in two ways, and this file does not show which one.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="secondary" data-step-focus="" onClick={() => void send("dmy")}>
                  The 4th of May
                </Button>
                <Button type="button" variant="secondary" onClick={() => void send("mdy")}>
                  The 5th of April
                </Button>
              </div>
            </div>
          ) : null}

          {state.step === "done" && result ? (
            <div className="flex flex-col gap-4">
              <div className="flex items-start gap-2.5">
                <Icon name="CheckCircle" size={18} className="mt-px shrink-0 text-success" aria-hidden />
                <div className="flex flex-col gap-1" role="status">
                  <p className="text-sm text-foreground">{cameInLine(result.counts, adding)}</p>
                  {leftOutLine(result.counts) ? (
                    <p className="text-xs text-muted-foreground">{leftOutLine(result.counts)}</p>
                  ) : null}
                </div>
              </div>
              {adding ? <Notice text={groupNotice(result.readers, me, filesOn)} /> : null}
            </div>
          ) : null}
        </div>

        {state.step !== "sending" ? (
          <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-4 py-3">
            {state.step === "file" || state.step === "date" ? (
              <Button type="button" variant="secondary" size="sm" onClick={onClose}>
                Cancel
              </Button>
            ) : null}
            {state.step === "details" ? (
              <>
                <Button type="button" variant="ghost" size="sm" onClick={onClose}>
                  {state.mayFinish ? "Close" : "Cancel"}
                </Button>
                {state.mayFinish ? null : (
                  <>
                    <Button type="button" variant="secondary" size="sm" onClick={() => dispatch({ type: "back" })}>
                      Back
                    </Button>
                    <Button type="submit" form="team-chat-details" size="sm">
                      {adding ? "Add group" : "Bring in"}
                    </Button>
                  </>
                )}
              </>
            ) : null}
            {state.step === "done" ? (
              <Button
                type="button"
                size="sm"
                data-step-focus=""
                onClick={() => {
                  onClose();
                  if (result?.chatId && result.readers.some((r) => r.email === me.email)) {
                    onOpen(result.chatId);
                  }
                }}
              >
                Done
              </Button>
            ) : null}
          </footer>
        ) : null}
      </div>
    </Modal>
  );
}

// ── The first step: how to export, and the file ─────────────────────────────

const PHONES = {
  android: [
    "Open the group in WhatsApp. Tap the three dots, then More.",
    "Tap Export chat.",
    "Choose Without media, and send the file to yourself.",
  ],
  iphone: [
    "Open the group in WhatsApp, and tap its name.",
    "Scroll down, and tap Export chat.",
    "Choose Without media, and send the file to yourself.",
  ],
} as const;

type Phone = keyof typeof PHONES;

const PHONE_TABS = [
  { id: "android", label: "Android" },
  { id: "iphone", label: "iPhone" },
];

function FileStep({ error, onPick }: { error: string | null; onPick: (file: File | undefined) => void }) {
  const [phone, setPhone] = useState<Phone>("android");
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-foreground">Export the chat from your phone</h3>
        <Tabs
          tabs={PHONE_TABS}
          activeTab={phone}
          onTabChange={(id) => setPhone(id as Phone)}
          chrome="inline"
        />
      </div>
      <ol className="flex list-decimal flex-col gap-1.5 pl-5 text-sm text-foreground marker:text-muted-foreground">
        {PHONES[phone].map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>
      <div
        className={`flex flex-col items-center gap-2 rounded-lg border-2 border-dashed px-4 py-8 text-center transition-colors ${
          over ? "border-primary bg-primary/10" : error ? "border-destructive/50" : "border-border"
        }`}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          onPick(e.dataTransfer.files[0]);
        }}
      >
        <input
          ref={input}
          type="file"
          accept=".txt,.zip,text/plain,application/zip"
          className="hidden"
          onChange={(e) => {
            onPick(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <Button type="button" icon="Upload" data-step-focus="" onClick={() => input.current?.click()}>
          Choose the file
        </Button>
        <p className="text-xs text-muted-foreground">
          <span className="pointer-coarse:hidden">Or drop it here. </span>It ends in .txt or .zip. You do
          not need the photos.
        </p>
      </div>
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

// ── The time zone ───────────────────────────────────────────────────────────

/**
 * The zone of the times in the file, in one quiet line. The file does not say
 * it, and a wrong one moves each message (`team_chats.md` §5).
 */
function ZoneLine({ zone, onChange }: { zone: string; onChange: (zone: string) => void }) {
  const [choosing, setChoosing] = useState<"no" | "yes" | "done">("no");
  // Four hundred zones, so only a person who asks for them pays for the list.
  const options = useMemo(() => (choosing === "yes" ? phoneZones(zone) : []), [choosing, zone]);
  if (choosing === "yes") {
    return (
      <SelectButton
        label="Time zone of the phone"
        value={zone}
        options={options}
        filterAbove={8}
        autoOpen
        widthClass="w-full"
        onChange={onChange}
        onClose={() => setChoosing("done")}
      />
    );
  }
  return (
    <p className="px-1 text-xs text-muted-foreground">
      {zoneLine(zone)}{" "}
      <Button
        type="button"
        variant="text"
        size="none"
        layout="inline"
        className="text-xs underline underline-offset-2"
        aria-label="Change the time zone"
        // The focus comes back here after a choice.
        autoFocus={choosing === "done"}
        onClick={() => setChoosing("yes")}
      >
        Change
      </Button>
    </p>
  );
}

// ── The wait ────────────────────────────────────────────────────────────────

/** After this long, the words say that a long wait is normal. */
const LONG_WAIT_MS = 10_000;

function Sending() {
  const [long, setLong] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), LONG_WAIT_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div
      role="status"
      data-step-focus=""
      tabIndex={-1}
      className="flex flex-col items-center gap-3 px-6 py-16 text-center"
    >
      <Icon name="Loader2" size={20} className="animate-spin text-muted-foreground" aria-hidden />
      <p className="text-sm text-foreground">Bringing in the messages…</p>
      <p className="text-xs text-muted-foreground">
        {long
          ? "Still working. A big group can take a minute or two."
          : "This can take a minute. Keep this window open."}
      </p>
    </div>
  );
}

// ── The notice for the group ────────────────────────────────────────────────

/** How long "Copied" stays on the button (§4b, Confirm). */
const COPIED_MS = 1_500;

export function Notice({ text }: { text: string }) {
  const [copied, setCopied] = useState<"idle" | "yes" | "no">("idle");
  useEffect(() => {
    if (copied !== "yes") return;
    const timer = setTimeout(() => setCopied("idle"), COPIED_MS);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted-foreground">
        Please post this in the group, so that everyone knows.
      </p>
      <div className="flex flex-col items-start gap-3 rounded-lg bg-muted px-3 py-3">
        <p className="text-sm text-foreground [overflow-wrap:anywhere]">{text}</p>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          icon={copied === "yes" ? "Check" : "Copy"}
          onClick={() => {
            navigator.clipboard.writeText(text).then(
              () => setCopied("yes"),
              () => setCopied("no"),
            );
          }}
        >
          {copied === "yes" ? "Copied" : "Copy"}
        </Button>
        {copied === "no" ? (
          <p role="alert" className="text-xs text-destructive">
            The browser did not let us copy. Select the words, and copy them.
          </p>
        ) : null}
      </div>
    </div>
  );
}

// ── How long to keep ────────────────────────────────────────────────────────

export function KeepSelect({
  id,
  value,
  onChange,
  disabled,
}: {
  id: string;
  value: Keep;
  onChange: (value: Keep) => void;
  disabled?: boolean;
}) {
  return (
    <SelectButton
      id={id}
      label="Keep messages for"
      value={value}
      options={KEEP_CHOICES}
      disabled={disabled}
      widthClass="w-full"
      onChange={(next) => onChange(keepOf(next === "none" ? null : Number(next)))}
    />
  );
}
