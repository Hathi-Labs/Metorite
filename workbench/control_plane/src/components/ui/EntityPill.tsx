"use client";

/**
 * EntityPill — a task, a project, a person, a status or a tag, named inline.
 *
 * Spec: `project-docs/specs/projects_ai_chat.md` §15 (WS-27bm S9). Owner
 * request, 2026-09-24: the chat's names should be pills "rather than just
 * text".
 *
 *     <EntityPill kind="task" number="#5" label="Notification engine"
 *                 href="/projects?task=…" dot={accent} statusName="To do" />
 *     <EntityPill kind="project" label="Projects/Tasks App" href="/projects?project=…" />
 *     <EntityPill kind="person" label="Vijay" email="vijay@x.io" />
 *
 * Built on `Badge`'s shape and tones (`BADGE_BASE`, `badgeTone`), so a pill
 * and a badge are one look. Three rules:
 *
 * 1. **An icon carries the kind.** A hue is never the only signal: a task
 *    wears ListChecks, a space Layers, a folder Folder, a project
 *    FolderKanban, a person their initials, an agent Bot, a tag Tag. A status
 *    is the shared `StatusChip`, dot and name.
 * 2. **Only an in-app path links**, and it is a real anchor (`next/link`):
 *    a plain click navigates in this tab, and a modified click opens a tab as
 *    a link does everywhere else. A pill with no `href` is a plain chip and
 *    does not click. The pill reads no router, so the kit of a custom screen
 *    can hold it (task 4883). There `next/link` is a plain `<a>`.
 * 3. **A long name truncates**, and the whole name is the tooltip.
 */

import Link from "next/link";
import { createContext, useContext } from "react";

import Icon from "@/components/Icon";
import { StatusChip } from "@/components/StatusChip";
import { PersonAvatar } from "@/components/room/Identity";
import { BADGE_BASE, BADGE_SHAPE, badgeTone } from "@/components/ui/Badge";
import { categoricalAccent } from "@/lib/categorical";
import { shouldIntercept } from "@/lib/controlLink";
import { isInAppPath } from "@/lib/inAppLink";
import type { StatusAccent } from "@/lib/statusAccent";

export type EntityKind =
  | "task"
  | "space"
  | "folder"
  | "project"
  | "subproject"
  | "person"
  | "agent"
  | "status"
  | "tag"
  | "unknown";

/** The icon each kind wears. Exported for its test. */
export const ENTITY_ICONS: Record<EntityKind, string | null> = {
  task: "ListChecks",
  space: "Layers",
  folder: "Folder",
  project: "FolderKanban",
  subproject: "FolderKanban",
  person: null, // the initials are the icon
  agent: "Bot",
  status: null, // StatusChip draws its dot
  tag: "Tag",
  unknown: null,
};

/** The word a screen reader hears for each kind. */
const KIND_WORD: Record<EntityKind, string> = {
  task: "task",
  space: "space",
  folder: "folder",
  project: "project",
  subproject: "subproject",
  person: "person",
  agent: "agent",
  status: "status",
  tag: "tag",
  unknown: "",
};

/**
 * The one rule of an in-app path. It lives in `src/lib/inAppLink.ts`, the
 * module of link rules, and the pill passes it on for its callers.
 */
export { isInAppPath };

/**
 * The accessible name of a pill that links. It carries the status too: the
 * name replaces the anchor's content for a screen reader, so the dot's
 * hidden words would be lost. Exported for its test.
 */
export function pillLinkName(
  kind: EntityKind,
  label: string,
  number?: string,
  statusName?: string,
  app = "Projects",
): string {
  const what = [KIND_WORD[kind], number, label].filter(Boolean).join(" ");
  return `Open ${what} in ${app}${statusName ? `, status ${statusName}` : ""}`;
}

export interface EntityPillProps {
  kind: EntityKind;
  label: string;
  /** A task's `#n`, drawn muted before the title. */
  number?: string;
  /** An in-app path. Anything else draws no link. */
  href?: string;
  /** A task's status: the dot beside the title. */
  dot?: StatusAccent;
  statusName?: string;
  /** A status pill's accent. */
  accent?: StatusAccent;
  /** A person's address: the seed of their initials, and the tooltip. */
  email?: string;
  /** Fill the column, not 16rem: a card's value column. */
  fit?: boolean;
  /** A `PANES` icon name that replaces the kind's icon (a citation chip). */
  icon?: string;
  /** The app the link opens, for the screen reader. Default "Projects". */
  app?: string;
}

/**
 * `px-1`, not Badge's `px-1.5` (S9 visual review). A pill sits inside running
 * text, so its padding reads as a space: "Hathi Labs , the task". The DOM
 * holds no space there (`markdownPills.test.ts`), and the plugin keeps the
 * punctuation after a pill on the same line as the pill.
 *
 * `text-[0.9em]`, not `text-xs` (visual re-check). A pill sits in running
 * text, so it sizes from that text, as inline code does in `MarkdownBody`
 * (`0.82em`). In rem it followed the density scale while the chat body,
 * sized in px, did not, so at compact density the pills shrank alone.
 */
const SHAPE = "px-1 py-px text-[0.9em] leading-snug align-middle font-normal glass:rounded-full glass:px-2";

/**
 * The widest a pill grows. In running text it stops at 16rem. With `fit` (a
 * confirmation card's value column) it fills its column and no more, so a
 * long title truncates at 390px wide too, with the whole title as the
 * tooltip (owner report, 2026-10-07: a cut landed inside the marks).
 */
function widthOf(fit: boolean | undefined): string {
  return fit ? "min-w-0 max-w-full" : "max-w-64";
}

/**
 * A linked pill's ink (S9 visual review). The label is foreground ink, so a
 * row of links does not turn the paragraph blue under a saturated accent.
 * The icon and the `#n` keep the primary colour, and with the tint they mark
 * the pill as a link. A hover makes the tint stronger and underlines the
 * label. Exported for its test.
 */
export const LINKED_TONE = "group bg-primary/10 text-foreground hover:bg-primary/20";
export const LINKED_ACCENT = "text-primary";
export const LINKED_LABEL = "group-hover:underline underline-offset-2";

function PillBody({
  kind,
  label,
  number,
  dot,
  statusName,
  email,
  linked = false,
  icon: ownIcon,
}: EntityPillProps & { linked?: boolean }) {
  const icon = ownIcon ?? ENTITY_ICONS[kind];
  return (
    <>
      {kind === "person" && (
        <PersonAvatar email={email || label} displayName={label} size={14} title="" />
      )}
      {icon && (
        <Icon name={icon} size={12} className={`shrink-0 ${linked ? LINKED_ACCENT : ""}`} aria-hidden />
      )}
      {number && (
        <span className={`shrink-0 ${linked ? LINKED_ACCENT : "text-muted-foreground"}`}>{number}</span>
      )}
      <span data-ux="member" className={`min-w-0 truncate ${linked ? LINKED_LABEL : ""}`}>{label}</span>
      {dot && (
        <>
          <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dot.dot}`} aria-hidden />
          {statusName && <span className="sr-only">, status {statusName}</span>}
        </>
      )}
    </>
  );
}

function tooltip({ kind, label, number, statusName, email }: EntityPillProps): string {
  const head = [number, label].filter(Boolean).join(" ");
  if (kind === "person" && email && email !== label) return `${label} · ${email}`;
  return statusName ? `${head} · ${statusName}` : head;
}

function toneOf(props: EntityPillProps, linked: boolean): string {
  if (props.kind === "tag") return `border ${categoricalAccent(props.label).chip}`;
  return linked ? LINKED_TONE : badgeTone("neutral");
}

/**
 * What a surface does just before a pill inside it navigates (review of PR
 * #1156). The phone's assistant is a full-screen sheet: a pill that pushes
 * the route opens the task UNDER the sheet, and the tap looks dead. So the
 * dock provides `closeAssistant` here on a phone, as its own file links do.
 * One provider for every pill in the sheet, never a handler per call site.
 * Absent: nothing runs first.
 */
export const PillNavigateContext = createContext<((href: string) => void) | null>(null);

/**
 * The linked pill. `next/link` navigates a plain click in this tab, and it
 * leaves a modified click to the browser. The anchor keeps what `ControlLink`
 * gave it: the `cc-link` focus ring, no drag, and a click that stops here, so
 * a row around the pill does not act too. It prefetches nothing: a long answer
 * holds many pills.
 */
function LinkedPill(props: EntityPillProps & { href: string }) {
  const before = useContext(PillNavigateContext);
  return (
    <Link
      href={props.href}
      prefetch={false}
      draggable={false}
      onClick={(event) => {
        event.stopPropagation();
        // Only a click that navigates this tab. A new tab leaves the surface as it is.
        if (shouldIntercept(event)) before?.(props.href);
      }}
      aria-label={pillLinkName(props.kind, props.label, props.number, props.statusName, props.app)}
      title={tooltip(props)}
      className={`cc-link ${BADGE_BASE} ${toneOf(props, true)} ${SHAPE} ${widthOf(props.fit)} no-underline`}
    >
      <PillBody {...props} linked />
    </Link>
  );
}

export default function EntityPill(props: EntityPillProps) {
  if (props.kind === "status" && props.accent) {
    return <StatusChip accent={props.accent} label={props.label} className="align-middle" />;
  }
  if (props.href && isInAppPath(props.href)) return <LinkedPill {...props} href={props.href} />;
  return (
    // `BADGE_SHAPE`, not `BADGE_BASE`: a chip that does not click must not
    // wear the hover layer that says it does.
    <span title={tooltip(props)} className={`${BADGE_SHAPE} ${toneOf(props, false)} ${SHAPE} ${widthOf(props.fit)}`}>
      <PillBody {...props} />
    </span>
  );
}
