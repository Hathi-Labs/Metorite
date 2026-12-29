"use client";

/**
 * Who waits for a seat, at the top of the Seat assignments tab (SGN-7, task
 * 6620, `signin_and_joining.md` §3.2). It draws nothing when nobody waits, and
 * that is each org with `SEAT_WAITING_ORGS` off.
 *
 * `SeatsTab` draws it above every state of the seat plane, because most admins
 * read the 403 state there. The words hold for each tier: a person on Pro waits
 * while a Standard seat is free. "Add seats" opens the billing page and promises
 * no purchase. The act that frees a seat is Remove, on the Members tab, and it
 * helps only when that member holds a seat on the same plan. An admin who reads
 * the 403 cannot see who holds a seat, so `seatsHidden` names who can.
 *
 * Fence: `seatWaiting.test.tsx`.
 */
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { statusAccent } from "@/lib/statusAccent";

import { waitingTitle } from "./lib/seatWaiting";

export default function SeatWaitingNotice({
  count,
  seatsHidden = false,
  onOpenMembers,
}: {
  count: number;
  /** The seat plane answered 403, so this admin cannot see who holds a seat. */
  seatsHidden?: boolean;
  onOpenMembers: () => void;
}) {
  if (count < 1) return null;
  return (
    <section
      aria-label="People who wait for a seat"
      data-seat-waiting-notice=""
      className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 sm:flex-row sm:items-center"
    >
      <div className="flex min-w-0 flex-1 items-start gap-3">
        <Icon
          name="Hourglass"
          size={16}
          aria-hidden
          className={`mt-0.5 shrink-0 ${statusAccent({ color: "amber" }).text}`}
        />
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-foreground">{waitingTitle(count)}</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            They signed in, and no seat on their plan was free. Add a seat, or remove a member who
            holds a seat on the same plan. Each person who waits can then check again on the sign-in
            page.
          </p>
          {seatsHidden && (
            <p className="mt-1 text-xs text-muted-foreground">
              You cannot see which members hold a seat. The person who manages the seats of this
              organization can.
            </p>
          )}
        </div>
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        <Button variant="secondary" size="sm" href="/settings/billing">
          Add seats
        </Button>
        {/* The tab is state of the page, and the address may already name it. So
            the click moves the tab too. */}
        <Button variant="secondary" size="sm" href="/settings/organization?tab=members" onClick={onOpenMembers}>
          Free a seat
        </Button>
      </div>
    </section>
  );
}
