"use client";

/**
 * The sort card (WS-64 PF-4, `one_projects_app.md` §9f.7).
 *
 * To sort, one task at a time: read one sentence, press one button, and the
 * next card comes. Each part of the sentence is the picker of the capture
 * line, so the two cannot differ. `sortCard.ts` holds the rules.
 *
 * ⚠️ The keys are Enter, the left and right arrows, Escape and Ctrl+Z. The
 * card adds no letter key (owner, 2026-10-13, `noLetterKeys.test.ts`).
 */
import { type MouseEvent, type ReactNode, useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { Input } from "@/components/ui/Input";
import { useViewMode } from "@/components/ViewModeProvider";
import { isTypingTarget, isUndoShortcut } from "@/lib/keyboard";

import { apiClarifyPropose } from "../lib/api";
import { type LinePick, dayLabel, dayOf } from "../lib/captureLine";
import { type InboxKind } from "../lib/inbox";
import { type CardSpot, FIRST_CARD, cardIndex, cardSays, stepCard, undoOf, whyWords } from "../lib/sortCard";
import { useTaskStore } from "../lib/taskStore";
import type { MyTask } from "../lib/types";
import { useCaptureLine } from "../lib/useCaptureLine";
import { DISPOSITION_ACTS, TASK_WORDS, VIEW_TITLES } from "../lib/viewTitles";
import { DELETE_LABEL, REMOVE_LABEL } from "../lib/removal";
import { AttachmentChips } from "./AttachmentComposer";
import { DayPicker, PART, Part, PersonPicker, destinationOf } from "./CaptureLine";
import { InboxOrigin } from "./InboxOrigin";
import { WherePicker } from "./WherePicker";

/** The day of a stored due instant, in the clock of the browser. */
const dayOfIso = (iso: string): string => dayOf(new Date(iso), 0);

/** The cards of To sort, one at a time. *rows* is the walk, oldest first. */
export function SortCards({ rows, empty, kindOf, paused, onDetails }: {
  rows: readonly MyTask[];
  /** What shows after the last card. This component stays, so Ctrl+Z still brings that card back. */
  empty: ReactNode;
  kindOf: (item: MyTask) => InboxKind;
  /** A dialog over the card has the keys. */
  paused: boolean;
  /** Open the full panel, for the fields that the card does not hold. */
  onDetails: (id: string) => void;
}) {
  const [spot, setSpot] = useState<CardSpot>(FIRST_CARD);
  const ids = rows.map((r) => r.id);
  const index = cardIndex(ids, spot);
  const item = rows[index];

  // ── Undo of the last card, for Ctrl+Z ──
  // The toast has the button. The store holds a saved act and a filing that
  // waits in two places, so the key asks which one was last.
  const filingKey = useTaskStore((s) => s.pendingPromote?.key ?? null);
  const lastFiling = useRef<{ key: string; actBefore: object | null } | null>(null);
  useEffect(() => {
    if (filingKey) lastFiling.current = { key: filingKey, actBefore: useTaskStore.getState().undoSnapshot };
  }, [filingKey]);
  useEffect(() => {
    if (paused) return;
    const onKey = (e: KeyboardEvent) => {
      if (!isUndoShortcut(e) || isTypingTarget(e.target as HTMLElement | null)) return;
      const s = useTaskStore.getState();
      const what = undoOf({
        act: s.undoSnapshot,
        actBefore: lastFiling.current?.actBefore ?? null,
        filed: lastFiling.current !== null,
        waits: Boolean(s.pendingPromote && !s.pendingPromote.sending),
      });
      // `UndoToast` holds the key for a saved act.
      if (what === "act") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (what === "filing") s.undoPromote();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [paused]);

  // ── The arrows ──
  const go = (by: 1 | -1) => setSpot(stepCard(ids, index, by));
  /** After a mouse press the next card takes the focus, so Enter files it and does not press Skip again. */
  const press = (e: MouseEvent<HTMLButtonElement>, by: 1 | -1) => {
    if (e.detail > 0) e.currentTarget.blur();
    go(by);
  };
  const goRef = useRef(go);
  useEffect(() => {
    goRef.current = go;
  });
  useEffect(() => {
    if (paused) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const at = e.target as HTMLElement | null;
      if (isTypingTarget(at)) return;
      // A picker is a panel outside the card, and it keeps its own arrows.
      if (at && at !== document.body && !at.closest("[data-sort-cards]")) return;
      e.preventDefault();
      goRef.current(e.key === "ArrowRight" ? 1 : -1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [paused]);

  if (!item) return empty;
  return (
    <div data-sort-cards className="mx-auto flex w-full max-w-2xl flex-col max-sm:flex-1 sm:pt-4">
      <SortCard
        key={item.id}
        item={item}
        kind={kindOf(item)}
        paused={paused}
        onAct={() => setSpot({ id: item.id, index })}
        onDetails={() => onDetails(item.id)}
      />
      <div className="flex items-center justify-between py-2 text-xs text-muted-foreground max-sm:order-first">
        <Button type="button" variant="ghost" size="sm" icon="ArrowLeft" className={PART} disabled={index === 0} onClick={(e) => press(e, -1)}>
          Back
        </Button>
        <span role="status">{index + 1} of {rows.length}</span>
        <Button type="button" variant="ghost" size="sm" className={PART} disabled={rows.length < 2} onClick={(e) => press(e, 1)}>
          Skip <Icon name="ArrowRight" className="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>
  );
}

function SortCard({ item, kind, paused, onAct, onDetails }: {
  item: MyTask;
  kind: InboxKind;
  paused: boolean;
  /** Runs before each act, so an Undo comes back to this card. */
  onAct: () => void;
  onDetails: () => void;
}) {
  const { isMobile } = useViewMode();
  const fileSorted = useTaskStore((s) => s.fileSorted);
  const quickDispose = useTaskStore((s) => s.quickDispose);
  const requestDelete = useTaskStore((s) => s.requestDelete);
  const renameItem = useTaskStore((s) => s.renameItem);
  const createArea = useTaskStore((s) => s.createArea);
  const board = kind === "board";

  // What the task holds already is the first pick, so a guess never moves it.
  const [saved] = useState<LinePick>(() => {
    const s = useTaskStore.getState();
    const area = s.areas.find((a) => a.id === item.projectId);
    const project = area
      ? { id: area.id, name: area.name, kind: "area" as const }
      : board && item.projectId
        ? { id: item.projectId, name: item.projectName ?? s.projects.find((p) => p.id === item.projectId)?.outcome ?? "a board", kind: "project" as const }
        : undefined;
    return {
      ...(project ? { project } : {}),
      // On a board, another person is a reassign, so only a pick does it.
      ...(board ? { person: null } : {}),
      ...(item.dueAt ? { day: dayOfIso(item.dueAt) } : {}),
    };
  });
  const [pickedNone, setPickedNone] = useState(false);
  const control = useCaptureLine({ text: item.title, setText: () => undefined, saved, writtenAt: item.createdAt });
  const { line } = control;
  const says = cardSays({ looking: control.looking, line, pickedNone });
  const why = whyWords(control.answer, line.project?.id);

  const [busy, setBusy] = useState(false);
  const [notTask, setNotTask] = useState(false);
  const [steps, setSteps] = useState<string[]>([]);
  const [name, setName] = useState<string | null>(null);

  // The card takes the focus when it comes after an act, so a reader hears it
  // and the next Enter is for this card.
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (document.activeElement === document.body) root.current?.focus({ preventScroll: true });
  }, []);
  const focus = () => root.current?.focus({ preventScroll: true });

  const main = async () => {
    if (busy || says === "looking") return;
    onAct();
    setBusy(true);
    const sameDay = item.dueAt && line.day === dayOfIso(item.dueAt);
    try {
      await fileSorted(item.id, {
        ...line,
        ...(sameDay ? { dueAt: item.dueAt! } : {}),
        ...(steps.length ? { steps } : {}),
      });
    } finally {
      setBusy(false);
    }
  };
  const act = (run: () => void) => {
    if (busy) return;
    onAct();
    run();
  };

  // ── Enter and Escape ──
  const mainRef = useRef(main);
  useEffect(() => {
    mainRef.current = main;
  });
  const openPart = control.open;
  useEffect(() => {
    if (paused || openPart) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
      if (e.key === "Escape") setNotTask(false);
      if (e.key !== "Enter") return;
      const at = e.target as HTMLElement | null;
      // A focused button or link takes its own Enter.
      if (isTypingTarget(at) || at?.closest('button, a, [role="button"], [role="dialog"], [role="menu"]')) return;
      e.preventDefault();
      void mainRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [paused, openPart]);

  const pickProject = (id: string | undefined) => {
    setPickedNone(!id);
    control.setPick({ project: id ? destinationOf(id, control) : null });
    focus();
  };
  const projectPart = (label: string, secondary = false): ReactNode => (
    <Part
      control={control}
      part="project"
      icon={line.project ? (line.project.kind === "area" ? "Lock" : "FolderKanban") : secondary ? "Search" : "ListChecks"}
      label={label}
      name="Project"
      layer="popover"
      width="w-80"
      variant="secondary"
      onClosed={focus}
    >
      <WherePicker
        areas={control.areas}
        includeAreas={!board}
        includeNoProject={!board}
        noProjectLabel={VIEW_TITLES.next}
        projects={control.projects}
        roots={control.roots}
        autoFocus
        value={line.project?.id}
        onChange={pickProject}
        onCreateArea={createArea}
      />
      <Button
        type="button"
        variant="ghost"
        size="sm"
        icon="SlidersHorizontal"
        layout="flex w-full items-center justify-start"
        className={PART}
        onClick={() => {
          control.setOpen(null);
          onAct();
          onDetails();
        }}
      >
        All details
      </Button>
    </Part>
  );
  const dayPart = (
    <Part control={control} part="day" icon="CalendarDays" label={line.day ? dayLabel(line.day, new Date()) : "No date"} name="Due date" layer="popover" variant="secondary" onClosed={focus}>
      <DayPicker day={line.day} onPick={(day) => { control.setPick({ day }); focus(); }} />
    </Part>
  );

  return (
    <div
      ref={root}
      tabIndex={-1}
      role="group"
      aria-label={item.title}
      data-testid="sort-card"
      className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring max-sm:flex-1 sm:p-6"
    >
      <div className="text-xs text-muted-foreground">
        <InboxOrigin item={item} kind={kind} />
      </div>
      {name === null ? (
        <h3 data-ux="member" className="break-words text-lg font-semibold text-foreground">{item.title}</h3>
      ) : (
        <Input
          autoFocus
          value={name}
          aria-label="Name of the task"
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" && e.key !== "Escape") return;
            e.preventDefault();
            e.stopPropagation();
            if (e.key === "Enter") renameItem(item.id, name);
            setName(null);
            requestAnimationFrame(focus);
          }}
          onBlur={() => {
            if (name.trim() && name.trim() !== item.title) renameItem(item.id, name);
            setName(null);
          }}
        />
      )}
      {item.notes ? <p data-ux="member" className="line-clamp-3 whitespace-pre-line text-sm text-muted-foreground">{item.notes}</p> : null}
      {item.attachments?.length ? <AttachmentChips attachments={item.attachments} /> : null}

      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1.5 text-sm text-foreground" aria-live="polite">
        {says === "looking" ? (
          <span className="flex min-h-8 items-center text-muted-foreground">Looking for the right place…</span>
        ) : says === "unsure" ? (
          <>
            <span className="w-full">I&apos;m not sure where this goes.</span>
            {line.offers.map((p) => (
              <Button key={p.id} type="button" variant="secondary" size="sm" icon="FolderKanban" className={PART} aria-label={`Put it in ${p.name}`} onClick={() => pickProject(p.id)}>
                <span className="truncate">{p.name}</span>
              </Button>
            ))}
            {projectPart("Another project", true)}
            {dayPart}
          </>
        ) : (
          <>
            <span>{says === "mine" ? "Keep it in" : "Put it in"}</span>
            {projectPart(line.project?.name ?? VIEW_TITLES.next)}
            {line.project?.kind === "project" ? (
              <>
                <span>for</span>
                <Part control={control} part="person" icon="User" label={line.person?.name ?? "You"} name="Person" layer="popover" variant="secondary" onClosed={focus}>
                  <PersonPicker projectId={line.project.id} onPick={(person) => { control.setPick({ person }); focus(); }} />
                </Part>
              </>
            ) : null}
            {dayPart}
          </>
        )}
      </div>
      {why || line.waitingPerson ? (
        <p className="text-xs text-muted-foreground">
          {why ?? `Pick a project to give this to ${line.waitingPerson?.name}.`}
        </p>
      ) : null}

      <CardSteps item={item} steps={steps} onSteps={setSteps} onRename={(t) => renameItem(item.id, t)} onEditName={name === null ? () => setName(item.title) : undefined} />

      <div className="mt-auto flex flex-wrap items-center gap-2 pt-2">
        <Button type="button" size="md" disabled={busy || says === "looking"} className="max-sm:order-last max-sm:min-h-12 max-sm:w-full max-sm:justify-center" onClick={() => void main()}>
          {says === "unsure" || says === "mine" ? `Keep in ${VIEW_TITLES.next}` : TASK_WORDS.looksRight}
          {isMobile ? null : <kbd className="ml-1 text-[10px] opacity-70">Enter</kbd>}
        </Button>
        {notTask ? (
          <>
            <Button type="button" variant="secondary" size="sm" icon="FileText" className={PART} autoFocus onClick={() => act(() => quickDispose(item.id, "REFERENCE"))}>
              {DISPOSITION_ACTS.REFERENCE}
            </Button>
            <Button type="button" variant="destructive" size="sm" icon={board ? "UserX" : "Trash2"} className={PART} onClick={() => act(() => (board ? quickDispose(item.id, "TRASH") : requestDelete([item.id])))}>
              {board ? REMOVE_LABEL : DELETE_LABEL}
            </Button>
            <Button type="button" variant="ghost" size="sm" className={PART} onClick={() => { setNotTask(false); focus(); }}>
              Cancel
            </Button>
          </>
        ) : (
          <>
            <Button type="button" variant="secondary" size="sm" className={PART} disabled={says === "looking"} onClick={() => control.setOpen("project")}>
              {TASK_WORDS.change}
            </Button>
            <Button type="button" variant="secondary" size="sm" icon="Check" className={PART} onClick={() => act(() => quickDispose(item.id, "DONE"))}>
              {TASK_WORDS.doneAlready}
            </Button>
            <Button type="button" variant="secondary" size="sm" className={PART} onClick={() => act(() => quickDispose(item.id, "SOMEDAY"))}>
              {VIEW_TITLES.someday}
            </Button>
            <Button type="button" variant="ghost" size="sm" className={`${PART} sm:ml-auto`} onClick={() => setNotTask(true)}>
              {TASK_WORDS.notATask}
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

/**
 * The steps and a clearer name, from the clarify proposal (item 6). The model
 * is asked only when the member presses, so a walk through ten cards costs
 * nothing.
 */
function CardSteps({ item, steps, onSteps, onRename, onEditName }: {
  item: MyTask;
  steps: string[];
  onSteps: (steps: string[]) => void;
  onRename: (title: string) => void;
  /** Absent while the name is open already. */
  onEditName?: () => void;
}) {
  const [state, setState] = useState<"idle" | "asking" | "none" | "failed">("idle");
  const [better, setBetter] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const ask = async () => {
    setState("asking");
    try {
      const p = await apiClarifyPropose(item.id);
      if (!alive.current) return;
      const next = (p.suggestedSubtasks ?? []).map((s) => s.trim()).filter(Boolean);
      onSteps(next);
      const title = p.suggestedTitle?.trim();
      setBetter(title && title !== item.title ? title : null);
      setState(next.length ? "idle" : "none");
    } catch {
      if (alive.current) setState("failed");
    }
  };
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-1">
        {steps.length ? null : (
          <Button type="button" variant="ghost" size="sm" icon="ListTree" className={PART} disabled={state === "asking"} onClick={() => void ask()}>
            {state === "asking" ? "Finding the steps…" : "Suggest steps"}
          </Button>
        )}
        {onEditName ? (
          <Button type="button" variant="ghost" size="sm" icon="Pencil" className={PART} onClick={onEditName}>
            Rename
          </Button>
        ) : null}
        {better ? (
          <Button type="button" variant="ghost" size="sm" icon="Sparkles" className={PART} onClick={() => { onRename(better); setBetter(null); }}>
            <span className="truncate">Use “{better}”</span>
          </Button>
        ) : null}
        {state === "none" || state === "failed" ? (
          <span role="status" className="text-xs text-muted-foreground">
            {state === "none" ? "One step is enough for this." : "The steps did not load. Press again."}
          </span>
        ) : null}
      </div>
      {steps.length ? (
        <ol className="flex flex-col gap-1 text-sm" aria-label="Steps">
          {steps.map((s, i) => (
            <li key={`${i}:${s}`} className="flex items-center gap-2">
              <span className="w-5 shrink-0 text-right text-xs text-muted-foreground">{i + 1}.</span>
              <span className="min-w-0 flex-1 break-words">{s}</span>
              <Button type="button" variant="ghost" size="icon-xs" icon="X" className="max-sm:min-h-11 max-sm:min-w-11" aria-label={`Remove step ${i + 1}`} onClick={() => onSteps(steps.filter((_, n) => n !== i))} />
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}
