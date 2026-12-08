/**
 * How an external event looks (CE-5a, `calendar_events_reminders.md` §6.2).
 * A muted surface with a stripe. The stripe is `--hatch-stripe`, a token of
 * `globals.css` and `themes.ts`. No colour is written here.
 *
 * A free entry (`busy` false) is lighter. A tentative one has a dashed border.
 * One that I have not accepted is dashed with a light fill, `--external-pending`
 * (CE-18). A declined or a cancelled one is muted and struck, with no stripe.
 */
const STRIPES =
  "bg-[image:repeating-linear-gradient(135deg,var(--hatch-stripe)_0_2px,transparent_2px_7px)]";

export function externalLook(e: { free: boolean; tentative: boolean; pending?: boolean; declined?: boolean; cancelled?: boolean }): string {
  if (e.declined || e.cancelled) return "bg-[var(--external-pending)] border border-border text-muted-foreground line-through";
  return [
    e.pending ? "bg-[var(--external-pending)]" : e.free ? "bg-muted/40" : "bg-muted",
    STRIPES,
    "text-foreground border",
    // In dark mode the two fills are close, so a pending border is full ink.
    e.pending ? "border-dashed border-muted-foreground" : e.tentative ? "border-dashed border-muted-foreground/60" : "border-border",
  ]
    .filter(Boolean)
    .join(" ");
}
