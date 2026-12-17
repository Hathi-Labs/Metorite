"use client";

/**
 * The frame of every Home card (`navigation_shell.md` §4.4, NS-3).
 *
 * One frame, so each card an app exports looks like its neighbours: the same
 * header, the same padding, the same error line. The app owns what goes
 * inside it. The header names the card and its source app (§4.4 bullet 3),
 * and it may carry one link on the right.
 *
 * My Day's feed cards use the same frame (`my_day_feed.md` §4.2, MD-1b).
 * `FeedCard` passes an `eyebrow`, its source line above the heading, and a
 * `titleHref`, so the headline is the door to the entity. It passes no
 * `icon`, because the app's icon sits in the source line.
 */
import Link from "next/link";

import type { DoneRow } from "@/app/tasks/lib/completeFromHome";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

export function HomeCard({
  title,
  icon,
  source,
  link,
  eyebrow,
  titleHref,
  titleClassName = "",
  headingLevel = 2,
  footer,
  className = "",
  testId,
  children,
}: {
  title: string;
  /** The card's icon beside the title. A feed card puts it in its eyebrow. */
  icon?: string;
  /** The app the card reads, printed muted beside the title. */
  source?: string;
  /** One quiet link in the header, such as "Plan my day". */
  link?: { href: string; label: string };
  /** One muted line above the title: a feed card's source line (§4.2). */
  eyebrow?: React.ReactNode;
  /** The title links here: the door to the entity (§4.2 item 7). */
  titleHref?: string;
  /** Extra classes of the heading, such as `break-words` for a long lead. */
  titleClassName?: string;
  /**
   * The level of the title. 2 by default. A page that sets its cards under a
   * section heading of level 2 passes 3, so the outline nests (AROH-10e).
   */
  headingLevel?: 2 | 3;
  footer?: React.ReactNode;
  className?: string;
  testId?: string;
  children: React.ReactNode;
}) {
  const headingId = `home-card-${testId ?? title.toLowerCase().replace(/\s+/g, "-")}`;
  const headingClass = `text-sm font-semibold text-foreground outline-none ${titleClassName}`;
  // `cc-link`: the house keyboard focus ring of a text link (globals.css,
  // one declaration with `.cc-control`).
  const heading = titleHref ? (
    <Link href={titleHref} className="cc-link rounded-sm hover:underline underline-offset-2">
      {title}
    </Link>
  ) : (
    title
  );
  return (
    <section
      aria-labelledby={headingId}
      data-testid={testId}
      data-home-card=""
      className={`min-w-0 rounded-xl border border-border bg-card glass:rounded-[16px] glass:border-transparent glass:glass-raised ${className}`}
    >
      {eyebrow ? <div className="px-4 pt-3 text-xs text-muted-foreground">{eyebrow}</div> : null}
      <header className={`flex items-center gap-2 px-4 pb-2 ${eyebrow ? "pt-1" : "pt-3.5"}`}>
        {icon ? <Icon name={icon} size={15} className="shrink-0 text-muted-foreground" /> : null}
        {/* `tabIndex={-1}`: focus lands here when the card's last row leaves.
            A level 3 title carries `data-leave-focus`, the mark that
            `moveFocusAfterLeave` finds where a card has no `h2`. */}
        {headingLevel === 3 ? (
          <h3 id={headingId} tabIndex={-1} data-leave-focus="" className={headingClass}>
            {heading}
          </h3>
        ) : (
          <h2 id={headingId} tabIndex={-1} className={headingClass}>
            {heading}
          </h2>
        )}
        {source ? <span className="truncate text-xs text-muted-foreground">{source}</span> : null}
        {link ? (
          <Link
            href={link.href}
            className="ml-auto inline-flex min-h-8 shrink-0 items-center gap-1 rounded-md px-1.5 text-xs font-medium text-primary hover:underline underline-offset-2"
          >
            {link.label}
            <Icon name="ArrowRight" size={12} />
          </Link>
        ) : null}
      </header>
      <div className="px-2 pb-2">{children}</div>
      {footer ? (
        <footer className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border px-4 py-2">
          {footer}
        </footer>
      ) : null}
    </section>
  );
}

/** A card's own failure: one muted line and Retry. Never a blank card. */
export function CardError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2 px-2 py-3" role="alert">
      <Icon name="CloudOff" size={14} className="shrink-0 text-muted-foreground" />
      <span className="text-sm text-muted-foreground">{message}</span>
      <Button variant="secondary" size="sm" icon="RefreshCw" onClick={onRetry} className="ml-auto">
        Retry
      </Button>
    </div>
  );
}

/** A quiet link in a card's footer. */
export function FooterLink({ href, icon, children }: { href: string; icon?: string; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className="inline-flex min-h-8 items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
    >
      {icon ? <Icon name={icon} size={13} /> : null}
      {children}
    </Link>
  );
}

/**
 * Where focus goes when a row leaves: the NEXT row's act, or the card's
 * heading when the row was the last. Pure, so the rule is a test.
 */
export function focusTarget<T>(acts: readonly T[], from: T, heading: T | null): T | null {
  const at = acts.indexOf(from);
  if (at === -1) return null;
  return acts[at + 1] ?? heading;
}

/**
 * Move focus off an act whose row is leaving. Mark each row's act control
 * with `data-row-act`. Nothing moves unless that control holds focus, so a
 * row that leaves for another reason never steals it.
 *
 * The scope is a Home card, or the shell bell's panel (`data-needs-panel`,
 * NS-6). After the last row, focus goes to the card's heading, or to the
 * panel's `data-leave-focus` control.
 */
export function moveFocusAfterLeave(from: HTMLElement | null): void {
  if (!from || typeof document === "undefined" || document.activeElement !== from) return;
  // My Day's feed (MD-1b): an act can take its whole card away, so the scope
  // is the feed, and an act marked `data-leaves-card` skips its own card.
  const card = from.closest("[data-feed]") ?? from.closest("[data-home-card], [data-needs-panel]");
  if (!card) return;
  const own = from.hasAttribute("data-leaves-card") ? from.closest("[data-home-card]") : null;
  // A feed row draws its acts twice, one form for a phone and one from `sm`,
  // and CSS hides one (task 1898). A hidden control takes no focus, so only
  // a drawn one is a target.
  const acts = [...card.querySelectorAll<HTMLElement>("[data-row-act]")].filter(
    (a) => a === from || (!own?.contains(a) && a.getClientRects().length > 0),
  );
  const target = focusTarget(acts, from, card.querySelector<HTMLElement>("h2, [data-leave-focus]"));
  // After React has taken the row out.
  requestAnimationFrame(() => target?.focus());
}

/**
 * The row half of an act, for any Home card: hide the row (and move focus
 * off it), show it again, or show it with an error. `remove` and `setError`
 * are the card's own state setters.
 */
export function rowMover(
  id: string,
  remove: (id: string, gone: boolean) => void,
  setError: (id: string, message: string | null) => void,
  from: HTMLElement | null = null,
): DoneRow {
  return {
    hide() {
      moveFocusAfterLeave(from);
      setError(id, null);
      remove(id, true);
    },
    show() {
      remove(id, false);
    },
    fail(message) {
      remove(id, false);
      setError(id, message);
    },
    keep() {
      remove(id, true);
    },
  };
}

/**
 * The rows a card still hides once a new answer lands: only those the answer
 * still holds. A row the answer no longer holds is gone for real, and if it
 * comes back later it must show. Pure, so both cards share one rule.
 */
export function keepRemoved(removed: ReadonlySet<string>, held: Iterable<string>): ReadonlySet<string> {
  const ids = new Set(held);
  const kept = new Set([...removed].filter((id) => ids.has(id)));
  return kept.size === removed.size ? removed : kept;
}
