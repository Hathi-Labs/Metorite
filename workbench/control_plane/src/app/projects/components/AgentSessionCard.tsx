"use client";

/**
 * The Agents view · the card of one session (WS-MCP AMR-1 and AMR-5).
 *
 * AMR-5 (decision G2): the map draws `onMap`. The phone keeps the card of two
 * lines.
 *
 * AMR-4: a session with sub-agents says how many, on its second line, in the
 * place of the machine. The count takes a short form, so the task or the
 * question keeps most of the line. The accessible name holds the full words. In
 * the graph that count is a button that opens them.
 *
 * It is the board's task card with the agent edge of `agentCardLook`
 * (`data-agent-edge`, drawn by `globals.css`): a still edge waits, a warning
 * edge needs a person, and a slow glow is idle. The map and the phone draw this
 * one card. While the session works, the phone shows the travelling spectrum.
 * AMR-5c: the map card draws a still border in the working accent (`mapEdge`).
 * Every name and line is untrusted text, drawn as text.
 *
 * AMR-20 (task 4374): the host chip of a map card is the machine. It shows the
 * kind icon and the host, or "Machine not named". With `onMachine`, it is a
 * button that opens the card of the machine.
 *
 * LIMIT-1c (task 4704): a session that waits on the Claude limit of its
 * machine shows "Paused: limit" (`PausedLimitChip`), on every card form.
 */
import { type ReactNode, createContext, useContext } from "react";
import Icon from "@/components/Icon";
import { useOverflowTip } from "@/components/ui/OverflowTip";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { AGENT_PAUSED_LIMIT, accentForHue, agentPausedLimitChip } from "@/lib/statusAccent";
import { relativeTime } from "@/lib/taskCard";

import {
  type LensCounts,
  type LensSession,
  type LensState,
  type SubCounts,
  cardFact,
  countWords,
  downWords,
  hasDown,
  jobTally,
  jobTotal,
  lensChip,
  lensEdge,
  lensIcon,
  lensWord,
  lookState,
  machineWord,
  mapEdge,
  sessionLine,
  sessionWord,
  workLine,
} from "../lib/agentLenses";
import { JOB_ICON, openJobs as openJobCount } from "../lib/agentDownstream";
import { type AgentMachine, machineOfSession, machineRows, pausedTaskText, toneAccent } from "../lib/agentMachines";
import { hostKindWord } from "../lib/agentPlace";
import {
  type PausedLimit,
  STEER_NOT_READ_TEXT,
  STEER_NOT_READ_TITLE,
  pausedLimitText,
  pausedLimitTitle,
} from "../lib/agentRuns";
import { machineChip, machineChipTone, machineUnnamed, noMachineHint } from "../lib/agentTree";
import { roleChip } from "../lib/runRole";
import { JobShort } from "./AgentJobs";

const PILL_SHAPE = "inline-flex items-center gap-1 rounded-full px-1.5 py-px text-[11px] font-medium";

export const STATE_PILL = `${PILL_SHAPE} shrink-0`;

/** *stopped*: its machine is down (MCAP-6d). The pill then takes the quiet tone of Idle, because the alarm is on the machine. */
export function StatePill({ state, stopped = false }: { state: LensState; stopped?: boolean }) {
  const look = stopped ? "idle" : state;
  return (
    <span data-agent-lens-state={stopped ? "stopped" : state} className={`${STATE_PILL} ${lensChip(look)}`}>
      <Icon name={lensIcon(look)} size={11} aria-hidden />
      {sessionWord({ state, ...(stopped ? { stopped } : {}) })}
    </span>
  );
}

/**
 * LIMIT-1c. "Paused: limit": a run or a session that waits on the Claude limit
 * of its machine. It stands beside the state and never replaces it. No limit
 * draws nothing. The map, the outline, the dock and the run panel draw it.
 *
 * FLEET-4: with `onTask` (the task card and the task page), the words name
 * what comes next (`pausedTaskText`), with the reset time of `resetsAt`.
 */
export function PausedLimitChip({
  limit,
  onTask = false,
  resetsAt,
}: {
  limit: PausedLimit | null | undefined;
  onTask?: boolean;
  resetsAt?: string | null;
}) {
  if (!limit) return null;
  return (
    <span data-agent-paused={limit} title={pausedLimitTitle(limit)} className={`${STATE_PILL} ${agentPausedLimitChip()}`}>
      <Icon name={AGENT_PAUSED_LIMIT.icon} size={11} aria-hidden />
      {onTask ? pausedTaskText(limit, resetsAt) : pausedLimitText(limit)}
    </span>
  );
}

/** AMR-5c. The size of the state icon of a card that wants a person, under `NAMES_ONLY_BELOW`. */
export const ZOOM_CUE_SIZE = 24;

/** AMR-5c. True for a state that must read without colour at the zoom of names only. */
export const hasZoomCue = (state: LensState): boolean => state === "you" || state === "failed";

/**
 * AMR-5c. The state icon of a card that needs a person or failed, large and in
 * the text colour. At that zoom a card shows its name, so the shape and the
 * size of the icon tell it from a working card, whatever the accent.
 */
export function ZoomCue({ state }: { state: LensState }) {
  return (
    <span aria-hidden className="inline-flex shrink-0 text-foreground" data-agent-zoom-cue={state}>
      <Icon name={lensIcon(state)} size={ZOOM_CUE_SIZE} />
    </span>
  );
}

/**
 * AMR-5c. The right end of line 1 of a map card: the age, and "Working" before
 * it on a working card ("Working · 5m ago"). The narrow orchestrator card has
 * no room for both, so there "Working" stands in place of the age and its tip
 * holds the age. The text never cuts, so the name cuts first.
 */
export function HeadAge({ state, age, narrow = false }: { state: LensState; age: string; narrow?: boolean }) {
  const working = state === "working";
  const full = [working ? lensWord("working") : "", age].filter(Boolean).join(" · ");
  const text = working && narrow ? lensWord("working") : full;
  return text ? (
    <span
      className="ml-auto shrink-0 whitespace-nowrap text-[11px] text-muted-foreground"
      data-agent-head-age={state}
      title={text === full ? undefined : full}
    >
      {text}
    </span>
  ) : null;
}

/** Enter and Space press a `role="button"` element, as they press a button. */
export function pressKeys(act: () => void) {
  return (event: React.KeyboardEvent) => {
    if (event.target !== event.currentTarget) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      act();
    }
  };
}

/** The words that a screen reader says for a session card. */
export function sessionSpoken(s: LensSession, nowMs: number): string {
  // AMR-6: the sub-agents and the jobs, as the foot says them.
  const subs = downWords(s);
  const paused = s.pausedLimit ? ` ${pausedLimitText(s.pausedLimit)}.` : "";
  const steer = s.steerNotRead ? ` ${STEER_NOT_READ_TEXT}.` : "";
  return `${s.name}. ${sessionWord(s)}.${paused}${steer} ${sessionLine(s, nowMs)}. Machine ${machineWord(s)}.${subs ? ` ${subs}.` : ""}`;
}

/**
 * The short form of the sub-agent count on a card: the total, the working ones,
 * then the failed ones as a number beside the failed icon. A reader hears
 * `subWords` in its place.
 */
export function SubShort({ subs, icon = "GitFork", short = false }: { subs: SubCounts; icon?: string; short?: boolean }) {
  return (
    <span aria-hidden className="inline-flex min-w-0 items-center gap-0.5 tabular-nums">
      <Icon name={icon} size={11} className="shrink-0" />
      <span className="min-w-0 truncate">{[subs.total, !short && subs.working > 0 ? `${subs.working} working` : ""].filter(Boolean).join(" · ")}</span>
      {subs.failed > 0 ? (
        <span className="ml-0.5 inline-flex items-center gap-0.5 text-destructive" data-agent-sub-failed="">
          <Icon name={lensIcon("failed")} size={11} />
          {subs.failed}
        </span>
      ) : null}
    </span>
  );
}

/**
 * AMR-6 (task 4205). The short form of the foot summary: the sub-agent count
 * of `SubShort`, then the open and the failed jobs of `JobShort`. A card whose
 * jobs all ended shows the job icon and their count. A reader hears
 * `downWords` in its place.
 */
export function DownShort({ session, icon, short = false }: { session: Pick<LensSession, "subs" | "jobs" | "jobRows">; icon?: string; short?: boolean }) {
  const jobs = jobTally(session);
  const subs = session.subs.total > 0;
  const liveJobs = openJobCount(jobs) > 0 || jobs.failed > 0;
  const total = jobTotal(session);
  // The job count is a number with no word, and it never shrinks. The sub-agent words cut first.
  return (
    <span aria-hidden className="inline-flex min-w-0 max-w-full items-center gap-1 tabular-nums" data-agent-down-short={short ? "narrow" : ""}>
      {subs ? <SubShort subs={session.subs} icon={icon} short={short} /> : icon ? <Icon name={icon} size={11} /> : null}
      {liveJobs ? <JobShort jobs={jobs} /> : null}
      {!subs && !liveJobs && total > 0 ? (
        <span className="inline-flex items-center gap-0.5" data-agent-job-count="">
          <Icon name={JOB_ICON} size={11} />
          {total}
        </span>
      ) : null}
    </span>
  );
}

const CHIP_SHAPE =
  "shrink-0 overflow-hidden whitespace-nowrap rounded bg-secondary px-1 text-[11px] font-normal text-muted-foreground";

export const CHIP = `max-w-[55%] ${CHIP_SHAPE}`;

/**
 * AMR-22. The chip of a sub-agent count, for the button and for the room that
 * holds it. It has no percent cap: the two stand in boxes of different widths,
 * so a cap made them differ, and the button then covered a pill.
 */
export const COUNT_CHIP = CHIP_SHAPE;

/**
 * AMR-22. The hidden room of the count button. It takes the text of `Button`
 * (weight and spacing), so the room is as wide as the button.
 */
export const COUNT_ROOM = "invisible !font-medium !tracking-normal";

/**
 * AMR-20 review P2-1. The host chip keeps its whole text while the row has
 * room: it takes the width of its text, up to 75 % of the row, and cuts only
 * past that. "Machine not named" fits the narrowest card (the orchestrator).
 * MCAP-2: the fill and the text tone come apart (`MACHINE_CHIP_TONE`), so the
 * warning tone replaces both.
 */
export const MACHINE_CHIP_CLASS = "inline-flex min-w-0 max-w-[75%] items-center gap-0.5 rounded px-1 text-[11px]";
/** MCAP-2: the tone of a chip with no warning. */
export const MACHINE_CHIP_TONE = "bg-secondary text-muted-foreground";
/** MCAP-2: the warning tone of a chip, from `statusAccent` (amber, the warning token). No raw colour. */
export const MACHINE_CHIP_WARN = toneAccent("warning")!.chip;
/**
 * AMR-20 review P2-1. The work line beside the chip gives way first: it starts
 * at no width and takes only the room that the chip leaves.
 */
export const WORK_LINE_CLASS = "min-w-0 flex-1 basis-0 truncate text-xs text-muted-foreground";

/** AMR-20: the words of the button of a host chip. */
export const machineChipLabel = (label: string): string => `Open the machine ${label}`;

/**
 * MCAP-2 (task 4398). The machine records of the map, and the clock of the
 * map, for the host chips and the dock. `useAgentMachines` reads them once in
 * `AgentLenses`, which provides them. `null`: no read, a failed read, or the
 * flag `AGENT_BOX_HEALTH_ORGS` is off (404). Then no chip has a card or a tone.
 */
export interface MachineRecordsValue {
  records: readonly AgentMachine[] | null;
  nowMs: number;
}

export const MachineRecords = createContext<MachineRecordsValue>({ records: null, nowMs: 0 });

/** MCAP-2: the label of the hover card, for a screen reader. */
export const machineCardLabel = (label: string): string => `Health of the machine ${label}`;

/** MCAP-2. The rows of a machine record, as the hover card and the dock draw them. */
export function MachineRowsList({ machine, nowMs, className = "" }: { machine: AgentMachine; nowMs: number; className?: string }) {
  return (
    <dl className={`grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 ${className}`} data-agent-machine-rows="">
      {machineRows(machine, nowMs).map((row) => (
        <div key={row.term} className="contents">
          <dt className="whitespace-nowrap opacity-80">{row.term}</dt>
          <dd className="min-w-0 break-words">{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * AMR-20 (task 4374). The host chip of a map card: the kind icon and the host,
 * or "Machine not named". With `onOpen`, it is a button that opens the card of
 * the machine, and its click never opens the card that holds it.
 *
 * MCAP-2 (task 4398). The chip finds its machine record (`machineOfSession`,
 * THE match of B6). With a record, a hover or a keyboard focus opens the hover
 * card (`useOverflowTip` on `AnchoredPanel`), and the chip takes the warning
 * tone of `machineChipTone`. With no record, the chip is as before. A click
 * still opens the machine card of the dock, which shows the same rows, so a
 * tap on a phone reads them there.
 */
export function MachineChip({
  session,
  onOpen,
}: {
  session: Pick<LensSession, "host" | "hostKind" | "hostSource"> & Partial<Pick<LensSession, "person">>;
  onOpen?: () => void;
}) {
  const chip = machineChip(session);
  const { records, nowMs } = useContext(MachineRecords);
  const record = session.person === undefined ? null : machineOfSession(records, { person: session.person, host: session.host });
  const accent = toneAccent(machineChipTone(record));
  const card = record ? (
    <div aria-label={machineCardLabel(chip.label)} data-agent-machine-card={chip.key}>
      <MachineRowsList machine={record} nowMs={nowMs} />
    </div>
  ) : null;
  const { attachLabel, onPointerEnter, onPointerLeave, onFocus, onBlur, tip } = useOverflowTip(chip.label, {
    always: true,
    content: card,
  });
  // The RailRow pattern of `useOverflowTip`: the label is the anchor and takes the pointer, and the control takes the focus.
  const hover: ChipHover | null = record ? { attachLabel, onPointerEnter, onPointerLeave, onFocus, onBlur } : null;
  return (
    <>
      <MachineChipFace session={session} onOpen={onOpen} warn={accent !== null} hover={hover} />
      {record ? tip : null}
    </>
  );
}

/** MCAP-2. The handlers of the hover card, from `useOverflowTip`. */
export interface ChipHover {
  attachLabel: (node: HTMLElement | null) => void;
  onPointerEnter: () => void;
  onPointerLeave: () => void;
  onFocus: (event: React.FocusEvent<HTMLElement>) => void;
  onBlur: () => void;
}

/**
 * AMR-20 and MCAP-2. The face of the host chip, with no hook: a span, or a
 * button with `onOpen`. `warn` gives it the warning tone of `statusAccent`.
 * `hover` wires the hover card. With it, the chip has no native tip.
 */
export function MachineChipFace({
  session,
  onOpen,
  warn = false,
  hover = null,
}: {
  session: Pick<LensSession, "host" | "hostKind" | "hostSource">;
  onOpen?: () => void;
  warn?: boolean;
  hover?: ChipHover | null;
}) {
  const chip = machineChip(session);
  const named = session.hostKind ? `${chip.label} · ${hostKindWord(session.hostKind)}` : chip.label;
  // AMR-20d: the tip of "Machine not named" says how to fix it. MCAP-2: a chip with a hover card has no native tip.
  const title = hover ? undefined : machineUnnamed(session) ? `${named}. ${noMachineHint(1)}` : named;
  const point = hover ? { ref: hover.attachLabel, onPointerEnter: hover.onPointerEnter, onPointerLeave: hover.onPointerLeave } : {};
  const focus = hover ? { onFocus: hover.onFocus, onBlur: hover.onBlur } : {};
  const body = (
    <>
      <Icon name={chip.icon} size={11} className="shrink-0" aria-hidden />
      <span className="min-w-0 truncate" {...point}>
        {chip.label}
      </span>
    </>
  );
  const look = `${MACHINE_CHIP_CLASS} ${warn ? MACHINE_CHIP_WARN : MACHINE_CHIP_TONE}`;
  const tone = warn ? "warning" : undefined;
  if (!onOpen) {
    return (
      <span className={look} title={title} data-agent-machine={chip.key} data-agent-machine-tone={tone} tabIndex={hover ? 0 : undefined} {...focus}>
        {body}
      </span>
    );
  }
  return (
    <Button
      variant="ghost"
      size="none"
      layout={look}
      title={title}
      aria-label={machineChipLabel(chip.label)}
      data-agent-machine={chip.key}
      data-agent-machine-tone={tone}
      {...focus}
      onClick={(e) => {
        // The chip sits on the card: its click opens the machine, never the card.
        e.stopPropagation();
        onOpen();
      }}
      onKeyDown={(e) => e.stopPropagation()}
    >
      {body}
    </Button>
  );
}

/**
 * AMR-22. When the count of a map card drops its "N working" words: beside a
 * wait pill, with a paused limit chip (LIMIT-1c), and with a failed sub-agent beside jobs. The numbers stay those of
 * the full form, and the title of the count keeps every word.
 */
export function narrowCount(session: Pick<LensSession, "subs" | "jobs" | "jobRows"> & Partial<Pick<LensSession, "pausedLimit" | "steerNotRead">>, fact: string | null): boolean {
  // LIMIT-1c: the "Paused: limit" chip needs the room that a wide count would take, so a paused card counts in the narrow form.
  // SW-64b: the "Steer not read" chip needs that room too.
  return fact !== null || Boolean(session.pausedLimit) || Boolean(session.steerNotRead) || (session.subs.failed > 0 && jobTotal(session) > 0);
}

/** The raised face of a card inside an agent edge. */
export const CARD_FACE =
  "relative flex h-full w-full min-w-0 cursor-pointer flex-col justify-center gap-0.5 rounded-lg border border-border bg-card px-2.5 py-1.5 text-left text-foreground shadow-sm hover:shadow-md";

export function SessionCard({
  session,
  nowMs,
  onOpen,
  selected = false,
  subsOpen = false,
  onToggleSubs,
  namesOnly = false,
  onMap = false,
  inScope = null,
  jobsUnfold = false,
  onMachine,
}: {
  session: LensSession;
  nowMs: number;
  onOpen: () => void;
  selected?: boolean;
  /** AMR-4: its sub-agent rows show beside it. */
  subsOpen?: boolean;
  /** With it, the sub-agent count opens and closes the rows. */
  onToggleSubs?: () => void;
  /** AMR-4: the graph under 60 % zoom shows the name only. */
  namesOnly?: boolean;
  /** AMR-5 (decision G2): the card of the map, with the task, the machine and a foot. */
  onMap?: boolean;
  /** AMR-9: the sessions that a baton line can reach on the map (`waitedAgent`). */
  inScope?: ReadonlySet<string> | null;
  /** AMR-6: the whole map, where the jobs unfold with the sub-agents. Elsewhere only sub-agents unfold. */
  jobsUnfold?: boolean;
  /** AMR-20: the host chip opens the card of the machine. */
  onMachine?: () => void;
}) {
  const loud = session.stopped || session.state === "you" || session.state === "waiting" || session.state === "failed";
  const age = relativeTime(session.lastAt, nowMs);
  // AMR-6: the foot says the jobs too. The Active view reads them from the job counts of the summary.
  const down = downWords(session) !== "";
  const unfolds = jobsUnfold ? hasDown(session) : session.subs.total > 0;
  const toggle = unfolds && !namesOnly ? onToggleSubs : undefined;
  // AMR-22: with a wait pill, or with failures beside jobs, the count takes its narrow form.
  const shortCount = onMap && narrowCount(session, cardFact(session, nowMs, inScope));
  // AMR-5c: on the map no edge travels. The phone keeps the edge of the board card.
  const look = onMap ? mapEdge(lookState(session)) : { edge: lensEdge(lookState(session)), border: "" };
  return (
    <div
      data-agent-edge={look.edge ?? undefined}
      data-agent-session={session.state}
      className={`relative h-full rounded-lg ${look.border} ${selected ? "ring-2 ring-primary ring-offset-2 ring-offset-background" : ""}`}
    >
      <div
        role="button"
        tabIndex={0}
        aria-label={sessionSpoken(session, nowMs)}
        aria-pressed={selected}
        onClick={onOpen}
        onKeyDown={pressKeys(onOpen)}
        className={CARD_FACE}
      >
        {namesOnly ? (
          <span className="flex min-w-0 items-center gap-2">
            {hasZoomCue(session.state) ? (
              <ZoomCue state={session.state} />
            ) : session.pausedLimit ? (
              // LIMIT-1c: under 60 % zoom the chip has no room, so its glyph leads the name.
              <span data-agent-paused={session.pausedLimit} title={pausedLimitText(session.pausedLimit)} className="shrink-0 text-destructive">
                <Icon name={AGENT_PAUSED_LIMIT.icon} size={18} aria-hidden />
              </span>
            ) : (
              <Icon name={lensIcon(lookState(session))} size={18} className="shrink-0 text-muted-foreground" aria-hidden />
            )}
            <span className="min-w-0 truncate text-xl font-semibold">{session.name}</span>
          </span>
        ) : onMap ? (
          <MapBody session={session} nowMs={nowMs} age={age} holdCount={toggle !== undefined} inScope={inScope} onMachine={onMachine} />
        ) : (
          <>
            <span className="flex min-w-0 items-center gap-1.5">
              {loud ? (
                <StatePill state={session.state} stopped={session.stopped} />
              ) : (
                <Icon name={lensIcon(lookState(session))} size={13} className="shrink-0 text-muted-foreground" aria-hidden />
              )}
              <span className="min-w-0 truncate text-sm font-semibold">{session.name}</span>
              {session.pausedLimit || session.steerNotRead || age ? (
                <span className="ml-auto flex shrink-0 items-center gap-1.5">
                  <PausedLimitChip limit={session.pausedLimit} />
                  <SteerNotReadChip on={session.steerNotRead} />
                  {age ? <span className="text-[11px] text-muted-foreground">{age}</span> : null}
                </span>
              ) : null}
            </span>
            <span className="flex min-w-0 items-center gap-1.5">
              <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{sessionLine(session, nowMs)}</span>
              {toggle ? (
                // Holds the room of the button, which sits above the card.
                <span aria-hidden className={`${CHIP} invisible`}>
                  {/* The same icon as the button: with jobs only, no icon would draw. */}
                  <DownShort session={session} icon="GitFork" />
                </span>
              ) : down ? (
                <span
                  role="img"
                  aria-label={downWords(session)}
                  title={downWords(session)}
                  className={CHIP}
                  data-agent-sub-count=""
                >
                  <DownShort session={session} />
                </span>
              ) : session.host ? (
                <span className="max-w-[40%] shrink-0 truncate rounded bg-secondary px-1 text-[11px] text-muted-foreground">
                  {session.host}
                </span>
              ) : null}
            </span>
          </>
        )}
      </div>
      {toggle ? (
        <Button
          variant="ghost"
          size="none"
          selected={subsOpen}
          aria-expanded={subsOpen}
          aria-label={`${subsOpen ? "Hide" : "Show"} ${downWords(session)} of ${session.name}`}
          title={downWords(session)}
          data-agent-sub-toggle={session.id}
          onClick={toggle}
          layout={`!absolute right-2.5 z-10 flex ${onMap ? `bottom-1.5 ${COUNT_CHIP}` : `bottom-2 ${CHIP}`} items-center`}
        >
          {/* The open rows turn the icon, so the button takes no room of its own. */}
          <DownShort session={session} icon={subsOpen ? "ChevronDown" : "GitFork"} short={shortCount} />
        </Button>
      ) : null}
    </div>
  );
}

/**
 * SW-64b (task 5620). "Steer not read": the agent of the session did not read
 * a steer or a pause of a person in 10 minutes. Amber, as a wait that a person
 * may act on. It holds no body and no sender. Absent: no chip.
 */
export function SteerNotReadChip({ on }: { on?: boolean }) {
  return on ? (
    <span data-agent-steer-unread="" title={STEER_NOT_READ_TITLE} className={`${STATE_PILL} ${accentForHue("amber").chip}`}>
      {STEER_NOT_READ_TEXT}
    </span>
  ) : null;
}

/** The wait fact of a map card (decision G1), as a chip of its state. */
export function CardFact({
  session,
  nowMs,
  inScope = null,
}: {
  session: LensSession;
  nowMs: number;
  inScope?: ReadonlySet<string> | null;
}) {
  const fact = cardFact(session, nowMs, inScope);
  return fact ? (
    // AMR-22: the wait fact keeps its whole width. It cuts only when it is wider than the room by itself.
    <span className="flex h-5 min-w-0 max-w-full shrink-0 items-center">
      <span data-agent-lens-state={session.state} title={fact} className={`${PILL_SHAPE} min-w-0 ${lensChip(lookState(session))}`}>
        <span className="truncate">{fact}</span>
      </span>
    </span>
  ) : null;
}

/**
 * The inside of a map card (decision G2). Line 1: the name and the age. Line 2:
 * what it does now and the machine. The foot: the wait fact and the count of the
 * sub-agents. AMR-5c: a working card says "Working" in line 1, before the age.
 */
function MapBody({
  session,
  nowMs,
  age,
  holdCount,
  inScope,
  onMachine,
}: {
  session: LensSession;
  nowMs: number;
  age: string;
  /** The count is a button above the card, so the body only keeps its room. */
  holdCount: boolean;
  inScope: ReadonlySet<string> | null;
  onMachine?: () => void;
}) {
  // AMR-6: the foot summary says the sub-agents and the jobs ("2 subagents · 1 job running").
  const down = downWords(session);
  const shortCount = narrowCount(session, cardFact(session, nowMs, inScope));
  return (
    <>
      <span className="flex min-w-0 items-center gap-1.5">
        <Icon name={lensIcon(lookState(session))} size={13} className="shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0 truncate text-sm font-semibold">{session.name}</span>
        <HeadAge state={lookState(session)} age={age} />
      </span>
      <span className="flex min-w-0 items-center gap-1.5">
        <span className={WORK_LINE_CLASS}>{workLine(session, nowMs)}</span>
        <MachineChip session={session} onOpen={onMachine} />
      </span>
      <span className="flex h-5 min-w-0 items-center gap-1.5" data-agent-card-foot="">
        {/* LIMIT-1c: the chip takes the room of the role chip, so the foot never passes the card edge. */}
        <FootPills>
          <PausedLimitChip limit={session.pausedLimit} />
          {/* SW-64b: a steer that the agent did not read in 10 minutes. */}
          <SteerNotReadChip on={session.steerNotRead} />
          <CardFact session={session} nowMs={nowMs} inScope={inScope} />
          {session.pausedLimit || session.steerNotRead ? null : <RoleChip role={session.role} />}
        </FootPills>
        {down ? (
          <span
            className={`${COUNT_CHIP} ml-auto ${holdCount ? COUNT_ROOM : ""}`}
            aria-hidden={holdCount || undefined}
            title={holdCount ? undefined : down}
            data-agent-sub-count=""
          >
            {/* AMR-22: as the room of the button, it takes the icon of the button. */}
            <DownShort session={session} short={shortCount} icon={holdCount ? "GitFork" : undefined} />
          </span>
        ) : null}
      </span>
    </>
  );
}

/**
 * AMR-22. The pills of a card foot, before the sub-agent count. They never
 * reach the room of the count. A role chip with less than 3.5rem left goes to a
 * second line, which does not show. So no pill cuts to one letter.
 */
export function FootPills({ children }: { children: ReactNode }) {
  return (
    <span className="flex h-5 min-w-0 flex-1 flex-wrap content-start gap-x-1.5 overflow-hidden" data-agent-foot-pills="">
      {/* No width. It starts the first line, so a lone role chip can also leave it. */}
      <span aria-hidden className="-mr-1.5 h-5 w-0" />
      {children}
    </span>
  );
}

/** SW-59b. The role of the session on the map card. No role, no chip. Display data only. */
export function RoleChip({ role }: { role: LensSession["role"] }) {
  const chip = roleChip(role);
  return chip ? (
    <span className="flex h-5 min-w-0 flex-1 basis-14 items-center" data-agent-role={role ?? undefined}>
      <Badge size="md" title={chip.title} className="min-w-0">
        <span className="truncate">{chip.label}</span>
      </Badge>
    </span>
  ) : null;
}

/** "1 needs you · 2 working", with the need in the warning tone. */
export function CountLine({ counts }: { counts: LensCounts }) {
  return (
    // A block, not a flex row: only inline text gets the ellipsis when it is cut.
    <span className="block min-w-0 truncate text-[11px] text-muted-foreground">
      {countWords(counts).map((part) => (
        <span key={part.state} className={part.state === "you" ? "mr-2 text-warning" : "mr-2"}>
          {part.text}
        </span>
      ))}
    </span>
  );
}
