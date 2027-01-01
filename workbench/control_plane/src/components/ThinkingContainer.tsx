"use client";

/**
 * ThinkingContainer — VS Code Copilot Chat-style "working" group.
 *
 * Groups the entire working phase of one assistant turn into a single
 * collapsible container with a vertical timeline connecting each step.
 *
 * Visual design mirrors VS Code's chatThinkingContentPart:
 *   • Vertical connecting line with Lucide line-art icons per step
 *     (Brain, BookOpen, Terminal, Search, SquarePen, GitBranch, Wrench)
 *   • Git-tree style sub-timeline for sub-agent tool calls
 *   • Timing info
 *   • Auto-expand during active streaming, auto-collapse on completion
 *
 * Every chat surface draws its trail here: `/chat`, and the Projects, Tasks
 * and email rails, which all mount the shared `AgentChat`. A step's words come
 * from `lib/toolSteps.ts` ("Ran a script in the sandbox", "Created a task"),
 * the one place a tool name becomes a sentence. Fence: `toolSteps.test.ts`.
 *
 * A READ's receipt draws HERE, under the step that made it, and nowhere
 * after the answer (spec `projects_ai_chat.md` §24 rule 2, owner
 * 2026-10-08). The caller hands each step's receipt in through
 * `evidenceFor`, and `lib/chatPlacement.ts` decides which tools are reads.
 * A step with a receipt is closed by default, and it shows its chevron, so a
 * member can see there is something to open.
 *
 * Patterns sourced from VS Code Copilot Chat UI study —
 * see project-docs/spec_chat_ux.md.
 */

import { CardWaitsContext, StepsOpenContext } from "@/lib/cardWaits";
import { failedTones, failedWords, undoneSteps, undoneWords, type FailedTone } from "@/lib/stepTone";
import AppIcon, { themedIcon } from "@/components/Icon";
import type { ThemedIcon } from "@/components/Icon";
import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ToolEvent } from "@/components/MarkdownMessage";
import MarkdownImage from "@/components/MarkdownImage";
import { InStepContext } from "@/components/ToolCardShell";
import Button from "@/components/ui/Button";
import EntityPill from "@/components/ui/EntityPill";
import { agentName } from "@/lib/agentName";
import { fieldSpec } from "@/lib/cardFields";
import { markdownUrlTransform } from "@/lib/markdownMedia";
import { FIRST_STEP } from "@/lib/runStatus";
import { WRITING_STEP } from "@/lib/runStep";
import rehypeStreamCaret from "@/lib/streamCaret";
import { TRAIL_AXIS, TRAIL_ICON_CELL, trailBodySize } from "@/lib/trailLayout";
import { StudioStepDetail } from "@/components/studio/StudioStepDetail";
import { memberLineOf } from "@/lib/cardOutcomes";
import { withoutFrame } from "@/lib/readout";
import {
  parseRunResult, runningLine, tokenizePython, withoutRefMarker,
  type PyToken, type RunView,
} from "@/lib/computeRun";
import { argFields, needsClamp } from "@/lib/toolArgs";
import {
  COMMAND_CAP,
  capOutput,
  commandOf,
  describeToolStep,
  isProfileGroup,
  profileGroupLabel,
  scriptOf,
  splitAgentLabel,
  startsOpen as stepStartsOpen,
  type StepKind,
  type StepStatus,
  type ToolStep,
} from "@/lib/toolSteps";
import { useMilestoneProbe } from "@/app/projects/lib/milestoneProbe";

export interface ThinkingContainerProps {
  toolEvents: ToolEvent[];
  progressLines: string[];
  /** Sequential reasoning blocks — each rendered as its own timeline entry. */
  reasoningBlocks?: string[];
  /** Narration message segments (Phase 3b) — real assistant text emitted before
   *  the final answer segment, interleaved with tools via each tool's
   *  segmentCutoff. Empty for id-less runtimes (which use the reasoning fold). */
  narrationSegments?: string[];
  isActive: boolean;
  /** CS-1: the turn was just sent and nothing has come back. The header then says `FIRST_STEP`. */
  firstLine?: boolean;
  /** CS-3b: the fixed words of the server's phase. They take the place of `FIRST_STEP`, and a real step takes both over. */
  phaseWord?: string;
  /**
   * SBX-21c (`agent_sandbox.md` §12.11 decision 3): a quiet step runs. While the turn works, the
   * header then says only `QUIET_HEADER`: no step, no reasoning tail and no phase. The run row
   * holds the one line of the step, so the trail adds no second one.
   */
  quietStep?: boolean;
  /** CS-1: answer text has started, so the header never says that Mira still reads the message. */
  answerStarted?: boolean;
  /**
   * The receipt of a read, drawn inside its step when the step is open
   * (§24 rule 2). Null for a step with none. `MessageBubble` supplies it
   * from the card files, so this component names no tool.
   */
  evidenceFor?: (event: ToolEvent) => React.ReactNode | null;
  /**
   * HRD-6: the line of a slow step ("This is a large read …"). It draws under
   * the header, which names the running step, while the turn works. Open or
   * closed, the member sees it.
   */
  notice?: string | null;
}

/**
 * Whether a trail starts open. The product leaves it false: a trail starts
 * closed, and only the member opens it (owner, 2026-11-03). A test of the
 * open body wraps its tree in `true`.
 */
export const TrailStartsOpen = createContext(false);

// ─── Step kinds ─────────────────────────────────────────────────────────────

/** Icon key used to look up the Lucide component from the icon map. */
type IconKey = "brain" | "book" | "search" | "edit" | "terminal" | "branch" | "wrench";

/** The glyph of a step line in the trail (task 5843): the one of the live
 *  list in `MarkdownMessage`, so a step line never looks like a read step. */
const STEP_LINE_ICON: ThemedIcon = themedIcon("CornerDownRight");

/** Map icon keys to their Lucide line-art components. */
const ICON_MAP: Record<IconKey, ThemedIcon> = {
  brain: themedIcon("Brain"),
  book: themedIcon("BookOpen"),
  search: themedIcon("Search"),
  edit: themedIcon("SquarePen"),
  terminal: themedIcon("Terminal"),
  branch: themedIcon("GitBranch"),
  wrench: themedIcon("Wrench"),
};

/** The icon on the axis says WHAT a step does. Its colour says WHERE it is
 *  (see {@link STATUS_INK}), so a kind carries no hue of its own. */
export const KIND_ICON: Record<StepKind, IconKey> = {
  read: "book",
  edit: "edit",
  search: "search",
  run: "terminal",
  delegate: "branch",
  think: "brain",
  other: "wrench",
};

/** A step's status, as ink. Semantic tokens: a status is information. */
export const STATUS_INK: Record<StepStatus, string> = {
  running: "text-info",
  done: "text-muted-foreground",
  failed: "text-destructive",
};

/** Render a Lucide icon for a given icon key, sized for the timeline axis. */
export function TimelineIcon({ iconKey, className }: { iconKey: IconKey; className?: string }) {
  const Icon = ICON_MAP[iconKey];
  return <Icon className={className} size={14} strokeWidth={1.5} />;
}

// ─── Timeline prose (reasoning + narration) ────────────────────────────────
// Reasoning blocks (chain-of-thought) and narration segments (Phase 3b real
// assistant text before the answer) render as the same compact markdown; only
// the axis icon differs (Brain vs BookOpen).

export const PROSE_MD_COMPONENTS = {
  p: ({ children }: { children?: React.ReactNode }) => <p className="my-1">{children}</p>,
  code: ({ className, children, ...props }: { className?: string; children?: React.ReactNode }) => {
    const inline = !className;
    return inline ? (
      <code className="bg-secondary/80 text-foreground text-[10.5px] px-1 py-0.5 rounded" {...props}>{children}</code>
    ) : (
      <code className={`block bg-secondary/80 text-foreground text-[10.5px] p-2 rounded overflow-x-auto ${className || ""}`} {...props}>{children}</code>
    );
  },
  pre: ({ children }: { children?: React.ReactNode }) => <pre className="bg-card/80 rounded-md overflow-x-auto my-1.5">{children}</pre>,
  ul: ({ children }: { children?: React.ReactNode }) => <ul className="list-disc list-inside my-1 space-y-0.5">{children}</ul>,
  ol: ({ children }: { children?: React.ReactNode }) => <ol className="list-decimal list-inside my-1 space-y-0.5">{children}</ol>,
  li: ({ children }: { children?: React.ReactNode }) => <li className="text-[11px]">{children}</li>,
  strong: ({ children }: { children?: React.ReactNode }) => <strong className="text-foreground font-semibold">{children}</strong>,
  em: ({ children }: { children?: React.ReactNode }) => <em className="italic">{children}</em>,
  blockquote: ({ children }: { children?: React.ReactNode }) => <blockquote className="border-l-2 border-border pl-2 my-1 text-muted-foreground">{children}</blockquote>,
  a: ({ href, children }: { href?: string; children?: React.ReactNode }) => <a href={href} className="text-primary underline" target="_blank" rel="noopener">{children}</a>,
  h1: ({ children }: { children?: React.ReactNode }) => <h1 className="text-[13px] font-bold text-foreground mt-2 mb-1">{children}</h1>,
  h2: ({ children }: { children?: React.ReactNode }) => <h2 className="text-[12px] font-semibold text-foreground mt-1.5 mb-1">{children}</h2>,
  // Reasoning is agent text too: a remote image loads only on a click.
  // The container has no session, so a workspace-relative path stays as it
  // is and does not resolve through the file proxy (as before the gate).
  img: ({ src, alt, title }: { src?: unknown; alt?: unknown; title?: unknown }) => (
    <MarkdownImage src={src} alt={alt} title={title} className="my-1 max-h-48 max-w-full rounded border border-border/50 object-contain" />
  ),
};

/** One prose entry (reasoning or narration) on the timeline axis. */
export function ProseTimelineEntry({
  text, live, icon: Icon, iconClass, textClass = "text-[11.5px] text-muted-foreground",
}: {
  text: string;
  live: boolean;
  icon: ThemedIcon;
  iconClass: string;
  /** The size and ink of the words. The coding trail draws the model's words in the chat's ink (STU-CHAT D2). */
  textClass?: string;
}) {
  return (
    <div className="relative flex min-w-0">
      {/* The trail's one icon column (`lib/trailLayout.ts`). */}
      <span data-trail-icon="" className={`${TRAIL_ICON_CELL} relative z-10 mt-[0.3rem]`}>
        <Icon className={iconClass} size={14} strokeWidth={1.5} />
      </span>
      <div className={`flex-1 min-w-0 mr-3 ${textClass} leading-relaxed`}>
        {/* The caret goes inside the last line of words (`lib/streamCaret.ts`).
            A span after the Markdown started a line of its own: a lone "|". */}
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          rehypePlugins={live ? [rehypeStreamCaret] : []}
          urlTransform={markdownUrlTransform}
          components={PROSE_MD_COMPONENTS}
        >
          {text}
        </ReactMarkdown>
      </div>
    </div>
  );
}

// ─── Interleaved timeline (VS Code chatThinkingContentPart parity) ─────────

export type TimelineItem =
  | { kind: "reasoning"; text: string; blockIndex: number }
  | { kind: "narration"; text: string; blockIndex: number }
  | { kind: "tool"; event: ToolEvent; toolIndex: number };

/**
 * Merge narration segments, reasoning blocks and tool events into one
 * chronological list.  Each tool carries two independent anchors:
 *   • reasoningCutoff — # of reasoning blocks that existed when it started
 *   • segmentCutoff   — # of narration segments that existed when it started
 * Blocks/segments below the respective cutoff precede the tool.  The two
 * channels advance independently so reasoning and narration keep their own
 * chronology relative to the tools.
 *
 * Narration segments (Phase 3b) are the real assistant text before the answer;
 * reasoning blocks are chain-of-thought.  For id-less runtimes narrationSegments
 * is empty and this degrades to the original reasoning-only interleave (legacy
 * events without a cutoff sort after everything — the previous rendering order —
 * so old persisted messages still display correctly).
 */
export function buildTimeline(
  reasoningBlocks: string[],
  toolEvents: ToolEvent[],
  narrationSegments: string[] = [],
): TimelineItem[] {
  const items: TimelineItem[] = [];
  let r = 0;
  let s = 0;
  toolEvents.forEach((event, toolIndex) => {
    const rCut = event.reasoningCutoff ?? Number.POSITIVE_INFINITY;
    const sCut = event.segmentCutoff ?? Number.POSITIVE_INFINITY;
    while (s < narrationSegments.length && s < sCut) {
      items.push({ kind: "narration", text: narrationSegments[s], blockIndex: s });
      s++;
    }
    while (r < reasoningBlocks.length && r < rCut) {
      items.push({ kind: "reasoning", text: reasoningBlocks[r], blockIndex: r });
      r++;
    }
    items.push({ kind: "tool", event, toolIndex });
  });
  while (s < narrationSegments.length) {
    items.push({ kind: "narration", text: narrationSegments[s], blockIndex: s });
    s++;
  }
  while (r < reasoningBlocks.length) {
    items.push({ kind: "reasoning", text: reasoningBlocks[r], blockIndex: r });
    r++;
  }
  return items;
}

// ─── Shell syntax highlighting (VS Code terminal colours) ──────────────────

const POWERSHELL_KEYWORDS = new Set([
  "Select-Object", "Where-Object", "ForEach-Object", "Sort-Object",
  "Group-Object", "Measure-Object", "Write-Host", "Write-Output",
  "Get-ChildItem", "Get-Content", "Set-Content", "Invoke-WebRequest",
  "ConvertFrom-Json", "ConvertTo-Json", "ForEach-Object",
  "Start-Process", "Stop-Process", "Get-Process",
  "Test-Path", "New-Item", "Remove-Item",
  "Copy-Item", "Move-Item", "Rename-Item",
]);

/** Tokenize a shell command into syntax-highlighted spans. */
export function highlightCommand(cmd: string): React.ReactNode[] {
  const parts = cmd.split(/(\||&&|\|\||;|>>|>|<|2>&1)/g);
  return parts.map((part, i) => {
    if (/^(\||&&|\|\||;|>>|>|<|2>&1)$/.test(part.trim())) {
      return <span key={i} className="text-term-muted mx-0.5">{part}</span>;
    }
    return <span key={i}>{tokenizeSegment(part, i === 0)}</span>;
  });
}

function tokenizeSegment(segment: string, isFirst: boolean): React.ReactNode[] {
  const tokens = segment.match(/(?:[^\s"']+|"[^"]*"|'[^']*')+/g) || [segment];
  return tokens.map((token, j) => {
    const first = isFirst && j === 0;
    if (/^["'].*["']$/.test(token))
      return <span key={j} className="text-term-string">{token} </span>;
    if (/^--?[a-zA-Z]/.test(token))
      return <span key={j} className="text-term-flag">{token} </span>;
    if (/[\/\\]/.test(token) && !/^[0-9]+$/.test(token))
      return <span key={j} className="text-term-path">{token} </span>;
    if (/^[0-9]+(\.[0-9]+)?$/.test(token))
      return <span key={j} className="text-term-number">{token} </span>;
    if (first)
      return <span key={j} className="text-term-command font-medium">{token} </span>;
    if (POWERSHELL_KEYWORDS.has(token))
      return <span key={j} className="text-term-keyword">{token} </span>;
    return <span key={j} className="text-term-fg">{token} </span>;
  });
}

// ─── One step on the trail ──────────────────────────────────────────────────

/** The word a screen reader hears, and the word a failed step shows. */
export const STATUS_WORD: Record<StepStatus, string> = {
  running: "running",
  done: "done",
  failed: "didn't work",
};

/** "Output cut at 4,000 characters" under a long output, so a cut is visible. */
function CutNote({ cut }: { cut: number }) {
  if (cut <= 0) return null;
  return (
    <div className="mt-1 text-[10px] text-term-muted">
      {cut.toLocaleString()} more characters not shown
    </div>
  );
}

/** The seconds a running step has run, redrawn each second (SBX-UX1). */
export function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

const PY_CLASS: Record<PyToken["cls"], string> = {
  comment: "text-term-muted",
  string: "text-term-string",
  keyword: "text-term-keyword",
  number: "text-term-number",
  plain: "text-term-fg",
};

/** A Python script with its marks. It keeps each line break. */
export function highlightPython(code: string): React.ReactNode[] {
  return code.split("\n").map((line, i, all) => (
    <span key={i}>
      {tokenizePython(line).map((t, j) => (
        <span key={j} className={PY_CLASS[t.cls]}>{t.text}</span>
      ))}
      {i < all.length - 1 ? "\n" : null}
    </span>
  ));
}

/** The output of a run: stdout, stderr, the fixed notes, the exit code, the files. */
function RunOutputView({ view }: { view: RunView }) {
  if (view.kind === "refused") {
    return (
      <div data-run-refusal={view.refusal} className="text-destructive whitespace-pre-wrap break-words leading-snug">
        {view.text}
      </div>
    );
  }
  if (view.kind === "text") {
    const out = capOutput(view.text);
    return (
      <div data-step-output="" className="text-term-output whitespace-pre-wrap break-all max-h-64 overflow-y-auto leading-snug">
        {out.text}
        <CutNote cut={out.cut} />
      </div>
    );
  }
  const { out } = view;
  const stdout = capOutput(out.stdout);
  const stderr = capOutput(out.stderr);
  return (
    <div className="space-y-1">
      {stdout.text && (
        <div data-step-output="" className="text-term-output whitespace-pre-wrap break-all max-h-64 overflow-y-auto leading-snug">
          {stdout.text}
          <CutNote cut={stdout.cut} />
        </div>
      )}
      {stderr.text && (
        <div data-step-stderr="" className="text-destructive whitespace-pre-wrap break-all max-h-40 overflow-y-auto leading-snug">
          {stderr.text}
          <CutNote cut={stderr.cut} />
        </div>
      )}
      {out.truncated && <div className="text-[10px] text-term-muted">Output cut in the middle</div>}
      {out.notes.map((n) => (
        <div key={n} data-run-note="" className="text-destructive whitespace-pre-wrap leading-snug">{n}</div>
      ))}
      {out.exitCode !== null && (
        <div data-run-exit="" className="text-[10px] text-term-muted">exit code {out.exitCode}</div>
      )}
      {out.files.length > 0 && (
        <div data-run-files="" className="flex flex-wrap gap-1.5 pt-0.5">
          {out.files.map((f) => {
            // A plain chip, never a link: the result names the last segment of
            // the saved file only, and `write_artifact` may move it into the
            // chat's own folder. The full path is not known here, so a link
            // could fail to open. The file card of the chat opens the file.
            return (
              <span
                key={f.name}
                data-run-file={f.name}
                className="inline-flex items-center gap-1 rounded border border-term-fg/20 px-1.5 py-px text-[10px] text-term-fg"
              >
                <AppIcon name="FileText" size={10} />
                {f.name}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** The terminal a script step expands into: the command, then its output. */
function RunDetail({ event, step, running, dur }: { event: ToolEvent; step: ToolStep; running: boolean; dur?: number }) {
  const python = step.terminal === "python";
  const view = parseRunResult(event.result);
  const out = !python && event.result && !view ? capOutput(withoutFrame(String(event.result))) : null;
  const now = useNow(running);
  // A script that the call holds, never a guess from the tool name.
  const script = python || step.terminal ? scriptOf(event.args) : commandOf(event.args, event.name);
  // A running row opens by itself, so a long script body must not draw whole.
  const cmd = script ? capOutput(script, COMMAND_CAP) : null;
  return (
    <div className="rounded-md bg-term-bg border border-term-fg/10 overflow-hidden">
      <div className="px-2.5 pt-1.5 pb-2.5 font-mono text-[11px] leading-relaxed">
        {cmd && (
          <div className="flex items-baseline gap-2 mb-1.5">
            <span className="text-term-prompt shrink-0 select-none font-medium">{python ? ">>>" : "$"}</span>
            <div
              data-step-command=""
              className={`flex-1 min-w-0 text-term-fg font-mono text-[11px] leading-relaxed max-h-40 overflow-y-auto ${
                python ? "whitespace-pre-wrap break-words" : "break-all"
              }`}
            >
              {python ? highlightPython(cmd.text) : highlightCommand(cmd.text)}
              <CutNote cut={cmd.cut} />
            </div>
            {dur !== undefined && !running && (
              <span className="text-[10px] text-term-muted font-mono shrink-0">{dur}ms</span>
            )}
          </div>
        )}
        {running && (
          <div data-run-live="" className="text-term-running animate-pulse">
            {runningLine(event.startedAt, now, python ? "a Python script" : "a script")}
          </div>
        )}
        {!running && view && <RunOutputView view={view} />}
        {!running && out && (
          <div
            data-step-output=""
            className="text-term-output whitespace-pre-wrap break-all max-h-64 overflow-y-auto leading-snug"
          >
            {out.text}
            <CutNote cut={out.cut} />
          </div>
        )}
        {running && !python && event.result ? (
          <div
            data-step-output=""
            className="text-term-output whitespace-pre-wrap break-all max-h-64 overflow-y-auto leading-snug"
          >
            {capOutput(withoutRefMarker(withoutFrame(String(event.result)))).text}
          </div>
        ) : null}
      </div>
    </div>
  );
}

/**
 * A value that may be long: wrapped, in the trail's own type, and never cut.
 * Past three lines it opens clamped, with a "Show more" toggle that a
 * keyboard reaches (owner report, 2026-10-09). `needsClamp` in
 * `lib/toolArgs.ts` decides, so a test reaches the rule without a DOM.
 */
export function ClampText({ text, clamp }: { text: string; clamp: boolean }) {
  const [more, setMore] = useState(false);
  // The flag is a count of characters, and a wide pane can fit 300 of them
  // in three lines. So the browser measures as well: a clamped value that
  // fits needs no toggle, because "Show more" would show nothing more.
  const [fits, setFits] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!clamp || more || !el) return;
    const check = () => setFits(el.scrollHeight <= el.clientHeight + 1);
    check();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(check);
    watch.observe(el);
    return () => watch.disconnect();
  }, [clamp, more, text]);
  const clamped = clamp && !more;
  return (
    <div className="min-w-0">
      <div
        ref={ref}
        data-step-value=""
        {...(clamped ? { "data-clamped": "" } : {})}
        className={`whitespace-pre-wrap break-words [overflow-wrap:anywhere] ${clamped ? "line-clamp-3" : ""}`}
      >
        {text}
      </div>
      {clamp && (more || !fits) && (
        <Button
          variant="text"
          size="none"
          layout=""
          aria-expanded={more}
          onClick={() => setMore((m) => !m)}
          className="mt-0.5 text-[10px] underline-offset-2 hover:underline"
        >
          {more ? "Show less" : "Show more"}
        </Button>
      )}
    </div>
  );
}

/** Any other step expands into its arguments and its result. */
function ArgsDetail({ event, step, dur }: { event: ToolEvent; step: ToolStep; dur?: number }) {
  // HRD-7: a card outcome shows its head only. Its next step is for the model.
  const out = event.result ? capOutput(memberLineOf(withoutFrame(String(event.result))), 2000) : null;
  // Each key in product words (`fieldSpec`, the one map of a key to its
  // label), and each value in full. The keys that the row already shows are
  // left out.
  const fields = argFields(event.args, (k) => fieldSpec(k).label, step.shownKeys);
  // Nothing to show: no empty box. A hand-off that runs has its task in the
  // row, and no duration or result yet (review round 1).
  if (fields.length === 0 && dur === undefined && !out) return null;
  return (
    <div className="rounded-md border-l-2 border-border bg-card/40 px-2.5 py-1.5 min-w-0">
      {dur !== undefined && (
        <div className="flex">
          <span className="text-[10px] text-muted-foreground tabular-nums ml-auto shrink-0">{dur}ms</span>
        </div>
      )}
      {fields.length > 0 && (
        <dl data-step-args="" className="text-[11px] leading-relaxed space-y-1 min-w-0">
          {fields.map((f) => (
            <div key={f.key} className="min-w-0">
              <dt className="text-[10px] text-muted-foreground">{f.label}</dt>
              <dd className="text-foreground min-w-0">
                {f.hidden ? (
                  <span className="text-muted-foreground italic">Hidden</span>
                ) : (
                  <ClampText text={f.text} clamp={f.clamp} />
                )}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {out && (
        <pre
          data-step-output=""
          className="text-[10px] text-muted-foreground font-mono mt-1 whitespace-pre-wrap break-all max-h-48 overflow-y-auto"
        >
          {out.text}
          <CutNote cut={out.cut} />
        </pre>
      )}
    </div>
  );
}

/** The status of a step in words. Only a failed step shows them: see `lib/stepTone.ts`. */
export function StepStatusWord({ status, tone }: { status: StepStatus; tone?: FailedTone }) {
  if (status !== "failed") return <span className="sr-only">{STATUS_WORD[status]}</span>;
  return (
    <span data-failed-tone={tone ?? "red"} className={`text-[10px] shrink-0 ${tone ? "text-muted-foreground" : "text-destructive"}`}>
      {failedWords(tone)}
    </span>
  );
}

/** A hand-off's own steps, as a branch under the step that asked. */
function SubAgentSteps({ event }: { event: ToolEvent }) {
  const said = event.subAgentText ? capOutput(event.subAgentText, 2000) : null;
  const tones = failedTones(event.subAgentTools ?? [], useContext(StepsOpenContext));
  return (
    <div className="mt-1.5 ml-3 relative">
      <div className="absolute left-[-12px] top-0 bottom-0 w-px bg-border" />
      <div className="absolute left-[-12px] top-3 w-[12px] h-px bg-border" />
      <div className="flex items-center gap-1.5 text-[10px] mb-1 min-w-0">
        <AppIcon name="GitBranch" className="text-muted-foreground shrink-0" size={12} strokeWidth={1.5} />
        <span className="text-foreground font-medium truncate">{agentName(event.subAgentName ?? "")}</span>
        {event.subAgentActive && (
          <span className="text-[10px] text-info animate-pulse shrink-0">working</span>
        )}
      </div>
      {event.subAgentText && (
        <pre className="text-muted-foreground whitespace-pre-wrap break-all font-mono text-[10px] leading-relaxed mb-1.5 max-h-24 overflow-y-auto bg-secondary/40 rounded px-2 py-1 border border-border/40">
          {said?.text}
          {/* A cut says so (owner report, 2026-10-09): never a silent end. */}
          <CutNote cut={said?.cut ?? 0} />
        </pre>
      )}
      {event.subAgentTools && event.subAgentTools.length > 0 && (
        <div className="relative ml-2">
          <div className="absolute left-[6px] top-1 bottom-1 w-px bg-border/70" aria-hidden="true" />
          <ul className="space-y-1">
          {event.subAgentTools.map((st) => {
            const step = describeToolStep(st);
            const tone = tones.get(st.id);
            const red = step.status === "failed" && !tone;
            return (
              <li key={st.id} className="relative flex items-start gap-2 min-w-0" data-step-status={step.status}>
                <div className="absolute left-[6px] top-[8px] w-[8px] h-px bg-border/70" aria-hidden="true" />
                <span className={`shrink-0 mt-0.5 ml-[14px] ${tone ? STATUS_INK.done : STATUS_INK[step.status]}`}>
                  <TimelineIcon iconKey={KIND_ICON[step.kind]} />
                </span>
                <span className={`text-[11px] min-w-0 truncate ${red ? "text-destructive" : step.status === "running" ? "chat-shimmer-text" : "text-foreground"}`}>
                  {step.label}
                </span>
                <StepStatusWord status={step.status} tone={tone} />
                {st.result && step.status !== "running" && (
                  // One line, and an ellipsis where it stops: `truncate`,
                  // never a silent cut. The tooltip holds the rest.
                  <span
                    title={capOutput(memberLineOf(withoutFrame(String(st.result)))).text}
                    className="text-[10px] text-muted-foreground font-mono truncate min-w-0"
                  >
                    {capOutput(memberLineOf(withoutFrame(String(st.result))), 400).text}
                  </span>
                )}
              </li>
            );
          })}
          </ul>
        </div>
      )}
    </div>
  );
}

/**
 * One tool call on the trail: a one-line row that says what the step did
 * ("Ran a script in the sandbox", "Asked email-assistant", "Created a task"),
 * with its status, and a detail that opens below it.
 *
 * Controlled: the container owns `open`, so a test can render either state.
 * Exported for `toolSteps.test.ts`.
 */
export function ToolStepRow({
  event,
  open,
  onToggle,
  evidence,
  tone,
}: {
  event: ToolEvent;
  open: boolean;
  onToggle?: () => void;
  /** Set when the step failed and is not red (`failedTones`). */
  tone?: FailedTone;
  /** The read's receipt (§24 rule 2). It replaces the raw arguments and
   *  output in the detail. */
  evidence?: React.ReactNode | null;
}) {
  const step = describeToolStep(event);
  const agentWords = splitAgentLabel(step);
  const running = step.status === "running";
  const failed = step.status === "failed" && !tone;
  const dur = event.endedAt && event.startedAt ? event.endedAt - event.startedAt : undefined;
  const hasSubAgent = !!(event.subAgentName && (event.subAgentTools?.length || event.subAgentText));
  const hasEvidence = evidence != null && !running;
  // A receipt can hold state the member made (a deleted pattern, an archived
  // mail). Once opened, it stays mounted and only hides, so closing the step
  // does not undo what the member did (review round 1).
  const [kept, setKept] = useState(open);
  if (open && !kept) setKept(true);
  return (
    <div
      className="relative flex min-w-0"
      data-step-status={step.status}
      data-step-kind={step.kind}
      {...(hasEvidence ? { "data-step-has-evidence": "" } : {})}
    >
      {/* The icon on the axis: what the step does, inked by where it is. It
          sits in the trail's one icon column, the same cell as the header's
          (`lib/trailLayout.ts`), so the two cannot drift apart. */}
      <span data-trail-icon="" className={`${TRAIL_ICON_CELL} relative z-10 mt-[0.3rem]`}>
        <TimelineIcon
          iconKey={KIND_ICON[step.kind]}
          className={running ? `${STATUS_INK.running} drop-shadow-[0_0_4px_currentColor]` : tone ? STATUS_INK.done : STATUS_INK[step.status]}
        />
      </span>

      <div className="flex-1 mr-3 min-w-0">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          className="w-full flex items-baseline gap-1.5 text-left group/tool min-w-0"
        >
          {/* The words keep their width and the target gives way: in a
              narrow rail "Ran a script in …" said less than the command. */}
          {/* A hand-off names its agent as a chip: "Asked [Email assistant]". */}
          {agentWords ? (
            <span className="flex items-baseline gap-1 min-w-0">
              <span
                className={`text-[11.5px] shrink-0 glass:text-footnote ${
                  running ? "chat-shimmer-text glass:glass-shimmer-text" : failed ? "text-destructive" : "text-foreground"
                }`}
              >
                {agentWords.lead}
              </span>
              <EntityPill kind="agent" label={agentWords.agent} />
            </span>
          ) : (
            <span
              className={`text-[11.5px] truncate glass:text-footnote ${step.target ? "flex-none max-w-[75%]" : "min-w-0"} ${
                running ? "chat-shimmer-text glass:glass-shimmer-text" : failed ? "text-destructive" : "text-foreground"
              }`}
            >
              {step.label}
            </span>
          )}
          {step.target && (
            <span className="text-[11px] font-mono truncate min-w-0 px-1 py-px rounded bg-secondary/60 border border-border/40 text-muted-foreground glass:text-caption">
              {step.target}
            </span>
          )}
          <StepStatusWord status={step.status} tone={tone} />
          {dur !== undefined && dur > 1000 && (
            <span data-step-duration="" className="text-[10px] text-muted-foreground tabular-nums shrink-0">{(dur / 1000).toFixed(1)}s</span>
          )}
          {/* A step that holds a receipt shows its chevron at rest: the
              member needs to see that it opens. */}
          <span
            className={`ml-auto shrink-0 text-muted-foreground text-[10px] transition-opacity ${
              hasEvidence ? "opacity-70 group-hover/tool:opacity-100" : "opacity-0 group-hover/tool:opacity-100"
            }`}
          >
            <AppIcon name="ChevronDown" size={12} className={`transition-transform ${open ? "rotate-180" : ""}`} />
          </span>
        </button>

        {/* What a hand-off asked its agent: the most useful text of the
            step, so it shows open or closed, wrapped, and never cut. */}
        {step.description && (
          <div data-step-description="" className="mt-0.5 text-[11px] text-muted-foreground leading-relaxed min-w-0">
            <ClampText text={step.description} clamp={needsClamp(step.description)} />
          </div>
        )}

        {hasEvidence && (open || kept) && (
          <div data-step-evidence="" hidden={!open} className="mt-1 min-w-0">
            <InStepContext.Provider value={true}>{evidence}</InStepContext.Provider>
          </div>
        )}
        {open && !hasEvidence && step.plain && (step.check || step.files) && (
          <div className="mt-1 min-w-0">
            <StudioStepDetail step={step} />
          </div>
        )}
        {open && !hasEvidence && !step.plain && (
          <div className="mt-1 min-w-0">
            {step.kind === "run" || step.terminal ? (
              <RunDetail event={event} step={step} running={running} dur={dur} />
            ) : (
              <ArgsDetail event={event} step={step} dur={dur} />
            )}
            {hasSubAgent && <SubAgentSteps event={event} />}
          </div>
        )}
        {open && hasEvidence && hasSubAgent && <SubAgentSteps event={event} />}
      </div>
    </div>
  );
}

/**
 * The title of a finished trail, VS Code style ("Ran 3 scripts, read 2 items"),
 * counted by step kind. The coding trail of a build thread reads it too.
 */
export function trailSummary(toolEvents: ToolEvent[], hasProse: boolean): string {
  if (toolEvents.length === 0) {
    return hasProse
      ? "Thought through the approach"
      : "Finished thinking";
  }
  if (toolEvents.length === 1) return describeToolStep(toolEvents[0]).label;
  if (isProfileGroup(toolEvents)) return profileGroupLabel(toolEvents);
  const counts = new Map<StepKind, number>();
  for (const t of toolEvents) {
    const k = describeToolStep(t).kind;
    counts.set(k, (counts.get(k) ?? 0) + 1);
  }
  const PHRASE: Record<StepKind, [string, string]> = {
    run: ["ran 1 script", "ran {n} scripts"],
    read: ["read 1 item", "read {n} items"],
    search: ["ran 1 search", "ran {n} searches"],
    edit: ["made 1 change", "made {n} changes"],
    delegate: ["asked 1 agent", "asked {n} agents"],
    think: ["made 1 plan step", "made {n} plan steps"],
    other: ["used 1 tool", "used {n} tools"],
  };
  const parts = Array.from(counts.entries()).map(([k, n], i) => {
    const text = (n === 1 ? PHRASE[k][0] : PHRASE[k][1]).replace("{n}", String(n));
    return i === 0 ? text.charAt(0).toUpperCase() + text.slice(1) : text;
  });
  return parts.slice(0, 3).join(", ");
}

/**
 * SBX-21c: the header of a working trail while a quiet step runs. It is the header's own idle word
 * (the last rung of the title below), so the run row keeps the one line of the step (SBX-F28).
 */
export const QUIET_HEADER = "Thinking…";

// ─── Component ───────────────────────────────────────────────────────────────

export default function ThinkingContainer({
  toolEvents,
  progressLines,
  reasoningBlocks,
  narrationSegments,
  isActive,
  firstLine,
  phaseWord,
  quietStep,
  answerStarted,
  evidenceFor,
  notice,
}: ThinkingContainerProps) {
  const hasReasoning = !!(reasoningBlocks && reasoningBlocks.length > 0);
  const hasNarration = !!(narrationSegments && narrationSegments.length > 0);
  const hasTools = toolEvents.length > 0;
  const hasContent = hasTools || hasReasoning || hasNarration;
  // EM-3 — a step that writes "epic" takes the word of the org, and the trail
  // draws again when the answer arrives.
  useMilestoneProbe(toolEvents.some((t) => t.name.includes("epic")));

  // Closed until the member opens it (owner, 2026-11-03: "only the user can
  // opt to open it if he wants to know what is going on under the hood").
  // While the turn works, the closed header names the newest step, and the
  // bar under the thread says the turn is working. Nothing the member must
  // act on draws only in here: a write's card and a question draw outside.
  const startsOpen = useContext(TrailStartsOpen);
  const [expanded, setExpanded] = useState(startsOpen);
  const bodyRef = useRef<HTMLDivElement>(null);
  // Per-tool expansion override (user click).  Without an override, a tool
  // row is open while running (live output) and collapsed when done —
  // matching VS Code's chat tool invocation parts.
  const [toolOverrides, setToolOverrides] = useState<Record<string, boolean>>({});
  // Once the body has been open, it stays mounted and only hides, so a
  // receipt in a step keeps what the member did in it (review round 1).
  const [bodyKept, setBodyKept] = useState(false);
  if (expanded && hasContent && !bodyKept) setBodyKept(true);

  // Chronologically interleaved narration + reasoning + tool timeline
  // (VS Code style; narration segments are Phase 3b message-id ground truth).
  const timeline = useMemo(
    () => buildTimeline(reasoningBlocks ?? [], toolEvents, narrationSegments ?? []),
    [reasoningBlocks, toolEvents, narrationSegments],
  );

  // Auto-follow: while the agent streams verbose reasoning, keep the
  // timeline scrolled to the newest content (VS Code thinking-pane style).
  const reasoningLen = reasoningBlocks?.reduce((n, b) => n + b.length, 0) ?? 0;
  const narrationLen = narrationSegments?.reduce((n, b) => n + b.length, 0) ?? 0;
  useEffect(() => {
    if (!isActive || !expanded) return;
    const el = bodyRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [isActive, expanded, reasoningLen, narrationLen, toolEvents.length, progressLines.length]);

  // No auto-open while the turn works, and so no auto-close after it: the
  // trail stays as the member left it.

  // The newest step, in words, for the header while the turn works.
  const lastLabel = useMemo(() => {
    if (toolEvents.length > 0) {
      if (isProfileGroup(toolEvents)) return profileGroupLabel(toolEvents);
      return describeToolStep(toolEvents[toolEvents.length - 1]).label;
    }
    if (progressLines.length > 0) {
      const last = progressLines[progressLines.length - 1];
      // Live answer/progress snippets are marked with a leading "↳" so the
      // delta loop can replace them — but that marker reads like an "enter"
      // symbol in the minimized header.  Strip it and show the raw process
      // text as-is.
      if (last.startsWith("↳ ")) return last.slice(2).trim();
      return describeToolStep({ name: last, status: "running" }).label;
    }
    return null;
  }, [toolEvents, progressLines]);

  // Final summary title once complete — VS Code style ("Ran 3 commands,
  // read 2 files"), counted by step kind.
  const summaryTitle = useMemo(
    () => trailSummary(toolEvents, hasReasoning || hasNarration),
    [toolEvents, hasReasoning, hasNarration],
  );

  const calm = !useContext(CardWaitsContext) && isActive;
  const tones = useMemo(() => failedTones(toolEvents, calm), [toolEvents, calm]);
  const undone = undoneSteps(toolEvents, tones);

  // Live tail of the model's chain-of-thought — shown in the header while
  // active so the user sees the "stream of consciousness" even collapsed
  // (mirrors VS Code Copilot's live thinking snippet).
  const liveReasoningTail = useMemo(() => {
    if (!isActive) return null;
    // Prefer the newest reasoning block; fall back to the newest narration
    // segment (Phase 3b) so id-carrying runs still show a live snippet even
    // when reasoningBlocks holds only genuine chain-of-thought (often empty).
    const pool = [...(reasoningBlocks ?? []), ...(narrationSegments ?? [])];
    const last = [...pool].reverse().find((b) => b.trim())?.trim();
    if (!last) return null;
    return last.length > 90 ? `…${last.slice(-90)}` : last;
  }, [isActive, reasoningBlocks, narrationSegments]);

  // Title shown in the header.  A currently-running step takes priority;
  // otherwise show the live reasoning tail, then the last known step.
  const hasRunningTool = toolEvents.some((t) => t.status === "running");
  const title = isActive && quietStep
    ? QUIET_HEADER
    : isActive
    ? (hasRunningTool && lastLabel ? lastLabel : null)
      ?? liveReasoningTail
      ?? lastLabel
      ?? (answerStarted ? WRITING_STEP : phaseWord ?? (firstLine ? FIRST_STEP : "Thinking…"))
    : summaryTitle;

  const totalMs = useMemo(() => {
    if (isActive || toolEvents.length === 0) return null;
    let earliest = Infinity;
    let latest = 0;
    for (const t of toolEvents) {
      if (t.startedAt !== undefined && t.startedAt < earliest) earliest = t.startedAt;
      if (t.endedAt && t.endedAt > latest) latest = t.endedAt;
    }
    if (!isFinite(earliest) || latest === 0) return null;
    return latest - earliest;
  }, [isActive, toolEvents]);

  return (
    <StepsOpenContext.Provider value={calm}>
    <div className="my-2 rounded-lg border border-border/40 bg-card/30 overflow-hidden glass:rounded-[10px] glass:border-transparent glass:bg-secondary/50" data-trail="">
      {/* ── Header ─────────────────────────────────────────────────── */}
      <button
        type="button"
        onClick={() => setExpanded((o) => !o)}
        disabled={!hasContent}
        aria-expanded={hasContent ? expanded : undefined}
        data-trail-head=""
        className="w-full flex items-center pr-3 py-2 text-left hover:bg-secondary/40 transition-colors disabled:cursor-default min-w-0"
      >
        {/* The trail's one icon column: the same cell as every step's, so
            the header icon sits on the axis (`lib/trailLayout.ts`). */}
        <span data-trail-icon="" className={TRAIL_ICON_CELL}>
          {undone > 0 ? (
            <AppIcon name="X" className="text-destructive" size={14} strokeWidth={2} />
          ) : isActive ? (
            <AppIcon name="Brain" className="text-info" size={14} strokeWidth={1.5} />
          ) : (
            <AppIcon name="Check" className="text-success" size={14} strokeWidth={2} />
          )}
        </span>
        <span className="flex flex-1 items-center gap-2 min-w-0">
        <span title={title} className={`text-xs font-medium min-w-0 truncate glass:text-label ${isActive ? "chat-shimmer-text glass:glass-shimmer-text" : "text-muted-foreground"}`}>
          {title}
        </span>
        {/* Glass only (GL-4): three dots while the run has shown no step yet. */}
        {isActive && !hasContent && (
          <span aria-hidden className="hidden glass:inline-flex shrink-0 items-center gap-1 text-muted-foreground">
            <span className="glass:glass-typing-dot" />
            <span className="glass:glass-typing-dot" />
            <span className="glass:glass-typing-dot" />
          </span>
        )}
        {undone > 0 && (
          <span data-trail-undone="" className="shrink-0 text-[10px] text-destructive">
            {undoneWords(undone)}
          </span>
        )}
        {totalMs !== null && (
          <span data-step-duration="" className="shrink-0 text-[10px] text-muted-foreground tabular-nums">
            {totalMs >= 1000 ? `${(totalMs / 1000).toFixed(1)}s` : `${totalMs}ms`}
          </span>
        )}
        {hasContent && (
          <span className="ml-auto flex shrink-0 text-muted-foreground" aria-hidden>
            <AppIcon name="ChevronDown" size={12} className={`transition-transform ${expanded ? "rotate-180" : ""}`} />
          </span>
        )}
        </span>
      </button>

      {/* ── The line of a slow step (HRD-6) ────────────────────────────
          Under the header, in the step column, so it reads as part of the
          running step. One status region (M9), mounted with the trail and
          empty until a line comes, so a screen reader says the line when it
          comes. It goes when the step ends or the answer starts
          (`chatStream.ts`). */}
      <div role="status" aria-live="polite" data-trail-status="">
        {isActive && notice && (
          <div data-trail-notice="" className="flex min-w-0 pr-3 pb-2 -mt-1">
            <span className={TRAIL_ICON_CELL} aria-hidden />
            <span className="flex-1 min-w-0 text-[11px] text-muted-foreground leading-relaxed break-words glass:text-caption">
              {notice}
            </span>
          </div>
        )}
      </div>

      {/* ── Pre-content working indicator ──────────────────────────────
          The dead-air gap between "run started" and the first tool/reasoning
          event is now indicated by the persistent bottom bar in AgentChat
          rather than a message inside the container. */}

      {/* ── Body: vertical timeline ────────────────────────────────── */}
      {(expanded || bodyKept) && hasContent && (
        <div
          ref={bodyRef}
          hidden={!expanded}
          data-trail-body=""
          className={`border-t border-border/40 chat-fade-in overflow-y-auto ${
            // A cap, never a height (`lib/trailLayout.ts`). A fixed `h-56`
            // here drew ~10rem of empty border under two steps for the whole
            // run. Over the cap, the trail scrolls inside itself, and the
            // effect above follows it to the newest step.
            trailBodySize(isActive)
          }`}
        >
          {/* NO left padding: every row starts with the icon column, and the
              line runs down the centre of it (`lib/trailLayout.ts`). */}
          <div className="relative py-2.5">
            <div className={`absolute ${TRAIL_AXIS} top-2 bottom-2 w-px bg-secondary/60`} aria-hidden="true" />

            <div className="space-y-1.5">
              {/* Chronologically interleaved reasoning + tool timeline
                  (VS Code chatThinkingContentPart parity). */}
              {timeline.map((item) => {
                if (item.kind === "reasoning") {
                  if (!item.text.trim()) return null; // skip empty sentinels
                  const isLastReasoning =
                    item.blockIndex === (reasoningBlocks?.length ?? 0) - 1;
                  const live = isActive && isLastReasoning;
                  return (
                    <ProseTimelineEntry
                      key={`r-${item.blockIndex}`}
                      text={item.text}
                      live={live}
                      icon={themedIcon("Brain")}
                      iconClass={live ? "text-info" : "text-muted-foreground/50"}
                    />
                  );
                }

                if (item.kind === "narration") {
                  if (!item.text.trim()) return null;
                  // Narration segments are the step lines of a turn with the
                  // step-line mark (task 5843, `lib/stepNarration.ts`). They
                  // take the glyph of the live list, not the book of a read
                  // step. The last narration segment is live only while streaming.
                  const isLastNarration =
                    item.blockIndex === (narrationSegments?.length ?? 0) - 1;
                  const live = isActive && isLastNarration;
                  return (
                    <ProseTimelineEntry
                      key={`n-${item.blockIndex}`}
                      text={item.text}
                      live={live}
                      icon={STEP_LINE_ICON}
                      iconClass={live ? "text-info" : "text-muted-foreground/50"}
                    />
                  );
                }

                const event = item.event;
                const open = toolOverrides[event.id] ?? stepStartsOpen(event);
                return (
                  <ToolStepRow
                    key={event.id}
                    event={event}
                    open={open}
                    tone={tones.get(event.id)}
                    evidence={evidenceFor?.(event) ?? null}
                    onToggle={() =>
                      setToolOverrides((prev) => ({ ...prev, [event.id]: !open }))
                    }
                  />
                );
              })}

              {/* Working indicator removed from here — it now lives as a
                  persistent bottom bar in AgentChat, always visible regardless
                  of whether the thinking container is expanded or collapsed. */}
            </div>
          </div>
        </div>
      )}
    </div>
    </StepsOpenContext.Provider>
  );
}
