"use client";

/**
 * "Also sync its calendar?" (WS-CAL CE-10d, task 3069).
 *
 * A member whose Gmail or Outlook mailbox is already connected can add its calendar with one
 * press. Mail and calendar stay two connections, and the member consents once for the calendar
 * scope. The gateway lists the offers in `mailbox_offers`. ONE component draws them in three
 * places: Calendar settings, the Calendar page prompt and the email Accounts list.
 *
 * It draws nothing while loading, while the feature is off (a 404 on the list), and while the
 * list holds no offer. The press posts the connect call with the address as `login_hint`, then
 * sends the browser to the consent URL, and only through `safeConsentUrl`. The return from the
 * provider lands on Calendar, where `CalendarConnectReturn` shows the result and refreshes the
 * list. The offer then leaves, because the gateway no longer lists it.
 *
 * CE-10h (task 5908, owner 2026-12-10): one card for each mailbox crowded the mail sidebar. The
 * sidebar and the Calendar page now draw ONE line, `CalendarOfferLine`: "Sync your calendars ·
 * Later". A press on the line opens Calendar settings. Later puts the offers off on the server
 * (`useOfferLater`), so it holds on each device. A mailbox connected after a Later shows the line
 * again, for that mailbox alone. Calendar settings keeps the full list, and the mailbox menu
 * keeps "Sync its calendar…". Both ignore Later.
 *
 * Fence: `AlsoSyncCalendar.test.tsx`.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";

import {
  FULL_GUIDE_LINE,
} from "../lib/connectGuide";
import {
  LATER_FAILED,
  LATER_LABEL,
  OFFER_BUTTON,
  OFFER_SETTINGS_HREF,
  ONE_OUTLOOK_LINE,
  nudgeLine,
  nudgeOffers,
  PROVIDER_NAME,
  offerButtonLabel,
  offerLine,
  visibleOffers,
  type ConnectionsList,
  type MailboxOffer,
} from "../lib/calendarConnections";
import { useCalendarConnections, useConnect, useOfferLater } from "../lib/useCalendarConnect";
import { ProviderMark } from "./ProviderMark";

export interface AlsoSyncViewProps {
  list: ConnectionsList | null | undefined;
  /** The address whose press is running, or null. */
  activeAddress: string | null;
  /** A request runs. Every button waits. */
  busy: boolean;
  error: string | null;
  onSync: (offer: MailboxOffer) => void;
  className?: string;
  /** CAL-UX-1: one quiet row for each mailbox, its address and "Add". The settings window uses it. */
  quiet?: boolean;
  /** Calendar settings says first that one Outlook calendar syncs at a time (CE-10h item 6). */
  outlookNote?: boolean;
}

/**
 * Say "One Outlook calendar can sync at a time" when a press on one Outlook offer would remove
 * another Outlook calendar: two Outlook offers, or an Outlook offer beside a connected one.
 */
export function needsOutlookNote(list: ConnectionsList | null | undefined): boolean {
  const offers = visibleOffers(list).filter((o) => o.provider === "outlook").length;
  const linked = (list?.connections ?? []).some((c) => c.provider === "outlook");
  return offers >= 2 || (offers >= 1 && linked);
}

/** The pure face. Null when there is nothing to offer. */
export function AlsoSyncView({ list, activeAddress, busy, error, onSync, className = "", quiet = false, outlookNote = false }: AlsoSyncViewProps) {
  const offers = visibleOffers(list);
  if (offers.length === 0) return null;
  const note = outlookNote && needsOutlookNote(list) && (
    <p className="mb-1.5 text-xs text-muted-foreground" data-one-outlook="">{ONE_OUTLOOK_LINE}</p>
  );
  if (quiet) {
    return (
      <section aria-label="Add the calendars of your mailboxes" className={className}>
        <p className="mb-1 text-sm font-medium text-foreground">Add the calendars of your mailboxes</p>
        {note}
        <ul>
          {offers.map((o) => (
            <li key={`${o.provider}:${o.address}`} className="flex items-center gap-2 border-t border-border py-2 text-sm">
              <ProviderMark provider={o.provider} small />
              <span className="min-w-0 flex-1 break-words text-foreground">{o.address}</span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                aria-label={offerButtonLabel(o)}
                loading={busy && activeAddress === o.address}
                disabled={busy}
                onClick={() => onSync(o)}
              >
                Add
              </Button>
            </li>
          ))}
        </ul>
        {error && (
          <p role="alert" className="mt-1.5 text-xs text-destructive">
            {error}
          </p>
        )}
      </section>
    );
  }
  return (
    <section aria-label="Also sync its calendar" className={className}>
      {note}
      <ul className="space-y-1.5">
        {offers.map((o) => (
          <li
            key={`${o.provider}:${o.address}`}
            className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-background/60 p-2 text-xs"
          >
            <span className="min-w-0 flex-1 basis-40 break-words text-muted-foreground">
              <span className="font-medium text-foreground">{PROVIDER_NAME[o.provider]}.</span> {offerLine(o)}
            </span>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              icon="Calendar"
              aria-label={offerButtonLabel(o)}
              loading={busy && activeAddress === o.address}
              disabled={busy}
              onClick={() => onSync(o)}
            >
              {OFFER_BUTTON}
            </Button>
          </li>
        ))}
      </ul>
      {error && (
        <p role="alert" className="mt-1.5 text-xs text-destructive">
          {error} <span className="text-muted-foreground">{FULL_GUIDE_LINE}</span>
        </p>
      )}
    </section>
  );
}

/** The wired component: the full list, for Calendar settings. It ignores Later. */
export default function AlsoSyncCalendar({ className = "", quiet = false, outlookNote = false }: { className?: string; quiet?: boolean; outlookNote?: boolean }) {
  const res = useCalendarConnections();
  const { connecting, error, connect } = useConnect();
  const [active, setActive] = useState<string | null>(null);
  return (
    <AlsoSyncView
      list={res.data}
      activeAddress={active}
      busy={connecting !== null}
      error={error}
      className={className}
      quiet={quiet}
      outlookNote={outlookNote}
      onSync={(o) => {
        setActive(o.address);
        void connect(o.provider, o.address);
      }}
    />
  );
}

export interface OfferLineViewProps {
  /** The offers that the line stands for. None draws nothing. */
  offers: readonly MailboxOffer[];
  /** A page that is Calendar already opens its settings sheet. Without it the line links to Calendar settings. */
  onOpen?: () => void;
  onLater: () => void;
  className?: string;
}

/** The pure face of the one line (CE-10h): "Sync your calendars · Later". */
export function OfferLineView({ offers, onOpen, onLater, className = "" }: OfferLineViewProps) {
  if (offers.length === 0) return null;
  return (
    <div
      role="group"
      aria-label="Calendar sync"
      className={`flex min-w-0 items-center gap-1 text-xs ${className}`}
      data-calendar-offer-line={offers.length}
    >
      {onOpen ? (
        <Button type="button" variant="text" size="sm" onClick={onOpen} className="min-w-0 justify-start px-1! text-xs!">
          <span className="truncate" title={nudgeLine(offers.length)}>{nudgeLine(offers.length)}</span>
        </Button>
      ) : (
        <Button variant="text" size="sm" href={OFFER_SETTINGS_HREF} className="min-w-0 justify-start px-1! text-xs!">
          <span className="truncate" title={nudgeLine(offers.length)}>{nudgeLine(offers.length)}</span>
        </Button>
      )}
      <span aria-hidden="true" className="text-muted-foreground">·</span>
      <Button type="button" variant="text" size="sm" onClick={onLater} aria-label={`${LATER_LABEL}: hide the calendar sync line`}
        className="shrink-0 px-1! text-xs! text-muted-foreground">
        {LATER_LABEL}
      </Button>
    </div>
  );
}

/**
 * The wired line, for the mail sidebar and the Calendar page. It reads the list and the member's
 * Later, opens Calendar settings, and saves a Later. `onOpen` replaces the move to Calendar
 * settings, for a page that is Calendar already.
 */
export function CalendarOfferLine({ className = "", onOpen }: { className?: string; onOpen?: () => void }) {
  const res = useCalendarConnections();
  const { later, putOff } = useOfferLater();
  const toast = useToast();
  const offers = nudgeOffers(res.data, later);
  async function onLater() {
    if (!(await putOff(offers, res.data))) toast.show({ key: "calendar-later", variant: "error", title: LATER_FAILED });
  }
  return (
    <OfferLineView
      offers={offers}
      className={className}
      onOpen={onOpen}
      onLater={() => void onLater()}
    />
  );
}
