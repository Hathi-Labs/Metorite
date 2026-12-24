"use client";

/**
 * The frame of a generative-UI template: its title row, its body, its icon and
 * its glass classes. `genUITemplates.tsx` and `DataGrid.tsx` draw through it.
 * It moved here from `genUITemplates.tsx` (task 4883), so the Table of a custom
 * screen can draw a grid without the chat.
 *
 * ⚠️ This file imports no chat renderer, no router and nothing that fetches.
 * The kit of a custom screen holds it, and its frame has neither. Fence:
 * `lib/studio/studioKitClosure.test.ts`.
 */

import { createElement } from "react";

import Icon from "@/components/Icon";
import {
  CollapsibleCardBody,
  CollapsibleCardHeader,
  useCardFold,
} from "@/components/ui/Collapsible";
import { plainTitle } from "@/lib/fencedText";
import { resolveIcon } from "@/lib/icons";
import { TYPE } from "@/lib/typeScale";

/**
 * The glass card language for a template (GL-10a, `glass_look.md` GL-4),
 * copied from ConfirmationCard and ToolCardShell: a 22 px surface with a
 * hairline and no border, and a solid icon tile for the title's icon
 * (the card-tile utility of globals.css). A template draws its frame as an inline style, which
 * beats a class, so each glass utility carries `!`. Under classic the
 * variant matches nothing and the markup is what it was
 * (`glassCards.test.ts`).
 *
 * Never the chrome or menu material here: a card holds non-portalled `fixed` children.
 */
export const G_FRAME = "glass:glass-card-tile glass:rounded-[16px]! glass:border-transparent! glass:glass-raised! glass:p-4!";
/** The frame of a card that waits on the member: the raised card with a
 *  hairline in the tint. A wash of the tint read as navy on the dark page. */
export const G_FRAME_ASK = "glass:glass-card-tile glass:rounded-[16px]! glass:border-primary/35! glass:glass-raised! glass:p-4!";
/** A frame whose children bring their own padding (a table, a comparison). */
export const G_FRAME_FLUSH = "glass:glass-card-tile glass:rounded-[16px]! glass:border-transparent! glass:glass-raised!";
/** A card drawn INSIDE another card (a table in a report). The parent is the
 *  raised surface, so the inner one keeps a visible hairline and no second
 *  raise. A transparent border here drew only the corners (task 1651). */
export const G_NESTED = "glass:glass-card-tile glass:rounded-[12px]! glass:border-border! glass:p-3!";
/** An inner group: a rounded block on the card, with no border. */
export const G_BLOCK = "glass:rounded-[10px]! glass:border-transparent! glass:bg-secondary!";
/** A field of a form: a rounded fill with no border. */
export const G_FIELD = "glass:rounded-[10px]! glass:border-transparent! glass:bg-field!";
/** The solid tile's colour, one per kind of card. */
export const T_BLUE = "glass:[--tile:var(--system-blue)]";
export const T_TEAL = "glass:[--tile:var(--system-teal)]";
export const T_GREEN = "glass:[--tile:var(--system-green)]";
export const T_ORANGE = "glass:[--tile:var(--system-orange)]";
export const T_INDIGO = "glass:[--tile:var(--system-indigo)]";
export const T_PURPLE = "glass:[--tile:var(--system-purple)]";
export const T_PINK = "glass:[--tile:var(--system-pink)]";

/** Small inline Lucide icon for templates (optional `icon` fields). */
export function TIcon({ name, size = 16, color, className }: { name?: unknown; size?: number; color?: string; className?: string }) {
  if (!name || typeof name !== "string") return null;
  // createElement (not <Icon/>) so the resolved component isn't flagged as
  // declared-during-render (react-hooks/static-components).
  return createElement(resolveIcon(name), {
    size, strokeWidth: 1.75, color: color ?? "currentColor", "aria-hidden": true,
    ...(className ? { className } : {}),
  });
}

export const str = (v: unknown, f = ""): string =>
  typeof v === "string" ? v : v == null ? f : String(v);
export const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

export const CELL: React.CSSProperties = { fontSize: TYPE.xs, color: "var(--foreground)" };
export const MUTED: React.CSSProperties = { fontSize: TYPE.caption, color: "var(--muted-foreground)" };
/** The frame of a chat template: the radius and the padding of the
 *  generative-UI `card` (`rounded-lg p-3`), so the two read as one kind. */
export const CARD_BOX: React.CSSProperties = {
  borderRadius: "var(--radius)", border: "1px solid var(--border)", background: "var(--card)", padding: 12,
};

/**
 * A template's title row. Inside a folding chat card it is the card's one
 * header and toggle (`CollapsibleCardHeader`, with the template's icon in
 * the icon slot). Anywhere else (the side panel, a nested table) it draws
 * the row the template always drew. With no title, a chat card still gets
 * the toggle while it folds, and draws nothing while it is open.
 */
/** The title row of a template. A Studio card list (STU-LOOK-2c) draws it too, so it matches its table. */
export function TemplateHead({ icon, title, href = null, words, aside, end, actions, foldOnly = false, gap = 8 }: {
  icon: string;
  /** The title's words, or null for a template with no title. */
  title: string | null;
  /** Where the title links to, in the app. */
  href?: string | null;
  /**
   * What draws in the place of the plain title outside a fold. A template whose
   * title is generative-UI text passes its own `<GenUiText>` here, so this file
   * imports no chat renderer (task 4883).
   */
  words?: React.ReactNode;
  /** Plain words after the title. Never a link or a control. */
  aside?: string;
  /** A mark at the row's end, such as a status badge. It draws BESIDE the
   *  toggle, never inside it, and it is never a control. */
  end?: React.ReactNode;
  /** The card's own controls, such as "Open" and "PDF". They draw BESIDE the
   *  toggle, never inside it, as the Email cards' `CardHead` draws them. The
   *  title gives way first: it cuts to one line, with its words as a tip. */
  actions?: React.ReactNode;
  /** Draw only inside a chat card. A template whose own body names it (the
   *  weather card's place) draws no title row anywhere else. */
  foldOnly?: boolean;
  gap?: number;
}) {
  const fold = useCardFold();
  if (fold) {
    // ⚠️ The header is the fold's trigger, a `<button>`. A link inside it
    // was invalid HTML, and one click followed the link AND folded the card
    // (review of #945, P2). So the title is plain words, and the link is
    // its own control beside the header, as `ToolCardShell` puts its X.
    return (
      <div className="flex min-w-0 items-center gap-1.5">
        <div className="min-w-0 flex-1">
          <CollapsibleCardHeader
            lead={<TIcon name={icon} size={14} color="var(--primary)" className="glass:stroke-current" />}
            title={title === null ? undefined : plainTitle(title)}
            quiet={title === null}
            aside={aside}
            className="text-sm"
            titleClassName="font-semibold text-foreground glass:text-subhead"
          />
        </div>
        {end != null && <div data-template-end="" className="flex shrink-0 items-center">{end}</div>}
        {actions != null && <div data-template-actions="" className="flex shrink-0 items-center gap-1">{actions}</div>}
        {href && (
          <a href={href} data-template-open="" aria-label={`Open ${title === null ? "it" : plainTitle(title)}`}
            title="Open" className="cc-control flex shrink-0 rounded p-1 text-muted-foreground hover:text-foreground">
            <Icon name="ExternalLink" size={13} />
          </a>
        )}
      </div>
    );
  }
  if (title === null || foldOnly) return null;
  return (
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: gap }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
        <TIcon name={icon} size={15} color="var(--primary)" />
        <span title={actions != null ? plainTitle(title) : undefined} style={{ fontSize: TYPE.sm, fontWeight: 600, color: "var(--foreground)",
          ...(actions != null ? { minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" as const } : {}) }}>
          <TitleLink href={href}>{words ?? title}</TitleLink>
        </span>
      </div>
      {(aside != null || end != null || actions != null) && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
          {aside != null && <span style={MUTED}>{aside}</span>}
          {end}
          {actions != null && <div data-template-actions="" className="flex items-center gap-1">{actions}</div>}
        </div>
      )}
    </div>
  );
}

/** The part of a template under its title: the fold's body in a chat card. */
export function TemplateBody({ children }: { children: React.ReactNode }) {
  const fold = useCardFold();
  if (!fold) return <>{children}</>;
  return <CollapsibleCardBody className="pt-2">{children}</CollapsibleCardBody>;
}

/** The app link for a row that carries a task id, or null. Exported for its test. */
export function taskHref(id: unknown, base = "/projects?task="): string | null {
  const s = str(id);
  return /^[0-9a-f-]{36}$/i.test(s) ? `${base}${encodeURIComponent(s)}` : null;
}

export function TitleLink({ href, children }: { href: string | null; children: React.ReactNode }) {
  return href
    ? <a href={href} style={{ color: "var(--foreground)", textDecoration: "none" }}>{children}</a>
    : <>{children}</>;
}
