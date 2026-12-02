"use client";

/**
 * The view switcher — which canvas you look at a set of tasks through.
 *
 * Promoted from `app/projects/page.tsx` on 2026-09-24 so My Tasks draws its
 * List / Board switch with the same control. My Tasks had a hand-rolled
 * segmented pair with a solid `bg-primary` active fill. Projects had ghost
 * `Button`s with `selected`. Two looks for one decision.
 *
 * Ghost `Button`s with `selected`, so the ON one wears the house pair
 * (`bg-primary/10 text-primary`) and sets `aria-pressed` with it
 * (`DESIGN_SYSTEM.md` §3, "A control that is ON").
 *
 * Deliberately NOT the shared `<Tabs>`: that is a page-level bar carrying its
 * own padding and bottom border, and this sits inside a header row.
 *
 * `layout="sheet"` is the phone drawer's column of larger rows.
 *
 * Fence: `ModeSwitch.test.ts`, and `sharedTaskUi.test.ts` (one declaration,
 * both apps reach it).
 */

import Button from "@/components/ui/Button";

export interface ModeOption<Id extends string> {
  id: Id;
  /** An `<Icon>` NAME. */
  icon: string;
  /** Shown text. Defaults to the id, with its first letter capitalised. */
  label?: string;
  /** The tooltip. Defaults to none. An icon-only tab needs one. */
  title?: string;
}

/**
 * "board" → "Board". In JS, not a `capitalize` class: `.cc-control` sets the
 * label's text transform from a token, which beats a utility class, so the
 * class drew "board" (measured 2026-09-24, light mode, both apps).
 */
function sentenceCase(id: string): string {
  return id.charAt(0).toUpperCase() + id.slice(1);
}

export function ModeSwitch<Id extends string>({
  modes,
  mode,
  onPick,
  layout = "toolbar",
  label = "View mode",
  iconOnly = false,
  labelClass,
  buttonClass,
}: {
  modes: readonly ModeOption<Id>[];
  /**
   * The mode on screen. `null` selects none: a lens that takes the place of
   * the canvas (Projects' Needs attention) is not one of these modes.
   */
  mode: Id | null;
  onPick: (next: Id) => void;
  layout?: "toolbar" | "sheet";
  /** The group's accessible name. */
  label?: string;
  /**
   * OP-12: draw the icon alone, in a toolbar. The button keeps the label as its
   * accessible name and the option's `title` as its tooltip.
   */
  iconOnly?: boolean;
  /**
   * Classes for the words of each option, so a caller can hide them by the
   * width of its own box. Use a class that keeps them for a screen reader.
   */
  labelClass?: string;
  /** Layout classes for each button, such as a narrower padding in a tight toolbar. Never a colour. */
  buttonClass?: string;
}) {
  const sheet = layout === "sheet";
  return (
    <div
      className={sheet ? "flex flex-col gap-0.5" : "flex shrink-0 items-center gap-1"}
      role="group"
      aria-label={label}
    >
      {modes.map((entry) => (
        <Button
          key={entry.id}
          variant="ghost"
          size={sheet ? "lg" : iconOnly ? "icon-sm" : "sm"}
          title={entry.title}
          aria-label={iconOnly && !sheet ? (entry.label ?? sentenceCase(entry.id)) : undefined}
          selected={mode === entry.id}
          icon={entry.icon}
          // The phone drawer's rows read from the left edge, like every other
          // menu in the drawer (the Spaces tree, the Menu). Button centres its
          // content by default, which suits a toolbar and not a list.
          layout={sheet ? "flex w-full items-center justify-start gap-2.5" : undefined}
          className={buttonClass}
          onClick={() => onPick(entry.id)}
        >
          {iconOnly && !sheet ? null : labelClass ? (
            <span className={labelClass}>{entry.label ?? sentenceCase(entry.id)}</span>
          ) : (
            (entry.label ?? sentenceCase(entry.id))
          )}
        </Button>
      ))}
    </div>
  );
}

export default ModeSwitch;
