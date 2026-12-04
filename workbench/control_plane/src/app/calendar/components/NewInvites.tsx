"use client";

/**
 * The button and the sheet of "New invites" (CE-16d, §8.4 rule 8). Nothing
 * draws with the client flag off or with an empty list.
 */
import { useMemo, useState } from "react";

import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { calendarEventsOn } from "@/lib/shell/calendarEventsFlag";
import { useCachedResource } from "@/lib/useCachedResource";

import { whenWords } from "../lib/externalEntries";
import { fetchNewInvites, newInvitesWords, readNewInvites, type NewInvite } from "../lib/newInvites";

/** The list, with no state, so a test can draw it. */
export function NewInviteList({ invites, zone }: { invites: NewInvite[]; zone: string }) {
  return (
    <div className="flex min-h-0 flex-col gap-2 overflow-y-auto p-3 text-sm">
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
          </li>
        ))}
      </ul>
    </div>
  );
}

/** `served`: the server sends events. Without it the route answers 404, and a
 *  call would leave an error in the console of each member. */
export function NewInvites({ zone, served }: { zone: string; served: boolean }) {
  const [open, setOpen] = useState(false);
  const on = calendarEventsOn() && served;
  const res = useCachedResource<unknown>(on ? "calendar/invites/new" : null, () => fetchNewInvites());
  const invites = useMemo(() => (on ? readNewInvites(res.data) : []), [on, res.data]);
  const label = newInvitesWords(invites.length);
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
          onClose={() => setOpen(false)}
          size="sm"
          icon="Mail"
          title="New invites"
          description="From senders you do not know. They are not on your calendar."
        >
          <NewInviteList invites={invites} zone={zone} />
        </Modal>
      )}
    </>
  );
}
