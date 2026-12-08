"use client";

/**
 * The button and the sheet of "New invites" (CE-16d, §8.4 rule 8). Nothing
 * draws with the client flag off or with an empty list.
 */
import { useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { calendarEventsOn } from "@/lib/shell/calendarEventsFlag";
import { useCachedResource } from "@/lib/useCachedResource";

import { whenWords } from "../lib/externalEntries";
import {
  CHOICE_FAILED_WORDS,
  CHOSEN_WORDS,
  UNDO_FAILED_WORDS,
  chooseInvite,
  fetchNewInvites,
  newInvitesWords,
  readNewInvites,
  type InviteChoice,
  type NewInvite,
} from "../lib/newInvites";

/** The list, with no state, so a test can draw it. */
export function NewInviteList({
  invites,
  zone,
  busy = null,
  error = null,
  onChoose,
}: {
  invites: NewInvite[];
  zone: string;
  /** The id that is being saved. */
  busy?: string | null;
  error?: string | null;
  onChoose: (id: string, choice: Exclude<InviteChoice, "waiting">) => void;
}) {
  return (
    <div className="flex min-h-0 flex-col gap-2 overflow-y-auto p-3 text-sm">
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
      <ul className="flex flex-col gap-2">
        {invites.map(({ entry, sender, link, host }) => (
          <li key={entry.id} className="rounded-md border border-border p-2">
            <p className="break-words font-medium text-foreground">{entry.title}</p>
            <p className="text-foreground">{whenWords(entry, zone)}</p>
            {sender && <p className="break-all text-xs text-muted-foreground">From {sender}</p>}
            {entry.location && <p className="break-words text-xs text-muted-foreground">{entry.location}</p>}
            {link && (
              <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
                <span className="break-all text-xs text-muted-foreground">Call link: {host}</span>
                <Button variant="secondary" size="sm" href={link} target="_blank" rel="noopener noreferrer">
                  Open link
                </Button>
              </div>
            )}
            <div className="mt-2 flex flex-wrap justify-end gap-2">
              <Button variant="ghost" size="sm" disabled={busy !== null} onClick={() => onChoose(entry.id, "dismissed")}>
                Dismiss
              </Button>
              <Button variant="secondary" size="sm" disabled={busy !== null} onClick={() => onChoose(entry.id, "added")}>
                Add to calendar
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** `served`: the server sends events. Without it the route answers 404, and a
 *  call would leave an error in the console of each member. */
export function NewInvites({
  zone,
  served,
  onChanged,
}: {
  zone: string;
  served: boolean;
  /** Read the grid again after a choice. */
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const on = calendarEventsOn() && served;
  const res = useCachedResource<unknown>(on ? "calendar/invites/new" : null, () => fetchNewInvites());
  // A saved choice leaves the list at once, so a second click cannot follow.
  const [chosen, setChosen] = useState<string[]>([]);
  const invites = useMemo(
    () => (on ? readNewInvites(res.data).filter((i) => !chosen.includes(i.entry.id)) : []),
    [on, res.data, chosen],
  );
  const label = newInvitesWords(invites.length);
  const toast = useToast();

  async function undo(id: string) {
    const ids = await chooseInvite(id, "waiting");
    if (ids) setChosen((hidden) => hidden.filter((x) => !ids.includes(x)));
    else toast.show({ key: `invite-${id}`, variant: "error", title: UNDO_FAILED_WORDS });
    res.refresh();
    onChanged();
  }

  async function choose(id: string, choice: Exclude<InviteChoice, "waiting">) {
    setBusy(id);
    setError(null);
    const ids = await chooseInvite(id, choice);
    setBusy(null);
    if (ids) {
      setChosen((hidden) => [...hidden, ...ids]);
      toast.show({
        key: `invite-${id}`,
        title: CHOSEN_WORDS[choice],
        action: { label: "Undo", onClick: () => void undo(id) },
        timeout: 10000,
      });
    } else setError(CHOICE_FAILED_WORDS);
    // Also after a failure: a read shows what the server holds.
    res.refresh();
    onChanged();
  }

  // With the last invite gone, the sheet must not open by itself later.
  if (!label && open) {
    setOpen(false);
    setError(null);
  }

  if (!label) {
    // A failed read must not look like "no invites".
    return on && res.error && res.data === undefined ? (
      <p className="px-3 pt-1 text-right text-xs text-muted-foreground">
        Could not read your new invites. Try again in a minute.
      </p>
    ) : null;
  }
  return (
    <>
      <div className="flex justify-end px-3 pt-1">
        <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>
          {label}
        </Button>
      </div>
      {open && (
        <Modal
          open
          onClose={() => {
            setOpen(false);
            setError(null);
          }}
          size="sm"
          icon="Mail"
          title="New invites"
          description="From senders you do not know. They are not on your calendar."
        >
          <NewInviteList
            invites={invites}
            zone={zone}
            busy={busy}
            error={error}
            onChoose={(id, choice) => void choose(id, choice)}
          />
        </Modal>
      )}
    </>
  );
}
