"use client";

/**
 * The Calendars tab of the side panel (CAL-UX-4). It lists each account with
 * its calendars. The tick of a calendar shows or hides it on the grid at once,
 * on this device. It never stops the sync and it calls no API: the choice goes
 * to `hiddenCalendars` and stays in this browser. Stopping a calendar for good
 * is the job of Calendar settings, which the link at the foot opens.
 */
import { productName } from "@/lib/brand";
import Checkbox from "@/components/ui/Checkbox";
import { categoricalAccent } from "@/lib/categorical";

import { useCalendarConnections } from "../lib/useCalendarConnect";
import { isEnabled, type CalendarConnection } from "../lib/calendarConnections";
import { calendarKey } from "../lib/hiddenCalendars";

/** The key of the Metorite calendar of tasks. A synced calendar never has this form. */
export const TASKS_KEY = "metorite:tasks";

function Row({ name, colour, checked, onChange }: { name: string; colour: string; checked: boolean; onChange: () => void }) {
  return (
    <li>
      <label className="flex min-w-0 cursor-pointer items-center gap-2.5 rounded-md px-1 py-1.5 text-xs text-foreground hover:bg-secondary/60">
        <Checkbox checked={checked} onChange={onChange} aria-label={`Show ${name}`} />
        <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${colour}`} />
        <span className="min-w-0 flex-1 truncate">{name}</span>
      </label>
    </li>
  );
}

function Account({ row, hidden, onToggle }: { row: CalendarConnection; hidden: ReadonlySet<string>; onToggle: (key: string) => void }) {
  // A calendar that settings turned off no longer syncs, so it has nothing to hide.
  const shown = row.calendars.filter((c) => c.on);
  return (
    <section aria-label={row.account_email} className="mb-3">
      <h3 className="truncate px-1 pb-0.5 text-xs text-muted-foreground">{row.account_email}</h3>
      {shown.length === 0 ? (
        <p className="px-1 py-1 text-xs text-muted-foreground">Its calendars show after the first sync.</p>
      ) : (
        <ul className="flex flex-col">
          {shown.map((c) => {
            const key = calendarKey(row.id, c.id);
            return (
              <Row
                key={c.id}
                name={c.name}
                colour={categoricalAccent(key).dot}
                checked={!hidden.has(key)}
                onChange={() => onToggle(key)}
              />
            );
          })}
        </ul>
      )}
    </section>
  );
}

export function CalendarsTab({
  hidden,
  onToggle,
  showDeclined,
  onShowDeclined,
  onOpenSettings,
}: {
  hidden: ReadonlySet<string>;
  onToggle: (key: string) => void;
  showDeclined: boolean;
  onShowDeclined: (on: boolean) => void;
  onOpenSettings: () => void;
}) {
  const list = useCalendarConnections().data;
  const accounts = list && isEnabled(list) ? list.connections.filter((c) => c.status !== "disconnected") : [];
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-3 py-3">
      {accounts.map((a) => (
        <Account key={a.id} row={a} hidden={hidden} onToggle={onToggle} />
      ))}
      {accounts.length === 0 && (
        <p className="px-1 pb-3 text-xs text-muted-foreground">No calendar is connected yet. Connect one in Calendar settings.</p>
      )}
      <section aria-label={productName()} className="mb-3">
        <h3 className="px-1 pb-0.5 text-xs text-muted-foreground">{productName()}</h3>
        <ul className="flex flex-col">
          <Row name="My tasks" colour="bg-primary" checked={!hidden.has(TASKS_KEY)} onChange={() => onToggle(TASKS_KEY)} />
          <li>
            <label className="flex cursor-pointer items-center gap-2.5 rounded-md px-1 py-1.5 text-xs text-foreground hover:bg-secondary/60">
              <Checkbox checked={showDeclined} onChange={() => onShowDeclined(!showDeclined)} aria-label="Show declined meetings" />
              <span className="min-w-0 flex-1 truncate">Show declined meetings</span>
            </label>
          </li>
        </ul>
      </section>
      <button
        type="button"
        onClick={onOpenSettings}
        className="tech-transition mt-1 self-start rounded-md px-1 py-1 text-xs font-medium text-primary hover:underline focus-visible:ring-2 focus-visible:ring-ring"
      >
        Calendar settings
      </button>
    </div>
  );
}
