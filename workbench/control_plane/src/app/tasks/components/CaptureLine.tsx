"use client";

/**
 * The capture line (WS-64 PF-3, `one_projects_app.md` §9f.6).
 *
 * One line under a capture box: "Goes to Website redesign · You · Tomorrow".
 * Each part is a button that opens its own picker. A weak guess reads "Goes to
 * To sort", with up to two projects to press. Each capture box draws THIS, so
 * the boxes cannot differ. `useCaptureLine.ts` holds the state, and
 * `captureLine.ts` holds the rules.
 *
 * On a phone the parts wrap, each one is 44 px high, and the key hints do not
 * show (item 12).
 */
import { useEffect, useRef, useState, type ReactNode } from "react";

import { projectsApi } from "@/app/projects/lib/api";
import AnchoredPanel, { type PanelLayer } from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { waitedSearch } from "@/components/ui/SearchPicker";
import { domClickWalk, shouldDismiss } from "@/lib/outsideClick";

import { type LinePerson, dayChoices, dayLabel, typedDay } from "../lib/captureLine";
import { type CaptureLineControl, type LinePart, linePeople } from "../lib/useCaptureLine";
import type { CaptureDestination } from "../lib/quickAdd";
import { useTaskStore } from "../lib/taskStore";
import { VIEW_TITLES } from "../lib/viewTitles";
import { WherePicker } from "./WherePicker";

export const PART = "min-w-0 max-w-full max-sm:min-h-11";

/** One part of the line: the button, and the picker that hangs from it. */
export function Part({
  control, part, icon, label, name, layer, onClosed, width = "w-56", variant = "ghost", children,
}: {
  control: CaptureLineControl;
  part: LinePart;
  icon: string;
  label: string;
  /** What the part sets, for a screen reader. */
  name: string;
  layer: PanelLayer;
  onClosed: () => void;
  width?: string;
  variant?: "ghost" | "secondary";
  children: ReactNode;
}) {
  const [anchor, setAnchor] = useState<HTMLSpanElement | null>(null);
  const open = control.open === part;
  const setOpen = control.setOpen;
  useEffect(() => {
    if (!open || !anchor) return;
    const onDown = (e: PointerEvent) => {
      if (shouldDismiss(e.target as Element | null, domClickWalk(anchor))) setOpen(null);
    };
    window.addEventListener("pointerdown", onDown);
    return () => window.removeEventListener("pointerdown", onDown);
  });
  return (
    <span ref={setAnchor} className="inline-flex min-w-0">
      <Button
        type="button"
        variant={variant}
        size="sm"
        icon={icon}
        className={PART}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`${name}: ${label}. Change it`}
        onClick={() => setOpen(open ? null : part)}
      >
        <span className="truncate">{label}</span>
      </Button>
      <AnchoredPanel
        anchor={anchor}
        open={open}
        maxHeight={420}
        layer={layer}
        className={`${width} max-w-[calc(100vw-2rem)] p-1.5`}
        panelProps={{
          role: "dialog",
          "aria-label": name,
          // Escape closes the picker, and not the box around the line.
          onKeyDown: (e) => {
            if (e.key !== "Escape") return;
            e.stopPropagation();
            setOpen(null);
            onClosed();
          },
        }}
      >
        {children}
      </AnchoredPanel>
    </span>
  );
}

/** The people who can open the project, with a search. */
export function PersonPicker({ projectId, onPick }: { projectId: string | null; onPick: (p: LinePerson | null) => void }) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<LinePerson[] | null>(null);
  const [failed, setFailed] = useState(false);
  const run = useRef<ReturnType<typeof waitedSearch> | null>(null);
  useEffect(() => {
    let held: LinePerson[] = [];
    const search = waitedSearch(
      async (q) => {
        held = linePeople((await projectsApi.suggestAssignees(q, null, projectId)).people);
        return held.map((p) => ({ id: p.email, name: p.name }));
      },
      (a) => {
        setFailed(a.error !== null);
        setRows(a.hits.map((h) => ({ email: h.id, name: h.name })));
      },
    );
    run.current = search;
    search.ask("", 0);
    return () => search.stop();
  }, [projectId]);
  return (
    <div className="flex flex-col gap-1">
      <Input
        inputSize="sm"
        icon="Search"
        className="max-sm:min-h-11"
        autoFocus
        value={query}
        placeholder="Find a person…"
        aria-label="Find a person"
        onChange={(e) => {
          setQuery(e.target.value);
          run.current?.ask(e.target.value.trim(), 200);
        }}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || !rows?.length) return;
          e.preventDefault();
          onPick(rows[0]);
        }}
      />
      <Button type="button" variant="ghost" size="sm" icon="User" layout="flex w-full items-center justify-start" className={PART} onClick={() => onPick(null)}>
        You
      </Button>
      {(rows ?? []).map((p) => (
        <Button key={p.email} type="button" variant="ghost" size="sm" icon="User" layout="flex w-full items-center justify-start" className={PART} onClick={() => onPick(p)}>
          <span className="truncate">{p.name}</span>
        </Button>
      ))}
      {rows === null || failed || rows.length === 0 ? (
        <p className="px-2 py-1 text-xs text-muted-foreground" role="status">
          {failed ? "The people did not load. Type the name again." : rows === null ? "Looking for people…" : "Nobody who can open this project has that name."}
        </p>
      ) : null}
    </div>
  );
}

export function DayPicker({ day, onPick }: { day: string | null; onPick: (day: string | null) => void }) {
  // Each key in a date field makes a whole date, so only Enter or the button picks it.
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-1">
      {dayChoices(new Date()).map((c, i) => (
        <Button key={c.label} type="button" variant="ghost" size="sm" icon="CalendarDays" autoFocus={i === 0} selected={c.day === day} layout="flex w-full items-center justify-start" className={PART} onClick={() => onPick(c.day)}>
          {c.label}
        </Button>
      ))}
      {/* Uncontrolled, so a year that is half typed stays in the field. */}
      <Input
        inputSize="sm"
        type="date"
        className="max-sm:min-h-11"
        defaultValue={day ?? ""}
        aria-label="Another day"
        onChange={(e) => setDraft(typedDay(e.target.value))}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || !draft) return;
          e.preventDefault();
          onPick(draft);
        }}
      />
      {draft && draft !== day ? (
        <Button type="button" variant="secondary" size="sm" icon="Check" layout="flex w-full items-center justify-start" className={PART} onClick={() => onPick(draft)}>
          Set {dayLabel(draft, new Date())}
        </Button>
      ) : null}
      <Button type="button" variant="ghost" size="sm" icon="X" layout="flex w-full items-center justify-start" className={PART} onClick={() => onPick(null)}>
        No date
      </Button>
    </div>
  );
}

export function CaptureLine({
  control,
  onDone,
  layer = "popover",
  hint = true,
  className = "",
}: {
  control: CaptureLineControl;
  /** Put the caret back in the box, after a pick and after Escape. */
  onDone: () => void;
  /** `top` inside Quick Capture, which paints over a popover. */
  layer?: PanelLayer;
  /** The key hints. A row of a paste shows none, because one button serves all rows. */
  hint?: boolean;
  className?: string;
}) {
  const createArea = useTaskStore((s) => s.createArea);
  const { line, areas, roots, projects, hashQuery } = control;
  const pickProject = (id: string | undefined, fromList: boolean) => {
    control.setPick({ project: id ? destinationOf(id, control) : null }, fromList);
    onDone();
  };
  const shared = line.project?.kind === "project";
  return (
    <div className={`flex flex-wrap items-center gap-x-1 gap-y-0.5 text-xs text-muted-foreground ${className}`} data-testid="capture-line">
      <span className="px-1">Goes to</span>
      <Part
        control={control}
        part="project"
        icon={line.project ? (line.project.kind === "area" ? "Lock" : "FolderKanban") : "Inbox"}
        label={line.project?.name ?? VIEW_TITLES.inbox}
        name="Project"
        layer={layer}
        width="w-80"
        onClosed={onDone}
      >
        <WherePicker
          areas={areas}
          projects={projects}
          roots={roots}
          query={hashQuery}
          autoFocus={hashQuery === null}
          value={line.project?.id}
          noProjectLabel={VIEW_TITLES.inbox}
          onChange={(id) => pickProject(id, true)}
          onCreateArea={createArea}
        />
      </Part>
      {line.offers.map((p) => (
        <Button key={p.id} type="button" variant="secondary" size="sm" icon="FolderKanban" className={PART} aria-label={`Put it in ${p.name}`} onClick={() => pickProject(p.id, false)}>
          <span className="truncate">{p.name}?</span>
        </Button>
      ))}
      {shared ? (
        <Part control={control} part="person" icon="User" label={line.person?.name ?? "You"} name="Person" layer={layer} onClosed={onDone}>
          <PersonPicker projectId={line.project?.id ?? null} onPick={(person) => { control.setPick({ person }); onDone(); }} />
        </Part>
      ) : null}
      <Part control={control} part="day" icon="CalendarDays" label={line.day ? dayLabel(line.day, new Date()) : "No date"} name="Due date" layer={layer} onClosed={onDone}>
        <DayPicker day={line.day} onPick={(day) => { control.setPick({ day }); onDone(); }} />
      </Part>
      {line.waitingPerson ? (
        <span className="px-1">Pick a project to give this to {line.waitingPerson.name}</span>
      ) : hint ? (
        <span className="hidden px-1 sm:inline">Enter to add · Tab to change</span>
      ) : null}
    </div>
  );
}

/** The picked row as a destination: an offer of the guess, an Area, or a row of the list. */
export function destinationOf(id: string, control: CaptureLineControl): CaptureDestination | null {
  const offer = control.line.offers.find((p) => p.id === id);
  if (offer) return { ...offer, kind: "project" };
  const known = control.targets.find((t) => t.id === id);
  if (known) return known;
  // "New Area…" answers before this render knows the Area, so read the store.
  const made = useTaskStore.getState().areas.find((a) => a.id === id);
  return made ? { id, name: made.name, kind: "area" } : null;
}
