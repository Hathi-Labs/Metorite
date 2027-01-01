/**
 * The Agents view · the squares of a group and the bar of its sub-agents
 * (WS-MCP AMR-4, §3.12.9). One square is one session, the most urgent first.
 * Each fill is a token of `AGENT_MARKS`, and each square says its session and
 * its state, so the colour is never the only signal. Names are untrusted text.
 */
import Button from "@/components/ui/Button";
import { relativeTime } from "@/lib/taskCard";

import {
  type LensCounts,
  type LensSession,
  type SubCounts,
  lensMark,
  lensWord,
  lookState,
  sessionLine,
  sessionWord,
  stoppedCount,
  subWords,
} from "../lib/agentLenses";
import { SQUARES_MAX } from "../lib/agentScale";

export const NO_MATCH_COPY = "No session matches these filters.";
/** The group of the sessions that no orchestrator handed work to (decision G7). */
export const STARTED_DIRECTLY = "Started directly";
export const STARTED_DIRECTLY_TIP = "Sessions that a person started, not an orchestrator.";

/** What the tip of a square says. */
export function squareTip(s: LensSession, nowMs: number): string {
  const when = relativeTime(s.lastAt, nowMs);
  return [`${s.name} · ${sessionWord(s)}${when ? ` · ${when}` : ""}`, sessionLine(s, nowMs), subWords(s.subs)]
    .filter(Boolean)
    .join("\n");
}

export function Square({ state }: { state: LensSession["state"] }) {
  return <i aria-hidden className={`block size-2.5 shrink-0 rounded-xs ${lensMark(state)}`} />;
}

/**
 * AMR-22. The sizes of one row of squares on a card, in px. `side`, `gap` and
 * `inset` (the padding of the card, both sides) scale with the density, as
 * `size-2.5`, `gap-0.5` and `px-2.5` are rem. `border`, `plus` and `digit` (the
 * 11px text "+N") do not scale. `plus` and `digit` are a little wide on
 * purpose, so a wider font never cuts the "+N".
 */
export const ROW_FIT = { side: 10, gap: 2, inset: 20, border: 2, plus: 8, digit: 7 } as const;

/**
 * AMR-22. How many squares one row of a card holds, for `total` sessions on a
 * card `width` px wide at density `unit`. When not all fit, the row keeps room
 * for the "+N" of the rest.
 */
export function rowSquares(total: number, width: number, unit: number): number {
  const inner = width - ROW_FIT.border - ROW_FIT.inset * unit;
  const gap = ROW_FIT.gap * unit;
  const step = ROW_FIT.side * unit + gap;
  if (total * step - gap <= inner) return total;
  // At most `total` stand in the "+N", so its width takes the digits of `total`.
  const rest = ROW_FIT.plus + ROW_FIT.digit * String(total).length;
  return Math.max(0, Math.floor((inner - rest) / step));
}

/**
 * The squares of a group. With `onPick` a square opens its session. The
 * squares take no tab stop: the group that holds them is the keyboard way in,
 * and the find box reaches each session.
 */
export function Squares({
  sessions,
  nowMs,
  onPick,
  max = SQUARES_MAX,
  more = true,
  row = false,
}: {
  sessions: readonly LensSession[];
  nowMs: number;
  onPick?: (session: LensSession) => void;
  max?: number;
  /** False where the words beside the squares already say the count. */
  more?: boolean;
  /** AMR-22: one row that never wraps, on a card of a fixed height. `max` comes from `rowSquares`. */
  row?: boolean;
}) {
  const rest = sessions.length - Math.min(sessions.length, max);
  return (
    <span className={`flex min-w-0 ${row ? "flex-nowrap" : "flex-wrap"} items-center gap-0.5`} data-agent-squares="">
      {sessions.slice(0, max).map((s) => (
        <span
          key={s.id}
          data-agent-square={s.state}
          title={squareTip(s, nowMs)}
          {...(onPick
            ? {
                role: "button",
                tabIndex: -1,
                "aria-label": `${s.name}. ${sessionWord(s)}.`,
                onClick: (event: React.MouseEvent) => {
                  event.stopPropagation();
                  onPick(s);
                },
                className: "cursor-pointer rounded-xs hover:ring-2 hover:ring-foreground",
              }
            : {})}
        >
          <Square state={lookState(s)} />
        </span>
      ))}
      {more && rest > 0 ? (
        <span className={`text-[11px] text-muted-foreground ${row ? "shrink-0 whitespace-nowrap leading-none" : ""}`} data-agent-squares-more="">
          +{rest}
        </span>
      ) : null}
    </span>
  );
}

/** The parts of the sub-agent bar, in the order of attention. */
export function barParts(subs: SubCounts): Array<{ state: "failed" | "working" | "idle" | "done"; n: number }> {
  const other = Math.max(0, subs.total - subs.failed - subs.working - subs.done);
  return (
    [
      { state: "failed", n: subs.failed },
      { state: "working", n: subs.working },
      { state: "idle", n: other },
      { state: "done", n: subs.done },
    ] as const
  ).filter((p) => p.n > 0);
}

export function SubBar({ subs }: { subs: SubCounts }) {
  if (subs.total === 0) return null;
  const parts = barParts(subs);
  return (
    <span className="flex flex-col gap-1" data-agent-sub-bar="">
      <span className="flex justify-between gap-2 text-[11px] text-muted-foreground">
        <span className="whitespace-nowrap">
          {subs.total} {subs.total === 1 ? "subagent" : "subagents"}
        </span>
        <span className="truncate">
          {[subs.working > 0 ? `${subs.working} working` : "", subs.failed > 0 ? `${subs.failed} failed` : ""]
            .filter(Boolean)
            .join(" · ")}
        </span>
      </span>
      <span
        role="img"
        aria-label={parts.map((p) => `${p.n} ${lensWord(p.state).toLowerCase()}`).join(", ")}
        className="flex h-1.5 overflow-hidden rounded-full bg-secondary"
      >
        {parts.map((p) => (
          <span key={p.state} className={`block h-full ${lensMark(p.state)}`} style={{ width: `${(100 * p.n) / subs.total}%` }} />
        ))}
      </span>
    </span>
  );
}

/** "2 need you · 1 failed · 13 working · 11 waiting · 22 idle or done". */
export function TileCounts({ counts }: { counts: LensCounts }) {
  const rest = counts.idle + counts.done;
  const parts: Array<[string, string]> = [];
  if (counts.you > 0) parts.push([counts.you === 1 ? "1 needs you" : `${counts.you} need you`, "text-warning"]);
  if (counts.failed > 0) parts.push([`${counts.failed} failed`, "text-destructive"]);
  if (counts.working > 0) parts.push([`${counts.working} working`, ""]);
  if (counts.waiting > 0) parts.push([`${counts.waiting} waiting`, ""]);
  if (counts.stopped) parts.push([stoppedCount(counts.stopped), ""]);
  if (rest > 0) parts.push([`${rest} idle or done`, ""]);
  return (
    <span className="flex min-w-0 flex-wrap gap-x-2 text-[11px] text-muted-foreground">
      {parts.map(([text, tone]) => (
        <span key={text} className={`whitespace-nowrap ${tone}`}>
          {text}
        </span>
      ))}
    </span>
  );
}

/** One bucket of folded sessions: its squares, its words and "Show". */
export function BucketRow({
  word,
  sessions,
  nowMs,
  onOpen,
  onPick,
  max = 24,
}: {
  word: string;
  sessions: readonly LensSession[];
  nowMs: number;
  onOpen: () => void;
  onPick?: (session: LensSession) => void;
  max?: number;
}) {
  return (
    <div
      onClick={onOpen}
      data-agent-bucket=""
      className="flex h-full min-h-10 w-full cursor-pointer items-center gap-2 overflow-hidden rounded-lg border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground hover:bg-secondary"
    >
      <span className="min-w-0 flex-1 overflow-hidden">
        <Squares sessions={sessions} nowMs={nowMs} max={max} onPick={onPick} more={false} />
      </span>
      <Button
        variant="text"
        size="none"
        aria-label={`Show ${word}`}
        onClick={(event) => {
          event.stopPropagation();
          onOpen();
        }}
        layout="shrink-0 whitespace-nowrap"
      >
        {word} · Show
      </Button>
    </div>
  );
}
