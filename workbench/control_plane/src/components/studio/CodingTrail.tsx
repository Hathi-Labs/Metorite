"use client";

/**
 * The coding trail of a Studio build thread (STU-CHAT, task 5842, owner 2026-12-09).
 *
 * The owner asked for the build chat of AI Studio to read like a coding agent: "see, step by step,
 * what packages are being installed, what is being run on the terminal, what commands are being
 * executed, what lines of code are being added or removed". This is that trail. It draws only in
 * a build thread with the code-first fact on (`lib/studio/codingTrail.ts`, the ONE gate).
 * `MarkdownMessage` picks it in place of `ThinkingContainer`, so main's trail is untouched.
 *
 *   D1  The trail starts OPEN and stays open. The member can close it.
 *   D2  Each step is a row in order: an icon, plain words and a meta line. The model's own words
 *       sit between the steps.
 *   D3  Each command is a terminal block: `$ command`, the last 20 lines with "Show all", an exit
 *       chip, the duration and Copy. The block is black in both modes, with `--term-*` ink.
 *   D4  A save that adds a curated library gets a Libraries row. A run keeps its install lines.
 *   D5  While the turn works, one Now line at the foot names the step and the time on it.
 *   D6  A diff shows its added and removed lines, the first 20 open, and "Open in editor".
 *
 * Live steps: the stream sends a step's start, its arguments once whole, and its result at the
 * end. Partial output streams only from a runtime that sends `tool_partial`. Mira's tools send
 * none yet, so a running command shows its live time and its output when it ends.
 *
 * Fence: `CodingTrail.test.tsx`.
 */

import { useContext, useMemo, useState, type ReactNode } from "react";

import AppIcon, { themedIcon } from "@/components/Icon";
import type { ToolEvent } from "@/components/MarkdownMessage";
import {
  KIND_ICON,
  ProseTimelineEntry,
  STATUS_INK,
  TimelineIcon,
  StepStatusWord,
  ToolStepRow,
  buildTimeline,
  highlightCommand,
  highlightPython,
  trailSummary,
  useNow,
  type ThinkingContainerProps,
} from "@/components/ThinkingContainer";
import Button from "@/components/ui/Button";
import { FLOW_STATES } from "@/lib/statusAccent";
import {
  anchorOf,
  codingStepOpens,
  hasCodingDetail,
  nowLineOf,
  nowText,
  slotKey,
  type CodingTrailValue,
  type TimelineSlot,
  type TrailInsert,
} from "@/lib/studio/codingTrail";
import { openInIde, useCanOpenInIde } from "@/lib/studio/ideFileOpener";
import { countsOf, fileChanges, type StudioFileChange } from "@/lib/studio/studioSteps";
import { librariesByStep, librariesLabel, type AddedLibrary } from "@/lib/studio/studioLibraries";
import {
  STREAM_CAP,
  TAIL_LINES,
  copyText,
  durationWord,
  tailOf,
  termChipOf,
  terminalOf,
  type TermLine,
  type TerminalView,
} from "@/lib/studio/terminalView";
import { CardWaitsContext, StepsOpenContext } from "@/lib/cardWaits";
import { failedTones, undoneSteps, undoneWords, type FailedTone } from "@/lib/stepTone";
import { describeToolStep, type StepStatus, type ToolStep } from "@/lib/toolSteps";
import { TRAIL_AXIS, TRAIL_ICON_CELL } from "@/lib/trailLayout";

/** The lines of a diff that show before "Show all" (D6). */
export const DIFF_LINES = 20;

const TONE: Record<TermLine["tone"], string> = {
  out: "text-term-output",
  err: "text-term-error",
  note: "text-term-muted",
  install: "text-term-keyword",
};

// ─── The terminal block (D3, D4) ───────────────────────────────────────────

function Lines({ lines }: { lines: readonly TermLine[] }) {
  return (
    <>
      {lines.map((l, i) => (
        <div key={i} data-term-line={l.tone} className={`whitespace-pre-wrap [overflow-wrap:anywhere] ${TONE[l.tone]}`}>
          {l.text || " "}
        </div>
      ))}
    </>
  );
}

/** Copy, then "Copied" for a moment. A browser with no clipboard says nothing. */
function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      variant="text"
      size="none"
      icon={done ? "Check" : "Copy"}
      aria-label={done ? "Copied" : `${label} the command and its output`}
      onClick={() => {
        if (typeof navigator === "undefined" || !navigator.clipboard) return;
        void navigator.clipboard.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        }, () => {});
      }}
      className="gap-1 text-[10px] text-term-muted! hover:text-term-fg!"
    >
      {done ? "Copied" : label}
    </Button>
  );
}

/** One command, as a terminal: `$ command`, the output, and the foot with the exit chip. */
export function TerminalBlock({ view, calm = false }: { view: TerminalView; /** The row of a failed run is not red, so the chip is not red. */ calm?: boolean }) {
  const [all, setAll] = useState(false);
  const running = view.state === "running";
  const chip = FLOW_STATES[view.state];
  const { head, hidden, tail } = all ? { head: [], hidden: 0, tail: view.lines } : tailOf(view.lines);
  const python = view.prompt === ">>>";
  const duration = running ? null : durationWord(view.durationMs);
  return (
    <div
      data-terminal={view.state}
      className="min-w-0 overflow-hidden rounded-md border border-term-fg/10 bg-term-bg font-mono text-[11px] leading-relaxed"
    >
      <div className="flex items-baseline gap-2 px-2.5 pt-1.5">
        <span className="shrink-0 select-none font-medium text-term-prompt">{view.prompt}</span>
        <div
          data-terminal-command=""
          className={`max-h-40 min-w-0 flex-1 overflow-y-auto text-term-fg [overflow-wrap:anywhere] ${python ? "whitespace-pre-wrap" : ""}`}
        >
          {python ? highlightPython(view.command) : highlightCommand(view.command)}
        </div>
      </div>
      <div data-terminal-output="" className="px-2.5 pb-1.5 pt-1">
        {running && view.lines.length === 0 && (
          // The row's meta line and the Now line hold the time. The block says only that it runs.
          <div className="text-term-running motion-safe:animate-pulse">Running…</div>
        )}
        {head.length > 0 && <Lines lines={head} />}
        {hidden > 0 && (
          <div data-term-hidden="" className="text-term-muted">⋯ {hidden} more {hidden === 1 ? "line" : "lines"}</div>
        )}
        <Lines lines={tail} />
        {view.cut && (
          <div data-term-cut="" className="text-term-muted">
            The chat keeps the first {STREAM_CAP.toLocaleString("en-US")} characters of a result.
          </div>
        )}
        {view.files.length > 0 && (
          <div data-run-files="" className="flex flex-wrap gap-1.5 pt-1">
            {view.files.map((f) => (
              <span key={f} className="inline-flex items-center gap-1 rounded border border-term-fg/20 px-1.5 py-px text-[10px] text-term-fg">
                <AppIcon name="FileText" size={10} />
                {f}
              </span>
            ))}
          </div>
        )}
      </div>
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 border-t border-term-fg/10 px-2.5 py-1 text-[10px]">
        {/* The state in the words of FLOW_STATES for a screen reader and the tooltip ("Failed").
            The chip shows the exit status itself ("exit 1", "2 problems"), as D3 asks. */}
        <span
          data-exit-chip={view.state}
          title={`${chip.word}: ${view.word}`}
          className={`inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-px ${calm ? "border-term-fg/20 text-term-muted" : termChipOf(view.state)}`}
        >
          <AppIcon name={chip.icon} size={10} className={running ? "motion-safe:animate-spin" : ""} />
          <span className="sr-only">{chip.word}: </span>
          {view.word}
        </span>
        {duration && <span className="shrink-0 tabular-nums text-term-muted">{duration}</span>}
        {view.installed.length > 0 && (
          <span data-term-installed="" className="inline-flex min-w-0 items-start gap-1 text-term-keyword">
            <AppIcon name="Package" size={10} className="mt-0.5 shrink-0" />
            {/* Each package is a name the member reads whole: the line wraps, it is never cut (UX U5). */}
            <span className="min-w-0 [overflow-wrap:anywhere]">Installed {view.installed.join(", ")}</span>
          </span>
        )}
        <span className="ml-auto flex shrink-0 items-center gap-3">
          {view.lines.length > TAIL_LINES && (
            <Button
              variant="text"
              size="none"
              layout=""
              aria-expanded={all}
              onClick={() => setAll((v) => !v)}
              className="text-[10px] text-term-muted! hover:text-term-fg!"
            >
              {all ? "Show the last lines" : `Show all ${view.lines.length} lines`}
            </Button>
          )}
          <CopyButton text={copyText(view)} />
        </span>
      </div>
    </div>
  );
}

// ─── The diff of a file (D6) ───────────────────────────────────────────────

interface DiffLine {
  sign: "+" | "-" | " ";
  text: string;
  /** The line of the new file, when it is known. */
  no: number | null;
}

/**
 * The lines of a change. A new file is all added lines. A patch is the lines out, then the lines
 * in. A rewrite of an existing file shows its new text: the old text is not in the step.
 */
export function diffLines(f: StudioFileChange): DiffLine[] {
  if (f.op === "write") {
    const fresh = f.removed === 0;
    return f.code.map((text, i) => ({ sign: fresh ? "+" : " ", text, no: i + 1 }));
  }
  if (f.op === "patch") {
    return [
      ...f.find.map((text): DiffLine => ({ sign: "-", text, no: null })),
      ...f.replace.map((text): DiffLine => ({ sign: "+", text, no: null })),
    ];
  }
  return [];
}

const SIGN_ROW: Record<DiffLine["sign"], string> = {
  "+": "bg-term-success/10",
  "-": "bg-term-error/10",
  " ": "",
};
const SIGN_INK: Record<DiffLine["sign"], string> = {
  "+": "text-term-success",
  "-": "text-term-error",
  " ": "text-term-muted",
};

/** "+15 −0" in the terminal's own ink. */
function Counts({ file }: { file: StudioFileChange }) {
  if (file.op === "delete") return <span className="shrink-0 text-term-error">deleted</span>;
  return (
    <span className="shrink-0 tabular-nums">
      {file.added !== null && <span className="text-term-success">+{file.added}</span>}
      {file.removed !== null && <span className="ml-1 text-term-error">−{file.removed}</span>}
    </span>
  );
}

/**
 * One file of a save: the added and removed lines, the first {@link DIFF_LINES} open, and "Open in
 * editor" when the IDE of the same app is open (`ideOpen`) and the save is done (`stepStatus`).
 * A save that runs or waits on its card has written nothing yet, so the IDE would drop the tab.
 */
export function FileDiff({ file, pkg, ideOpen, stepStatus = "done" }: {
  file: StudioFileChange;
  pkg: string;
  ideOpen: boolean;
  stepStatus?: StepStatus;
}) {
  const [all, setAll] = useState(false);
  const canOpen = ideOpen && stepStatus === "done" && file.op !== "delete";
  const lines = diffLines(file);
  const shown = all ? lines : lines.slice(0, DIFF_LINES);
  const rewrite = file.op === "write" && (file.removed ?? 0) > 0;
  return (
    <div data-coding-diff={file.path} className="min-w-0 overflow-hidden rounded-md border border-term-fg/10 bg-term-bg">
      <div className="flex min-w-0 items-center gap-1.5 border-b border-term-fg/10 px-2.5 py-1 font-mono text-[10px] text-term-muted">
        <AppIcon name="FileCode" size={11} className="shrink-0" />
        <span className="min-w-0 truncate text-term-fg" title={file.path}>{file.path}</span>
        <Counts file={file} />
        {canOpen && (
          <Button
            variant="text"
            size="none"
            icon="SquareArrowOutUpRight"
            onClick={() => openInIde(pkg, file.path)}
            className="ml-auto shrink-0 gap-1 font-sans text-[10px] text-term-muted! hover:text-term-fg!"
          >
            Open in editor
          </Button>
        )}
      </div>
      {rewrite && (
        <div className="px-2.5 pt-1 font-mono text-[10px] text-term-muted">
          Rewrote the file. It had {file.removed} lines. The new text:
        </div>
      )}
      {shown.length > 0 && (
        <div data-diff-lines="" className="overflow-x-auto py-1 font-mono text-[11px] leading-snug">
          {shown.map((l, i) => (
            <div key={i} data-line-sign={l.sign} className={`flex min-w-0 gap-2 px-2.5 ${SIGN_ROW[l.sign]}`}>
              <span aria-hidden className="w-7 shrink-0 select-none text-right tabular-nums text-term-muted">{l.no ?? ""}</span>
              <span aria-hidden className={`w-2 shrink-0 select-none ${SIGN_INK[l.sign]}`}>{l.sign === " " ? "" : l.sign === "-" ? "−" : "+"}</span>
              <span className="sr-only">{l.sign === "+" ? "added" : l.sign === "-" ? "removed" : ""}</span>
              <span className="min-w-0 whitespace-pre-wrap text-term-fg [overflow-wrap:anywhere]">{l.text}</span>
            </div>
          ))}
        </div>
      )}
      {lines.length > DIFF_LINES && (
        <div className="border-t border-term-fg/10 px-2.5 py-1">
          <Button
            variant="text"
            size="none"
            layout=""
            aria-expanded={all}
            onClick={() => setAll((v) => !v)}
            className="text-[10px] text-term-muted! hover:text-term-fg!"
          >
            {all ? `Show the first ${DIFF_LINES} lines` : `Show all ${lines.length} lines`}
          </Button>
        </div>
      )}
    </div>
  );
}

// ─── One row of the coding trail ───────────────────────────────────────────

/** A save's label without its counts, which the meta line shows: "Wrote index.tsx". */
function rowLabel(step: ToolStep): string {
  return step.files && step.files.length > 0 ? step.label.split(" · ")[0] : step.label;
}

/** The meta line of a row: the file, the line counts, the time (D2). */
function MetaLine({ event, files, running, waiting }: {
  event: ToolEvent;
  files: readonly StudioFileChange[];
  running: boolean;
  waiting: boolean;
}) {
  const now = useNow(running && !waiting);
  // While a card waits on the member, the step waits too. A clock that ticks on the member's time
  // would say that the agent works.
  const time = running && waiting
    ? "waiting for you"
    : running
    ? event.startedAt ? `running · ${Math.max(0, Math.floor((now - event.startedAt) / 1000))} s` : "running"
    : durationWord(event.endedAt !== undefined && event.startedAt !== undefined ? event.endedAt - event.startedAt : null);
  const counts = files.length > 0 ? countsOf(files) : null;
  const [added, removed] = counts ? counts.split(" ") : [null, null];
  const where = files.length === 1 ? files[0].path : files.length > 1 ? `${files.length} files` : null;
  if (!where && !time) return null;
  return (
    <div data-step-meta="" className="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-1.5 text-[10px] text-muted-foreground tabular-nums">
      {where && <span className="min-w-0 truncate font-mono" title={where}>{where}</span>}
      {added && <span className="text-success">{added}</span>}
      {removed && <span className="text-destructive">{removed}</span>}
      {where && time && <span aria-hidden>·</span>}
      {time && <span className={running ? "text-info" : ""}>{time}</span>}
    </div>
  );
}

/** A step with a diff or a terminal: its row, its meta line, and its body open by default. */
export function CodingStepRow({
  event,
  open,
  onToggle,
  pkg,
  ideOpen,
  waiting = false,
  tone,
}: {
  event: ToolEvent;
  open: boolean;
  onToggle?: () => void;
  pkg: string;
  /** The IDE of this app is open, so a diff can open its file there. */
  ideOpen: boolean;
  /** A card of the turn waits on the member. A running step then waits for them. */
  waiting?: boolean;
  /** Set when the step failed and is not red (`failedTones`). */
  tone?: FailedTone;
}) {
  const step = describeToolStep(event);
  const running = step.status === "running";
  const failed = step.status === "failed" && !tone;
  const term = terminalOf(event, step);
  // The files again, from a cut result too: the stream cuts a save of a long new file (`changedRows`).
  const files = !term && step.plain && step.files?.length
    ? fileChanges(event.args, running ? undefined : event.result, true)
    : [];
  return (
    <div className="relative flex min-w-0" data-step-status={step.status} data-step-kind={step.kind} data-coding-step="">
      <span data-trail-icon="" className={`${TRAIL_ICON_CELL} relative z-10 mt-[0.3rem]`}>
        <TimelineIcon
          iconKey={KIND_ICON[step.kind]}
          className={running ? `${STATUS_INK.running} drop-shadow-[0_0_4px_currentColor]` : tone ? STATUS_INK.done : STATUS_INK[step.status]}
        />
      </span>
      <div className="mr-3 min-w-0 flex-1">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          className="group/tool flex w-full min-w-0 items-baseline gap-1.5 text-left"
        >
          <span
            className={`min-w-0 truncate text-xs glass:text-footnote ${
              running ? "chat-shimmer-text glass:glass-shimmer-text" : failed ? "text-destructive" : "text-foreground"
            }`}
          >
            {rowLabel(step)}
          </span>
          <StepStatusWord status={step.status} tone={tone} />
          <span className="ml-auto shrink-0 text-[10px] text-muted-foreground opacity-70 transition-opacity group-hover/tool:opacity-100">
            <AppIcon name="ChevronDown" size={12} className={`transition-transform ${open ? "rotate-180" : ""}`} />
          </span>
        </button>
        <MetaLine event={event} files={files} running={running} waiting={waiting} />
        {open && (
          <div className="mt-1.5 min-w-0 space-y-1.5">
            {term && <TerminalBlock view={term} calm={!!tone} />}
            {files.map((f, i) => <FileDiff key={`${f.path}:${i}`} file={f} pkg={pkg} ideOpen={ideOpen} stepStatus={step.status} />)}
          </div>
        )}
      </div>
    </div>
  );
}

/** The Libraries row after a save that added a curated library (D4). */
export function LibrariesRow({ libs }: { libs: readonly AddedLibrary[] }) {
  return (
    <div className="relative flex min-w-0" data-step-kind="library" data-coding-libraries="">
      <span data-trail-icon="" className={`${TRAIL_ICON_CELL} relative z-10 mt-[0.3rem]`}>
        <AppIcon name="Package" size={14} strokeWidth={1.5} className="text-muted-foreground" />
      </span>
      <div className="mr-3 min-w-0 flex-1">
        <div className="truncate text-xs text-foreground glass:text-footnote">{librariesLabel(libs)}</div>
        <div data-step-meta="" className="mt-0.5 min-w-0 text-[10px] text-muted-foreground">
          Libraries<span aria-hidden> · </span>
          <span className="font-mono">
            {libs.map((l) => `${l.spec} ${l.version}${libs.length > 1 && l.use ? ` (${l.use})` : ""}`).join(", ")}
          </span>
        </div>
      </div>
    </div>
  );
}

/** The model's own words between the steps (D2): the text of the chat, not the trail's grey. */
function ModelText({ text }: { text: string }) {
  return (
    <div data-trail-text="">
      <ProseTimelineEntry
        text={text}
        live={false}
        icon={themedIcon("Dot")}
        iconClass="text-muted-foreground"
        textClass="text-xs text-foreground"
      />
    </div>
  );
}

/**
 * The Now line (D5): the current step and the time on it, at the foot of a working trail.
 *
 * A quiet step (SBX-21c, `quietStep`) still shows its words here. Main's closed trail hides the step
 * behind "Thinking…", because the run row holds its line. In a build thread the owner asked to see
 * each command as it runs (D3, D5), so the coding trail names it.
 */
function NowRow({ events, answerStarted, phaseWord, firstLine, waiting }: {
  events: ToolEvent[];
  answerStarted?: boolean;
  phaseWord?: string;
  firstLine?: boolean;
  waiting: boolean;
}) {
  const now = useNow(!waiting);
  const line = waiting ? WAITING_LINE : nowLineOf(events, { answerStarted, phaseWord, firstLine }, now);
  return (
    <div data-trail-now="" className="flex min-w-0 items-center border-t border-border/40 py-1.5 pr-3">
      <span className={TRAIL_ICON_CELL} aria-hidden>
        {/* A still dot while the turn waits on the member: nothing works then. */}
        <span className={`block size-1.5 rounded-full bg-info ${waiting ? "" : "motion-safe:animate-pulse"}`} />
      </span>
      <span className="min-w-0 truncate text-[11px] text-muted-foreground glass:text-caption">
        <span className="font-medium text-foreground">Now</span>
        <span aria-hidden> · </span>
        {nowText(line)}
      </span>
    </div>
  );
}

/** The Now line while a card waits: the turn is parked on the member, so no clock runs. */
export const WAITING_LINE = { label: "Waiting for you", seconds: null };

/** A card of the turn in the content column, beside the axis. */
function InsertRow({ insert }: { insert: TrailInsert }) {
  return (
    <div className="relative flex min-w-0" data-trail-insert={insert.key}>
      <span className={TRAIL_ICON_CELL} aria-hidden />
      <div className="mr-3 min-w-0 flex-1">{insert.node}</div>
    </div>
  );
}

// ─── The trail ─────────────────────────────────────────────────────────────

/** The header words: what the turn did so far, or the summary once it ends. */
function headerTitle(events: ToolEvent[], isActive: boolean, hasProse: boolean): string {
  if (!isActive) return trailSummary(events, hasProse);
  const done = events.filter((e) => e.status !== "running");
  return done.length > 0 ? trailSummary(done, hasProse) : "Working…";
}

export default function CodingTrail({
  toolEvents,
  progressLines,
  reasoningBlocks,
  narrationSegments,
  isActive,
  firstLine,
  phaseWord,
  answerStarted,
  evidenceFor,
  notice,
  build,
  inserts,
}: ThinkingContainerProps & {
  build: CodingTrailValue;
  /** The cards of the turn: each in its place in the timeline (`codingTrail.ts` `TrailInsert`). */
  inserts?: readonly TrailInsert[];
}) {
  // D1: open from the first render, and open again on a fresh mount. No effect ever opens it, and
  // it does not hang on a gate that came late: a late gate mounts this trail fresh.
  const [expanded, setExpanded] = useState(true);
  const waitingCards = (inserts ?? []).filter((i) => i.place.kind === "wait");
  const placed = (inserts ?? []).filter((i) => i.place.kind !== "wait");
  const waiting = waitingCards.length > 0;
  const [overrides, setOverrides] = useState<Record<string, boolean>>({});
  const hasProse = !!(reasoningBlocks?.some((b) => b.trim()) || narrationSegments?.some((s) => s.trim()));
  const hasContent = toolEvents.length > 0 || hasProse || progressLines.length > 0 || placed.length > 0;
  const timeline = useMemo(
    () => buildTimeline(reasoningBlocks ?? [], toolEvents, narrationSegments ?? []),
    [reasoningBlocks, toolEvents, narrationSegments],
  );
  const libraries = useMemo(() => librariesByStep(toolEvents), [toolEvents]);
  const ideOpen = useCanOpenInIde(build.pkg);
  const calm = !useContext(CardWaitsContext) && isActive;
  const tones = useMemo(() => failedTones(toolEvents, calm), [toolEvents, calm]);
  const undone = undoneSteps(toolEvents, tones);
  const title = headerTitle(toolEvents, isActive, hasProse);
  // Each placed card after the item that it follows (`anchorOf`), keyed by that item.
  const after = new Map<string, TrailInsert[]>();
  const slots: TimelineSlot[] = timeline.map((it) =>
    it.kind === "tool" ? { kind: "tool", event: it.event } : { kind: it.kind, blockIndex: it.blockIndex });
  for (const ins of placed) {
    if (ins.place.kind === "wait") continue;
    const at = anchorOf(slots, ins.place);
    after.set(at, [...(after.get(at) ?? []), ins]);
  }
  const insertRows = (anchor: string) => (after.get(anchor) ?? []).map((ins) => <InsertRow key={`i:${ins.key}`} insert={ins} />);
  const rows: ReactNode[] = [...insertRows("start")];
  timeline.forEach((item, i) => {
    const key = slotKey(slots[i]);
    if (item.kind === "reasoning") {
      if (item.text.trim()) {
        const live = isActive && item.blockIndex === (reasoningBlocks?.length ?? 0) - 1;
        rows.push(
          <ProseTimelineEntry
            key={key}
            text={item.text}
            live={live}
            icon={themedIcon("Brain")}
            iconClass={live ? "text-info" : "text-muted-foreground/50"}
          />,
        );
      }
    } else if (item.kind === "narration") {
      // A segment in the trail always came before a step, so it never streams here.
      if (item.text.trim()) rows.push(<ModelText key={key} text={item.text} />);
    } else {
      const event = item.event;
      const step = describeToolStep(event);
      const open = overrides[event.id] ?? codingStepOpens(event, step);
      const toggle = () => setOverrides((prev) => ({ ...prev, [event.id]: !open }));
      rows.push(
        hasCodingDetail(event, step) ? (
          <CodingStepRow key={key} event={event} open={open} onToggle={toggle} pkg={build.pkg} ideOpen={ideOpen} waiting={waiting} tone={tones.get(event.id)} />
        ) : (
          <ToolStepRow key={key} event={event} open={open} onToggle={toggle} tone={tones.get(event.id)} evidence={evidenceFor?.(event) ?? null} />
        ),
      );
      const libs = libraries.get(event.id);
      if (libs) rows.push(<LibrariesRow key={`l:${event.id}`} libs={libs} />);
    }
    rows.push(...insertRows(key));
  });

  const totalMs = useMemo(() => {
    if (isActive || toolEvents.length === 0) return null;
    const starts = toolEvents.map((t) => t.startedAt).filter((n): n is number => n !== undefined);
    const ends = toolEvents.map((t) => t.endedAt).filter((n): n is number => n !== undefined);
    return starts.length && ends.length ? Math.max(...ends) - Math.min(...starts) : null;
  }, [isActive, toolEvents]);

  return (
    <StepsOpenContext.Provider value={calm}>
    <div
      className="my-2 overflow-hidden rounded-lg border border-border/40 bg-card/30 glass:rounded-[10px] glass:border-transparent glass:bg-secondary/50"
      data-trail=""
      data-trail-coding=""
    >
      <button
        type="button"
        onClick={() => setExpanded((o) => !o)}
        disabled={!hasContent}
        aria-expanded={hasContent ? expanded : undefined}
        data-trail-head=""
        className="flex w-full min-w-0 items-center py-2 pr-3 text-left transition-colors hover:bg-secondary/40 disabled:cursor-default"
      >
        <span data-trail-icon="" className={TRAIL_ICON_CELL}>
          {undone > 0 ? (
            <AppIcon name="X" className="text-destructive" size={14} strokeWidth={2} />
          ) : isActive ? (
            <AppIcon name="Code" className="text-info" size={14} strokeWidth={1.5} />
          ) : (
            <AppIcon name="Check" className="text-success" size={14} strokeWidth={2} />
          )}
        </span>
        <span className="flex min-w-0 flex-1 items-center gap-2">
          <span title={title} className={`min-w-0 truncate text-xs font-medium glass:text-label ${isActive ? "chat-shimmer-text glass:glass-shimmer-text" : "text-muted-foreground"}`}>
            {title}
          </span>
          {undone > 0 && <span data-trail-undone="" className="shrink-0 text-[10px] text-destructive">{undoneWords(undone)}</span>}
          {totalMs !== null && (
            <span data-step-duration="" className="shrink-0 text-[10px] tabular-nums text-muted-foreground">{durationWord(totalMs)}</span>
          )}
          {hasContent && (
            <span className="ml-auto flex shrink-0 text-muted-foreground" aria-hidden>
              <AppIcon name="ChevronDown" size={12} className={`transition-transform ${expanded ? "rotate-180" : ""}`} />
            </span>
          )}
        </span>
      </button>

      <div role="status" aria-live="polite" data-trail-status="">
        {isActive && notice && (
          <div data-trail-notice="" className="-mt-1 flex min-w-0 pb-2 pr-3">
            <span className={TRAIL_ICON_CELL} aria-hidden />
            <span className="min-w-0 flex-1 break-words text-[11px] leading-relaxed text-muted-foreground glass:text-caption">{notice}</span>
          </div>
        )}
      </div>

      {hasContent && (
        // No height cap: the steps are the transcript, as in Copilot, and the chat scrolls them.
        // Closed, the body stays mounted and only hides, so a card keeps what the member did in it.
        <div data-trail-body="" hidden={!expanded} className="chat-fade-in border-t border-border/40">
          <div className="relative py-2.5">
            <div className={`absolute ${TRAIL_AXIS} bottom-2 top-2 w-px bg-secondary/60`} aria-hidden="true" />
            <div className="space-y-2.5">
              {/* ONE flat list, each element keyed: a card that moves to a new place when a step
                  arrives is reordered, never remounted. */}
              {rows}
            </div>
          </div>
        </div>
      )}

      {isActive && (
        <NowRow events={toolEvents} answerStarted={answerStarted} phaseWord={phaseWord} firstLine={firstLine} waiting={waiting} />
      )}
      {/* A card that waits on the member has ONE place: the foot of the trail, open or closed. The
          step that asked is the last row while the run waits. It stays in view, the pin finds it,
          and a toggle of the trail never remounts it. */}
      {waitingCards.length > 0 && (
        <div data-trail-waiting="" className="space-y-2 border-t border-border/40 py-2">
          {waitingCards.map((ins) => <InsertRow key={ins.key} insert={ins} />)}
        </div>
      )}
    </div>
    </StepsOpenContext.Provider>
  );
}
