"use client";

/**
 * Button — the shared action primitive.
 *
 * Replaces the class recipe that DESIGN_SYSTEM.md used to document as a string
 * to copy. That worked for colour and radius, which are tokens, but a design
 * system's *behaviour* has nowhere to live in a copied class list: Material's
 * hover is a translucent state layer, Fluent strokes even its solid buttons,
 * and Graphite upper-cases its labels. Those come from the control tokens and
 * need one component to apply them.
 *
 *     <Button onClick={save}>Save</Button>
 *     <Button variant="secondary" size="sm">Cancel</Button>
 *     <Button variant="destructive" icon="Trash2" loading={deleting}>Delete</Button>
 *     <Button variant="ghost" size="icon" icon="X" aria-label="Close" />
 *
 * The default variant and size reproduce the previous recipe exactly, so the
 * RapidTool theme is unchanged by adoption.
 */

import Link from "next/link";

import Icon from "@/components/Icon";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "destructive" | "text";

export type ButtonSize = "sm" | "md" | "lg" | "icon-xs" | "icon-sm" | "icon" | "none";

/**
 * Colour per variant. `cc-button-filled` adds the theme's stroke on solid
 * variants — no-op at 0px, a real border on Fluent.
 */
const VARIANTS: Record<ButtonVariant, string> = {
  primary: "cc-button-filled bg-primary text-primary-foreground hover:opacity-90",
  secondary:
    "border border-border text-muted-foreground hover:text-foreground hover:border-primary/30",
  ghost: "text-muted-foreground hover:bg-secondary hover:text-foreground",
  destructive: "bg-destructive/10 text-destructive hover:bg-destructive/20",
  /** Bare text action — no surface, no border. Common in dense toolbars. */
  text: "text-muted-foreground hover:text-foreground",
};

/**
 * How a control says it is ON. One vocabulary for the whole product.
 *
 * **Measured 2026-09-21: 32 hand-rolled toggles across 21 files, and no
 * primitive.** Three of them sit in Projects and are the whole remaining
 * balance of H-148 — a view-mode switch, a saved-view chip and an icon
 * chooser. All three had already converged on `bg-primary/10 text-primary`
 * by hand, and `FilterBar`'s own comment records the correction that got it
 * there: it used to be `bg-accent text-accent-foreground`, which resolves
 * to a different colour per theme, so the applied view read as "selected"
 * in one theme and "highlighted" in the next.
 *
 * So the vocabulary was already agreed and simply had nowhere to live. This
 * is where it lives.
 *
 * ⚠️ **`primary` and `destructive` get a ring, not a fill.** They are
 * already filled, so a selected fill would say nothing. A toggle whose off
 * state is a solid button is unusual, and the ring is there so it does not
 * silently render identically to its own off state.
 */
const SELECTED: Record<ButtonVariant, string> = {
  primary: "ring-2 ring-ring ring-offset-1 ring-offset-background",
  secondary: "border-primary/40 bg-primary/10 text-primary",
  ghost: "bg-primary/10 text-primary",
  destructive: "ring-2 ring-destructive/40",
  text: "text-primary",
};

/**
 * Should this control carry `aria-pressed`, and with what value?
 *
 * A pure function, and exported, because `vitest.config.ts` runs in the
 * `node` environment — there is no DOM to render and assert against, so a
 * decision that only exists inside JSX is a decision no test can reach.
 * This is the same reason `SelectButton.test.ts` gives for its own shape.
 *
 * The rule:
 *
 * - An explicit `aria-pressed` from the caller always wins.
 * - A control that declares its own `role` or `aria-checked` — a radio in a
 *   `radiogroup`, a `menuitemcheckbox` — gets nothing. `aria-pressed` on a
 *   radio is two conflicting answers to "what kind of control is this", and
 *   a screen reader announces the wrong one.
 * - Otherwise `selected` drives it, so the styling and the semantics cannot
 *   disagree. That they CAN disagree today is the defect: of the 32
 *   hand-rolled toggles measured on 2026-09-21, some set `aria-pressed` and
 *   styled nothing, others styled the state and told a screen reader
 *   nothing.
 */
export function pressedFor(a: {
  selected?: boolean;
  role?: string;
  ariaChecked?: boolean | "true" | "false" | "mixed";
  ariaPressed?: boolean | "true" | "false" | "mixed";
}): boolean | "true" | "false" | "mixed" | undefined {
  if (a.ariaPressed !== undefined) return a.ariaPressed;
  if (a.selected === undefined) return undefined;
  if (a.role !== undefined || a.ariaChecked !== undefined) return undefined;
  return a.selected;
}

/**
 * Geometry per size. Three icon sizes rather than one because the app
 * genuinely uses three; collapsing them would resize ~100 existing controls.
 */
const SIZES: Record<ButtonSize, string> = {
  sm: "gap-1 px-2.5 py-1.5 text-[12px]",
  md: "gap-1.5 px-3 py-1.5 text-xs",
  lg: "gap-1.5 px-3 sm:px-4 py-2 text-sm",
  "icon-xs": "p-1",
  "icon-sm": "p-1.5",
  icon: "p-2",
  /** Caller supplies its own padding, gap and text size. */
  none: "",
};

/**
 * The glass look (D143, `glass_look.md` GL-2). Every class here sits behind
 * `glass:`, so under classic it matches nothing and the button is unchanged.
 * The shape is Aroh's: a capsule, a fill and no border, a press dip, and a
 * 32 px height (40 px on a touch screen).
 *
 * ⚠️ The capsule is a custom property and not `glass:rounded-full`.
 * `.cc-button` in globals.css is unlayered and sets `border-radius` from
 * `--button-radius`, and unlayered CSS beats every Tailwind utility. The
 * property is the one input that rule reads, so `glass:[--button-radius]`
 * wins with no change to the stylesheet.
 */
// GL-6: a label never wraps. The narrow Calendar rail broke "New reminder"
// onto two lines. The text size now comes from the size, so a toolbar button
// reads smaller than a form button.
const GLASS_BASE = "glass:glass-press glass:font-medium glass:whitespace-nowrap";
const GLASS_CAPSULE = "glass:[--button-radius:9999px]";
/**
 * A disabled primary keeps its dim look under the pointer: the hover rules
 * are emitted after `disabled:opacity-50` with the same specificity, so they
 * must exclude a disabled button themselves (GL-2 review).
 */
// Task 4788: the hover darkens the FILL only. A filter or an opacity also dims
// the ink, and white ink then drops under 4.5 : 1.
const GLASS_PRIMARY_HOVER = "glass:not-disabled:hover:opacity-100 glass:not-disabled:hover:bg-primary-hover";
/** A filled glass variant swaps its fill on `selected`, so each state has its own set. */
const GLASS_VARIANTS: Record<ButtonVariant, string> = {
  primary: GLASS_PRIMARY_HOVER,
  secondary:
    "glass:border-transparent glass:bg-secondary glass:text-foreground glass:hover:border-transparent glass:hover:bg-muted glass:hover:text-foreground",
  ghost: "",
  destructive: "glass:hover:bg-destructive/15",
  text: "",
};
const GLASS_SELECTED: Record<ButtonVariant, string> = {
  primary: GLASS_PRIMARY_HOVER,
  secondary:
    "glass:border-transparent glass:bg-primary/12 glass:text-primary glass:hover:border-transparent glass:hover:bg-primary/16",
  ghost: "",
  destructive: "glass:hover:bg-destructive/15",
  text: "",
};
/**
 * GL-6, the toolbar size. `sm` is 28 px with a 13 px face and sits in a
 * toolbar row beside `Input sm` and `SelectButton`, which are 28 px too.
 * `md` and `lg` are 32 px with a 14 px face. A touch screen gets 40 px.
 */
const GLASS_SIZES: Record<ButtonSize, string> = {
  sm: "glass:h-7 glass:px-3 glass:py-0 glass:text-footnote glass:pointer-coarse:h-10",
  md: "glass:h-8 glass:px-3.5 glass:py-0 glass:text-label glass:pointer-coarse:h-10",
  lg: "glass:h-8 glass:px-3.5 glass:py-0 glass:text-label glass:pointer-coarse:h-10 glass:pointer-coarse:px-4",
  "icon-xs": "glass:h-7 glass:w-7 glass:p-0 glass:pointer-coarse:h-10 glass:pointer-coarse:w-10",
  "icon-sm": "glass:h-7 glass:w-7 glass:p-0 glass:pointer-coarse:h-10 glass:pointer-coarse:w-10",
  icon: "glass:h-8 glass:w-8 glass:p-0 glass:pointer-coarse:h-10 glass:pointer-coarse:w-10",
  /** Caller supplies its own box. */
  none: "",
};

/**
 * The glass classes of one button. A bare text action keeps its size. A
 * `size="none"` button keeps its whole box, as the size's contract says: the
 * caller supplies padding, gap, text size and shape, often for a card or a
 * multi-line row, so glass adds only the press (GL-2 review).
 */
export function glassButtonClasses(a: { variant: ButtonVariant; size: ButtonSize; selected?: boolean; radius?: "theme" | "keep" }): string {
  if (a.size === "none") return "glass:glass-press";
  const parts = [GLASS_BASE];
  if (a.radius !== "keep" && a.variant !== "text") parts.push(GLASS_CAPSULE);
  parts.push(a.selected ? GLASS_SELECTED[a.variant] : GLASS_VARIANTS[a.variant]);
  if (a.variant !== "text") parts.push(GLASS_SIZES[a.size]);
  else parts.push("glass:text-subhead");
  return parts.filter(Boolean).join(" ");
}

/** Display and alignment a normal button wants. */
const LAYOUT_DEFAULT = "inline-flex items-center justify-center";

export type ButtonProps = Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "className"> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Lucide icon name rendered before the label; follows the active pack. */
  icon?: string;
  /**
   * Swaps the icon for a spinner and disables the button. Kept as a prop
   * rather than left to call sites because "disabled while pending" is the
   * part everyone forgets, and a double-submit is a real bug.
   */
  loading?: boolean;
  /**
   * Whether the button takes the theme's button radius.
   *
   * `keep` omits it so an explicit `rounded-*` in `className` wins — for
   * controls that predate the primitive and use a radius unrelated to the
   * theme token. Adopting the primitive should give them the theme's label
   * treatment, state layer and focus ring WITHOUT resizing their corners.
   * Prefer `theme` for anything new.
   */
  radius?: "theme" | "keep";
  /**
   * Display and alignment classes, REPLACING the default.
   *
   * A prop rather than something `className` can override, because Tailwind
   * cannot: `justify-center` and `justify-start` have equal specificity, so
   * which applies depends on their order in the generated stylesheet, not the
   * class attribute. An empty string is meaningful too — a bare `<button>` is
   * `inline-block`, and forcing `inline-flex` on one moves its content.
   */
  layout?: string;
  /**
   * This control is ON — a view mode, a filter chip, a chooser cell.
   *
   * ⚠️ **It sets the STYLING and the SEMANTICS together, and that coupling
   * is the point.** Measured across the 32 hand-rolled toggles: some set
   * `aria-pressed` and styled nothing, others styled the state and told a
   * screen reader nothing. Two halves of one fact, drifting apart. Passing
   * one prop makes that impossible.
   *
   * 📌 A caller that supplies its own `role` or `aria-checked` — a radio in
   * a `radiogroup`, say — keeps them. `aria-pressed` on a radio would be
   * two conflicting answers to "what kind of control is this".
   */
  selected?: boolean;
  /** The button element, for a caller that gives the focus back to it. */
  ref?: React.Ref<HTMLButtonElement>;
  /**
   * Draw the control as a LINK: a Next `<Link href>` with the same classes,
   * so a link act wears the variant, the state layer and the house focus
   * ring of `.cc-control`. A link that goes somewhere is a link, never a
   * button with a click handler (My Day's feed acts, MD-1b). A disabled or
   * loading control has nowhere to go, so it draws as the disabled button.
   */
  href?: string;
  /**
   * Only with `href`: where the link opens. A link that leaves the app sets
   * `target="_blank"` with `rel="noopener noreferrer"`. A button ignores both.
   */
  target?: React.HTMLAttributeAnchorTarget;
  rel?: string;
  /**
   * Only with `href`: the link downloads the file under this name (a plain
   * `<a download>`). A button ignores it. KIT-4b uses it for the kit zip.
   */
  download?: string;
  /** Extra classes for layout only — never for colour, radius or weight. */
  className?: string;
  children?: React.ReactNode;
};

/** The attributes that belong to a `<button>` and never to an `<a>`. */
const BUTTON_ONLY = [
  "type",
  "form",
  "formAction",
  "formEncType",
  "formMethod",
  "formNoValidate",
  "formTarget",
  "name",
  "value",
] as const;

/** The attributes that belong to a link and never to a `<button>`. */
const LINK_ONLY = ["target", "rel", "download"] as const;

function anchorAttributes(rest: Record<string, unknown>): React.AnchorHTMLAttributes<HTMLAnchorElement> {
  const out = { ...rest };
  for (const key of BUTTON_ONLY) delete out[key];
  return out as React.AnchorHTMLAttributes<HTMLAnchorElement>;
}

export default function Button({
  variant = "primary",
  size = "md",
  icon,
  loading = false,
  radius = "theme",
  layout = LAYOUT_DEFAULT,
  disabled,
  selected,
  href,
  className = "",
  children,
  ...rest
}: ButtonProps) {
  const iconSize = size === "lg" ? 15 : 14;
  const pressed = pressedFor({
    selected,
    role: rest.role,
    ariaChecked: rest["aria-checked"],
    ariaPressed: rest["aria-pressed"],
  });
  const classes = `cc-control ${radius === "theme" ? "cc-button" : ""} ${layout} disabled:cursor-not-allowed disabled:opacity-50 ${VARIANTS[variant]} ${selected ? SELECTED[variant] : ""} ${SIZES[size]} ${glassButtonClasses({ variant, size, selected, radius })} ${className}`;
  // `data-variant` is the one stable mark of the variant in the DOM. The UX
  // lint counts `data-variant="primary"` for rule U7 (one primary in a view).
  // The class list is not stable: it changes with the look. Task 5593.
  const content = (
    <>
      {loading ? (
        <Icon name="Loader2" size={iconSize} className="animate-spin" />
      ) : icon ? (
        <Icon name={icon} size={iconSize} />
      ) : null}
      {children}
    </>
  );
  if (href !== undefined && !disabled && !loading) {
    // A download is a plain <a>. A Next <Link> prefetches its address, so it would fetch the
    // file each time the page opens (ONE-6, the Studio app kit and the agent kit of KIT-4b).
    // So is an address of the API: it is a file and no page (FILES-4a, the PDF of a team chat).
    if (rest.download !== undefined || href.startsWith("/api/")) {
      return (
        <a {...anchorAttributes(rest)} href={href} className={classes} data-variant={variant}>
          {content}
        </a>
      );
    }
    return (
      <Link {...anchorAttributes(rest)} href={href} className={classes} data-variant={variant}>
        {content}
      </Link>
    );
  }
  const buttonRest: Record<string, unknown> = { ...rest };
  for (const key of LINK_ONLY) delete buttonRest[key];
  return (
    <button {...(buttonRest as React.ButtonHTMLAttributes<HTMLButtonElement>)} aria-pressed={pressed} disabled={disabled || loading} className={classes} data-variant={variant}>
      {content}
    </button>
  );
}
