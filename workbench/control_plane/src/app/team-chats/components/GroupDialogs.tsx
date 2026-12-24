"use client";

/**
 * The small dialogs of the menu of a group (TC-4): its name, its people, how
 * long it keeps messages, and its remove. Each one sends ONE change.
 */

import { useRef, useState, type ReactNode } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";

import {
  asTeamChatError,
  changeGroup,
  peopleChange,
  removeGroup,
  type GroupChange,
  type TeamChat,
} from "../lib/api";
import { MAX_NAME } from "../lib/fileName";
import {
  erasesWords,
  errorWords,
  isShorter,
  keepDays,
  keepLine,
  keepOf,
  nameOf,
  removeWords,
  type Keep,
  type Person,
} from "../lib/words";
import { KeepSelect } from "./FileDialog";
import PeoplePicker from "./PeoplePicker";

interface DialogProps {
  chat: TeamChat;
  onClose: () => void;
  /** The group as the server holds it now, and the words of the result. */
  onSaved: (chat: TeamChat, said: string) => void;
}

/** One save at a time, with the words of a refusal. */
function useSave({ chat, onClose, onSaved }: DialogProps, names: (email: string) => string = (e) => e) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** True when the change is saved. */
  async function save(change: GroupChange, said: (chat: TeamChat) => string): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError(null);
    try {
      const saved = await changeGroup(chat.id, change);
      onSaved(saved, said(saved));
      onClose();
      return true;
    } catch (err) {
      const refused = asTeamChatError(err);
      setError(errorWords(refused.code, refused.emails.map(names)));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, save };
}

/** The frame of a small dialog: its fields, and Save. */
function EditDialog({
  title,
  saveLabel,
  busy,
  disabled,
  onClose,
  onSave,
  children,
}: {
  title: string;
  saveLabel: string;
  busy: boolean;
  disabled?: boolean;
  onClose: () => void;
  onSave: () => void;
  children: ReactNode;
}) {
  const fields = useRef<HTMLDivElement>(null);
  return (
    <Modal
      open
      onClose={() => {
        if (!busy) onClose();
      }}
      title={title}
      size="sm"
      // On the first field, never on the close button: Enter must not close the dialog.
      initialFocus={() => fields.current?.querySelector<HTMLElement>("input, button") ?? true}
      className="max-h-[calc(100dvh-2rem)]"
    >
      <form
        className="flex min-h-0 flex-1 flex-col"
        onSubmit={(e) => {
          e.preventDefault();
          onSave();
        }}
      >
        <div ref={fields} className="flex min-h-0 flex-1 flex-col gap-1.5 overflow-y-auto px-4 py-4">
          {children}
        </div>
        <footer className="flex shrink-0 justify-end gap-2 border-t border-border px-4 py-3">
          <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" loading={busy} disabled={disabled}>
            {saveLabel}
          </Button>
        </footer>
      </form>
    </Modal>
  );
}

function FieldError({ id, words }: { id: string; words: string | null }) {
  return words ? (
    <p id={id} role="alert" className="text-xs text-destructive">
      {words}
    </p>
  ) : null;
}

export function RenameDialog(props: DialogProps) {
  const { chat, onClose } = props;
  const [title, setTitle] = useState(chat.title);
  const { busy, error, setError, save } = useSave(props);
  return (
    <EditDialog
      title="Rename this group"
      saveLabel="Save name"
      busy={busy}
      onClose={onClose}
      onSave={() => {
        const next = title.trim();
        if (!next) setError(errorWords("bad_title"));
        else if (next === chat.title) onClose();
        else void save({ title: next }, (saved) => `The group is now ${saved.title}.`);
      }}
    >
      <label htmlFor="team-chat-rename" className="text-xs font-medium text-foreground">
        Name
      </label>
      <Input
        id="team-chat-rename"
        autoComplete="off"
        maxLength={MAX_NAME}
        value={title}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? "team-chat-rename-error" : undefined}
        data-refused={error ? "true" : undefined}
        onChange={(e) => {
          setTitle(e.target.value);
          setError(null);
        }}
      />
      <FieldError id="team-chat-rename-error" words={error} />
    </EditDialog>
  );
}

export function PeopleDialog(props: DialogProps & { me: string }) {
  const { chat, onClose, me } = props;
  // The list as it was when the dialog opened. The save sends the difference.
  const [before] = useState(() => (chat.readers ?? []).map((r) => r.email));
  const [people, setPeople] = useState<Person[]>(() => chat.readers ?? []);
  const { busy, error, setError, save } = useSave(props, (email) =>
    nameOf(people.find((p) => p.email === email) ?? { email, name: "" }),
  );
  const away = (chat.readers ?? []).filter((r) => !r.active).map(nameOf);
  return (
    <EditDialog
      title="Who can read this group"
      saveLabel="Save"
      busy={busy}
      onClose={onClose}
      onSave={() => {
        // The last person may go too (`team_chats.md` §4). The group then has no reader.
        const change = peopleChange(before, people.map((p) => p.email));
        if (!change) onClose();
        else void save(change, () => "The list is saved.");
      }}
    >
      <PeoplePicker
        people={people}
        me={me}
        error={error}
        disabled={busy}
        titled
        onChange={(next) => {
          setPeople(next);
          setError(null);
        }}
      />
      {away.length > 0 ? (
        <p className="text-xs text-muted-foreground">
          {away.join(", ")} {away.length === 1 ? "has" : "have"} no active account, and cannot read it now.
        </p>
      ) : null}
    </EditDialog>
  );
}

export function KeepDialog(props: DialogProps) {
  const { chat, onClose } = props;
  const now = keepOf(chat.keep_days);
  const [keep, setKeep] = useState<Keep>(now);
  /** A shorter time that erases messages asks first (`DESIGN_SYSTEM.md` §12). */
  const [asking, setAsking] = useState(false);
  const erases = isShorter(keep, now) ? erasesWords(keep, chat.first_at) : null;
  const { busy, error, save } = useSave(props);
  const send = () => save({ keep_days: keepDays(keep) }, () => keepLine(keep));
  if (asking && erases) {
    return (
      <ConfirmDialog
        open
        title="Erase older messages?"
        subject={chat.title}
        body={erases}
        confirmLabel="Erase them"
        defaultFocus="cancel"
        busy={busy}
        onCancel={() => {
          if (!busy) setAsking(false);
        }}
        // A refusal goes back to the dialog, which shows its words.
        onConfirm={() => void send().then((saved) => saved || setAsking(false))}
      />
    );
  }
  return (
    <EditDialog
      title="Keep messages for"
      saveLabel="Save"
      busy={busy}
      onClose={onClose}
      onSave={() => {
        if (keep === now) onClose();
        else if (erases) setAsking(true);
        else void send();
      }}
    >
      <label htmlFor="team-chat-keep-edit" className="sr-only">
        Keep messages for
      </label>
      <KeepSelect id="team-chat-keep-edit" value={keep} onChange={setKeep} disabled={busy} />
      <p className="text-xs text-muted-foreground" role="status">
        {erases
          ? "Older messages are erased. You cannot get them back."
          : "Older messages are erased by themselves."}
      </p>
      <FieldError id="team-chat-keep-error" words={error} />
    </EditDialog>
  );
}

export function RemoveDialog({
  chat,
  onClose,
  onRemoved,
}: {
  chat: TeamChat;
  onClose: () => void;
  onRemoved: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <ConfirmDialog
      open
      title="Remove this group?"
      subject={chat.title}
      body={removeWords(chat.message_count)}
      note={error}
      confirmLabel="Remove group"
      cancelLabel="Keep it"
      defaultFocus="cancel"
      busy={busy}
      onCancel={() => {
        if (!busy) onClose();
      }}
      onConfirm={() => {
        if (busy) return;
        setBusy(true);
        setError(null);
        removeGroup(chat.id).then(onRemoved, (err: unknown) => {
          const refused = asTeamChatError(err);
          // Another admin removed it a moment ago, so the act is done.
          if (refused.code === "no_chat") onRemoved();
          else setError(refused.message);
          setBusy(false);
        });
      }}
    />
  );
}
