"use client";

/**
 * The chip row and avatar stack a task card draws (WS-27s).
 *
 * The one place a `MetaTone` becomes a colour. `lib/taskCard.ts` decides WHICH
 * chips a task earns and what each one means; this decides what that looks
 * like, in tokens, so `DESIGN_SYSTEM.md`'s "never write a colour" rule has
 * exactly one file to hold rather than one per surface.
 *
 * Prop-driven and store-free on purpose: `/tasks` reads a Zustand store and
 * `/projects` reads a REST list, and a shared component that knew about either
 * would be shared in name only.
 */

import Icon from "@/components/Icon";
import { accentForHue } from "@/lib/statusAccent";
import {
  CRUMB_GLYPH,
  type MetaChip,
  type MetaTone,
  type ParentFact,
  type PillRank,
  avatarStack,
  initials,
  parentCrumb,
} from "@/lib/taskCard";

const TONE: Record<MetaTone, string> = {
  muted: "text-muted-foreground",
  // Weight as well as colour: the chip already carries a different icon, and
  // three signals is what makes "this is late" survive a colour-blind reader
  // and a low-contrast monitor.
  danger: "font-medium text-destructive",
  accent: "text-primary",
  // The step below `danger`. No extra weight — "High" and "Urgent" must not
  // both shout, or neither does.
  warning: "text-warning",
  // The green of a done lane. Only the merged pull request chip is drawn in it
  // (WS-55 EA-13d), and its words say "Merged", so the colour is never alone.
  success: "text-success",
};

/**
 * A RANKED pill — the priority level (`MetaChip.rank`), in tokens only.
 *
 * Each tone has a `strong` and a `soft` step: the strong step has a denser
 * fill, a denser border and more weight. `faint` is the bottom of the scale,
 * a dashed outline with no fill. So all seven levels look different, and the
 * order reads from fill and hue together. The glyph and the label are the
 * third and fourth signals, for a reader who cannot see the hue.
 *
 * `accent` is here only because `MetaTone` has it. No level uses it: a level
 * is not a selection, and the member's accent must not repaint a priority.
 */
const RANKED: Record<MetaTone, Record<PillRank, string>> = {
  danger: {
    strong: "border-destructive/60 bg-destructive/15 font-semibold text-destructive",
    soft: "border-destructive/30 bg-destructive/5 font-medium text-destructive",
    faint: "border-dashed border-destructive/40 text-destructive",
  },
  warning: {
    strong: "border-warning/60 bg-warning/15 font-semibold text-warning",
    soft: "border-warning/30 bg-warning/5 font-medium text-warning",
    faint: "border-dashed border-warning/40 text-warning",
  },
  muted: {
    strong: "border-border bg-secondary font-medium text-foreground",
    soft: "border-border text-muted-foreground",
    faint: "border-dashed border-border text-muted-foreground",
  },
  accent: {
    strong: "border-primary/60 bg-primary/15 font-semibold text-primary",
    soft: "border-primary/30 bg-primary/5 font-medium text-primary",
    faint: "border-dashed border-primary/40 text-primary",
  },
  // No level uses `success` either. It is here because `MetaTone` has it.
  success: {
    strong: "border-success/60 bg-success/15 font-semibold text-success",
    soft: "border-success/30 bg-success/5 font-medium text-success",
    faint: "border-dashed border-success/40 text-success",
  },
};

/** The one class string for a chip: identity pill, ranked pill, or text. */
function chipClass(chip: MetaChip): string {
  if (chip.hue) {
    // `max-w-[12ch]` is a SIZE, not a colour — rule 3 forbids arbitrary
    // colour classes, and a tag named after a customer would otherwise push
    // the whole row off a 288px card.
    return `inline-flex max-w-[12ch] items-center gap-1 truncate rounded-md px-1.5 py-0.5 text-[10px] glass:rounded-full glass:px-2 glass:text-caption ${
      accentForHue(chip.hue).chip
    }`;
  }
  if (chip.rank) {
    return `inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] glass:border-transparent glass:px-2 glass:text-caption ${
      RANKED[chip.tone][chip.rank]
    }`;
  }
  return `inline-flex items-center gap-1 text-[10px] glass:text-caption ${TONE[chip.tone]}`;
}

/**
 * THE priority chip, in both apps (D78). `PriorityBadge` in My Tasks and the
 * Projects card, list and table all draw a level through this, from
 * `priorityChip(cell)`. `showLabel={false}` keeps only the glyph, for a view
 * already grouped by level. Fence: `sharedTaskUi.test.ts`.
 */
export function PriorityChip({
  chip,
  showLabel = true,
}: {
  chip: MetaChip;
  showLabel?: boolean;
}) {
  return (
    <span title={chip.title} className={chipClass(chip)}>
      {chip.icon ? (
        <Icon name={chip.icon} className="h-3 w-3 shrink-0" aria-hidden />
      ) : null}
      {showLabel ? chip.label : <span className="sr-only">{chip.label}</span>}
    </span>
  );
}

/**
 * A chip with an address: the pull request chip (WS-55 EA-13d). It opens in a
 * new tab, and it keeps the card from reading the click as "open the task".
 *
 * ⚠️ The card is `draggable`, and `TaskCardShell` calls `preventDefault()` on
 * Enter and Space from any descendant, which cancels the click that the
 * browser would make. So the link stops the pointer, the keyboard and the
 * drag, as `TaskCardActions` does for its buttons, and it does NOT
 * `preventDefault`, so its own default action still runs.
 */
function ChipLink({ chip }: { chip: MetaChip }) {
  return (
    <a
      href={chip.href}
      target="_blank"
      rel="noopener noreferrer"
      title={chip.title}
      draggable={false}
      data-pr-chip=""
      className={`${chipClass(chip)} max-w-full hover:underline`}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
      onKeyDown={(event) => event.stopPropagation()}
      onDragStart={(event) => {
        event.preventDefault();
        event.stopPropagation();
      }}
    >
      {chip.icon ? (
        <Icon name={chip.icon} className="h-3 w-3 shrink-0" aria-hidden />
      ) : null}
      <span className="truncate">{chip.label}</span>
    </a>
  );
}

/**
 * The wrapping row of chips. Renders nothing at all when there are none.
 *
 * **Two shapes, one row.** A chip with a `hue` is an identity — a tag — and
 * draws as a filled pill in the hue the registry stored, byte-identical to the
 * chip the tag picker and the tag manager draw (`accentForHue(hue).chip` IS
 * `tags.chipClass(color)`). A chip without one is a measurement and stays
 * tinted text. Mixing the two is the /tasks card's existing grammar (a context
 * pill beside plain meta), not a new one. A chip with a `rank` is the third
 * shape, the priority level, drawn exactly as `PriorityChip` draws it.
 */
export function TaskMeta({
  chips,
  className = "",
}: {
  chips: MetaChip[];
  className?: string;
}) {
  if (chips.length === 0) return null;
  return (
    <span className={`flex flex-wrap items-center gap-x-2 gap-y-1 ${className}`}>
      {chips.map((chip) =>
        chip.href ? (
          <ChipLink key={chip.key} chip={chip} />
        ) : (
          <span key={chip.key} title={chip.title} className={chipClass(chip)}>
            {chip.icon ? (
              <Icon name={chip.icon} className="h-3 w-3 shrink-0" aria-hidden />
            ) : null}
            {chip.label}
          </span>
        )
      )}
    </span>
  );
}

/**
 * THE "↳ Parent" line (D-PM-38, decision 5), in both apps and every flat
 * view. `parentCrumb` decides the words. This draws them, in the muted tone,
 * with the CornerDownRight icon in place of the "↳" glyph.
 *
 * Not a chip, and not in `shown_fields`: a member cannot hide it, for the
 * reason they cannot hide the Archived badge. Without it a subtask on a board
 * reads as a top-level task. Renders nothing for a task with no parent.
 *
 * Fence: `sharedTaskUi.test.ts` — a file under `app/` that draws the icon
 * next to a parent title itself is a second copy of this.
 */
export function ParentCrumb({
  parent,
  className = "",
}: {
  parent?: ParentFact | null;
  className?: string;
}) {
  const crumb = parentCrumb(parent);
  if (!crumb) return null;
  const text = crumb.label.startsWith(CRUMB_GLYPH)
    ? crumb.label.slice(CRUMB_GLYPH.length)
    : crumb.label;
  return (
    <span
      title={crumb.title}
      className={`flex min-w-0 items-center gap-1 text-[10px] text-muted-foreground ${className}`}
    >
      <Icon name="CornerDownRight" className="h-3 w-3 shrink-0" aria-hidden />
      <span data-ux={parent?.hidden ? undefined : "member"} className="truncate">{text}</span>
    </span>
  );
}

/**
 * THE nested-row mark (D-PM-38, decision 5): the CornerDownRight icon a
 * subtask row carries under its parent, in a view that nests. The indent is
 * the caller's, because a table cell and a list cell pad differently. The
 * icon is this one, so a nested row reads the same on every canvas.
 *
 * Renders nothing at depth 0. Fence: `sharedTaskUi.test.ts`.
 */
export function NestedRowMark({
  depth,
  className = "",
}: {
  depth: number;
  className?: string;
}) {
  if (depth <= 0) return null;
  return (
    <Icon
      name="CornerDownRight"
      className={`h-3 w-3 shrink-0 text-muted-foreground ${className}`}
      aria-hidden
    />
  );
}

/**
 * Overlapping initials, with a "+N" for whoever did not fit.
 *
 * The full list rides in `title` rather than being dropped: a shared task is
 * the case where knowing the fourth name actually matters, and hovering is
 * cheaper than opening the task to find out.
 */
export function AvatarStack({
  people,
  max = 3,
  label = (who) => who,
  className = "",
}: {
  people?: readonly string[] | null;
  max?: number;
  /**
   * How an identifier reads to a human. Projects hands over email addresses
   * and `agent:` handles; Tasks hands over display names, for which the
   * default identity is already right.
   */
  label?: (who: string) => string;
  className?: string;
}) {
  const { shown, extra } = avatarStack(people, max);
  if (shown.length === 0 && extra === 0) return null;
  return (
    <span
      className={`inline-flex items-center ${className}`}
      title={(people ?? []).join(", ")}
    >
      {shown.map((person) => (
        <span
          key={person}
          className="-ml-1 flex h-4 w-4 items-center justify-center rounded-full bg-primary/15 text-[8px] font-bold text-primary ring-1 ring-card first:ml-0"
        >
          {initials(label(person))}
        </span>
      ))}
      {extra > 0 ? (
        <span className="-ml-1 flex h-4 items-center justify-center rounded-full bg-secondary px-1 text-[8px] font-bold text-muted-foreground ring-1 ring-card">
          +{extra}
        </span>
      ) : null}
    </span>
  );
}
