"use client";

/**
 * Projects · the program strip of the Agents view (WS-MCP AMR-10, task 4228,
 * `agent_coordination.md` §5.12, dark behind `AGENT_LENSES_ORGS`).
 *
 * Reading this as: one strip above the map, in four groups (Now, Health,
 * Flow today, Plan). A number that a filter exists for is a text button. A
 * click on "On CI" sets the AMR-9 station filter, and a second click clears it.
 * A click on "Waits on people" goes to the People row of the oldest wait.
 *
 * Now comes first, because the first question of a PM is what moves now. The
 * map line and the phone list draw every group and every fact, in the same
 * order. A fact with no data reads a dim "—" in its place.
 *
 * At `md` and wider the map line is a row that wraps to a second line, so no
 * fact hides behind a scroll arrow. Under `md` it is a `ScrollStrip`, so an
 * edge with facts behind it fades and gets an arrow. Each dot ends the span of
 * its fact, so a wrapped line never starts with a dot.
 *
 * AMR-7 (task 4208): on the whole map, both forms of the line start with one more group,
 * the scale of the map: "3 people · 4 machines · … · 14 working now". A level
 * opens the map down to it, and "working now" narrows the map to the working
 * agents. The phone has no whole map, so it has no scale group.
 *
 * AMR-18 (task 4301): at most one suggestion chip, after the groups, in both
 * forms of the line, and as one row under the group list on the phone. The map
 * read sends the advice (`advice` of `lib/agentMap.ts`), and the server sets its
 * tone. A click opens a panel on the `InfoTip` pattern with the reason, the
 * numbers and one Dismiss button. It holds no start, assign or dispatch
 * control (D-PC-13). A dismiss stays for the member and the project
 * (`lib/agentMapPrefs.ts`), until a new kind or a new subject comes.
 *
 * AMR-16 (task 4299): Flow today can hold "Waits on people 62% of run time
 * today". A fact with `help` draws the rule in an `InfoTip`, the one help
 * control, so a tap and a key reach it. It is plain text, with no filter.
 *
 * ⚠️ It reads nothing. `lib/agentProgram.ts` builds each fact.
 */
import { useCallback, useEffect, useId, useReducer, useRef, useState } from "react";

import Icon from "@/components/Icon";
import ScrollStrip from "@/components/ScrollStrip";
import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import InfoTip, { INFO_TIP_WIDTH, infoTipFit, infoTipReducer, takesEscape } from "@/components/ui/InfoTip";
import { PREVENT_OUTSIDE_CLICK, domClickWalk, shouldDismiss } from "@/lib/outsideClick";

import { type StationKey } from "../lib/agentBaton";
import { type MapAdvice, NO_DATA, type Topology } from "../lib/agentMap";
import { adviceDismissKey, adviceDismissValue, readAdviceDismiss, writeAdviceDismiss } from "../lib/agentMapPrefs";
import {
  PROGRAM_LABEL,
  SCALE_LABEL,
  type ScaleFact,
  type ScaleFilter,
  type ProgramFact,
  type ProgramFilter,
  type ProgramGroup,
  factText,
  filterOn,
  groupEmpty,
} from "../lib/agentProgram";

/** What a screen reader says for "—". */
export const NO_DATA_WORDS = "no data yet";

export interface AgentProgramStripProps {
  groups: readonly ProgramGroup[];
  /** The station of the AMR-9 filter now, so its number reads as on. */
  station?: StationKey | null;
  /** Absent: every number is plain text (the phone). */
  onFilter?: (filter: ProgramFilter) => void;
  /** The phone: a compact list, one row for each group. */
  compact?: boolean;
  /** AMR-7: the scale group of the whole map, first in the line. Absent: no such group. */
  scale?: readonly ScaleFact[] | null;
  /** AMR-7: a click on a number of the scale group. */
  onScale?: (filter: ScaleFilter) => void;
  /** AMR-7: "working now" narrows the map now, so its number reads as on. */
  workingOn?: boolean;
  /** AMR-8: the topology whose count narrows the map now, so its number reads as on. */
  topologyOn?: Topology | null;
  /** AMR-18: the one suggestion of the map read. Null or absent: no chip. */
  advice?: MapAdvice | null;
  /** AMR-18: whose dismiss to keep. Absent: a dismiss lasts for this page only. */
  adviceOwner?: { email: string; projectId: string } | null;
}

/* ── AMR-18: the one suggestion chip ────────────────────────────────────── */

/** The words of the chip and of its panel. */
export const ADVICE_COPY = {
  label: "Suggestion",
  dismiss: "Dismiss",
  numbers: "Numbers",
} as const;

/** The label of each number of the advisor (`software_factory.md` §6.2). An unknown name reads as it is. */
export const ADVICE_NUMBER_LABELS: Readonly<Record<string, string>> = {
  waiting: "Waiting in review",
  ready: "Ready tasks",
  held: "Held by one person",
  total: "Open approvals",
  share: "Share",
  sessions: "Sessions",
  reviewed: "Reviewed",
  approved_first: "Passed the first review",
  rate: "First-pass rate",
};

/** The two numbers that are a share of 1. They read as a percent. */
const SHARE_NUMBERS: ReadonlySet<string> = new Set(["share", "rate"]);

export function adviceNumberText(name: string, value: number): string {
  return SHARE_NUMBERS.has(name) ? `${Math.round(value * 100)}%` : String(value);
}

/** The colour of the chip by the tone that the server sent. */
export function adviceToneClass(tone: MapAdvice["tone"]): string {
  return tone === "warn" ? "text-warning" : "text-foreground";
}

/**
 * The advice to draw: null when there is none, or when the member dismissed
 * this kind and subject in this project. A blocked store keeps the dismiss in
 * this state only, so it lasts for the page.
 */
function useShownAdvice(
  advice: MapAdvice | null,
  owner: { email: string; projectId: string } | null,
): [MapAdvice | null, () => void] {
  const key = owner && owner.email && owner.projectId ? adviceDismissKey(owner.email, owner.projectId) : "";
  const [held, setHeld] = useState<{ key: string; value: string | null }>({ key: "", value: null });
  let value = held.value;
  if (held.key !== key) {
    value = key && owner ? readAdviceDismiss(owner.email, owner.projectId) : null;
    setHeld({ key, value });
  }
  const dismiss = () => {
    if (!advice) return;
    const next = adviceDismissValue(advice);
    setHeld({ key, value: next });
    if (key && owner) writeAdviceDismiss(owner.email, owner.projectId, next);
  };
  return [advice && adviceDismissValue(advice) !== value ? advice : null, dismiss];
}

/** The body of the panel: the action, the reason, the numbers and Dismiss. No start, assign or dispatch control. */
export function AdviceBody({ advice, onDismiss }: { advice: MapAdvice; onDismiss: () => void }) {
  const numbers = Object.entries(advice.numbers);
  return (
    <div data-agent-advice-body="" className="space-y-1.5 p-3 text-foreground">
      <p className={`font-semibold ${adviceToneClass(advice.tone)}`}>{advice.action}</p>
      <p className="text-muted-foreground">{advice.reason}</p>
      {numbers.length > 0 ? (
        <dl aria-label={ADVICE_COPY.numbers} className="grid grid-cols-[auto_auto] justify-start gap-x-3 gap-y-0.5">
          {numbers.map(([name, n]) => (
            <div key={name} data-agent-advice-number={name} className="contents">
              <dt className="text-muted-foreground">{ADVICE_NUMBER_LABELS[name] ?? name}</dt>
              <dd className="tabular-nums">{adviceNumberText(name, n)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <div className="flex justify-end pt-1">
        <Button variant="ghost" size="sm" data-agent-advice-dismiss="" onClick={onDismiss}>
          {ADVICE_COPY.dismiss}
        </Button>
      </div>
    </div>
  );
}

/** The chip, and its panel on the `InfoTip` pattern: `AnchoredPanel` and the one outside-click walk. */
export function AdviceChip({
  advice,
  onDismiss,
  defaultOpen = false,
}: {
  advice: MapAdvice;
  onDismiss: () => void;
  /** Starts open. For a test render only. */
  defaultOpen?: boolean;
}) {
  const [{ open }, dispatch] = useReducer(infoTipReducer, { open: defaultOpen });
  const root = useRef<HTMLSpanElement | null>(null);
  const [anchor, setAnchor] = useState<HTMLSpanElement | null>(null);
  const [fit, setFit] = useState<{ align: "start" | "end"; width: number }>({ align: "start", width: INFO_TIP_WIDTH });
  const panelId = useId();
  // Stable, as in `InfoTip`: a ref callback that sets state must not change on each render.
  const attach = useCallback((node: HTMLSpanElement | null) => {
    root.current = node;
    setAnchor(node);
  }, []);

  const toggle = () => {
    if (!open && anchor) setFit(infoTipFit(anchor.getBoundingClientRect(), window.innerWidth));
    dispatch({ type: "click" });
  };

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) =>
      dispatch({ type: "outside", dismiss: shouldDismiss(event.target as Element | null, domClickWalk(root.current)) });
    // As `InfoTip` does: Escape closes the panel only when the member is in it, or no other popup is open.
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const active = document.activeElement;
      const panel = document.getElementById(panelId);
      const inTip = Boolean(active && (root.current?.contains(active) || panel?.contains(active)));
      const otherPopup = Array.from(document.querySelectorAll(`[${PREVENT_OUTSIDE_CLICK}]`)).some((node) => node !== panel);
      if (!takesEscape(inTip, otherPopup)) return;
      event.stopPropagation();
      event.preventDefault();
      dispatch({ type: "close" });
      if (inTip) root.current?.querySelector("button")?.focus();
    };
    document.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey, true);
    };
  }, [open, panelId]);

  return (
    <span
      ref={attach}
      data-agent-advice=""
      data-agent-advice-tone={advice.tone}
      className="inline-flex min-w-0 max-w-full"
    >
      <Button
        variant="text"
        size="none"
        layout="inline-flex min-w-0 max-w-[32rem] items-center gap-1 rounded px-1 text-xs"
        title={advice.reason}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={toggle}
      >
        <Icon name="Lightbulb" size={12} aria-hidden className={adviceToneClass(advice.tone)} />
        <span className="sr-only">{ADVICE_COPY.label}: </span>
        <span className={`min-w-0 truncate ${adviceToneClass(advice.tone)}`}>{advice.action}</span>
      </Button>
      <AnchoredPanel
        anchor={anchor}
        open={open}
        align={fit.align}
        maxHeight={480}
        className="text-xs"
        panelProps={{ id: panelId, role: "dialog", "aria-label": ADVICE_COPY.label }}
      >
        <div style={{ width: fit.width - 2 }}>
          <AdviceBody
            advice={advice}
            onDismiss={() => {
              dispatch({ type: "close" });
              onDismiss();
            }}
          />
        </div>
      </AnchoredPanel>
    </span>
  );
}

/** AMR-7. The scale group: each count is a text button, and the note of the done fold is text. */
function ScaleGroup({
  facts,
  onScale,
  workingOn,
  topologyOn,
  wrap,
}: {
  facts: readonly ScaleFact[];
  onScale?: (f: ScaleFilter) => void;
  workingOn: boolean;
  topologyOn: Topology | null;
  /** At md and wider the group wraps with the line. Under md it stays one row in the ScrollStrip. */
  wrap: boolean;
}) {
  return (
    <div
      role="group"
      aria-label={SCALE_LABEL}
      data-agent-program-scale=""
      className={`flex items-center gap-x-1.5 ${wrap ? "flex-wrap gap-y-1" : "shrink-0 flex-nowrap"}`}
    >
      {facts.map((fact, i) => {
        const filter = fact.filter;
        return (
          <span key={fact.key} className="inline-flex items-center gap-x-1.5">
            {filter && onScale ? (
              <Button
                variant="text"
                size="none"
                layout="inline-flex items-center gap-1 whitespace-nowrap rounded px-1 text-xs"
                selected={(filter.kind === "working" && workingOn) || (filter.kind === "topology" && filter.topology === topologyOn)}
                data-agent-scale-fact={fact.key}
                title={fact.title}
                onClick={() => onScale(filter)}
              >
                {fact.text}
              </Button>
            ) : (
              <span data-agent-scale-fact={fact.key} className="whitespace-nowrap text-muted-foreground">
                {fact.text}
              </span>
            )}
            {i < facts.length - 1 ? (
              <span aria-hidden className="text-muted-foreground">
                ·
              </span>
            ) : null}
          </span>
        );
      })}
    </div>
  );
}

function Fact({ fact, station, onFilter }: { fact: ProgramFact; station: StationKey | null; onFilter?: (f: ProgramFilter) => void }) {
  if (fact.value === null) {
    return (
      <span data-agent-program-fact={fact.key} className="whitespace-nowrap text-muted-foreground">
        {fact.label} <span aria-hidden>{NO_DATA}</span>
        <span className="sr-only">{NO_DATA_WORDS}</span>
      </span>
    );
  }
  if (fact.filter && onFilter) {
    const filter = fact.filter;
    return (
      <Button
        variant="text"
        size="none"
        layout="inline-flex items-center gap-1 whitespace-nowrap rounded px-1 text-xs"
        selected={filterOn(filter, station)}
        data-agent-program-fact={fact.key}
        onClick={() => onFilter(filter)}
      >
        {factText(fact)}
      </Button>
    );
  }
  if (fact.help && fact.help.length > 0) {
    // AMR-16: the rule of the fact sits in the one help control, so a tap and a key reach it.
    return (
      <span data-agent-program-fact={fact.key} className="inline-flex items-center gap-0.5 whitespace-nowrap text-foreground">
        {factText(fact)}
        <InfoTip label={`How ${fact.label} is counted`} title={fact.label}>
          {fact.help.map((line) => (
            <p key={line} data-agent-program-help="">
              {line}
            </p>
          ))}
        </InfoTip>
      </span>
    );
  }
  return (
    <span
      data-agent-program-fact={fact.key}
      data-agent-program-tone={fact.tone}
      title={fact.title}
      className={`whitespace-nowrap ${fact.tone === "warn" ? "text-warning" : "text-foreground"}`}
    >
      {factText(fact)}
    </span>
  );
}

function GroupBody({
  group,
  station,
  onFilter,
}: {
  group: ProgramGroup;
  station: StationKey | null;
  onFilter?: (f: ProgramFilter) => void;
}) {
  if (groupEmpty(group)) {
    return (
      <span className="text-muted-foreground">
        <span aria-hidden>{NO_DATA}</span>
        <span className="sr-only">{NO_DATA_WORDS}</span>
      </span>
    );
  }
  const facts = group.facts;
  return (
    <>
      {facts.map((fact, i) => (
        // The dot ends the span of its fact, so a wrapped line never starts with it.
        <span key={fact.key} className="inline-flex items-center gap-x-1.5">
          <Fact fact={fact} station={station} onFilter={onFilter} />
          {i < facts.length - 1 ? (
            <span aria-hidden className="text-muted-foreground">
              ·
            </span>
          ) : null}
        </span>
      ))}
    </>
  );
}

export function AgentProgramStrip({
  groups,
  station = null,
  onFilter,
  compact = false,
  scale = null,
  onScale,
  workingOn = false,
  topologyOn = null,
  advice = null,
  adviceOwner = null,
}: AgentProgramStripProps) {
  const [shownAdvice, dismissAdvice] = useShownAdvice(advice, adviceOwner);
  // No read, no strip: never an empty bordered line.
  if (groups.length === 0) return null;
  // AMR-18: at most one chip, after the groups. It is not on a card.
  const chip = shownAdvice ? <AdviceChip advice={shownAdvice} onDismiss={dismissAdvice} /> : null;
  if (compact) {
    return (
      <section aria-label={PROGRAM_LABEL} data-agent-program="phone" className="flex flex-col gap-1.5">
        <h3 className="text-xs font-medium text-muted-foreground">{PROGRAM_LABEL}</h3>
        <ul className="flex flex-col divide-y divide-border rounded-lg border border-border bg-card">
          {groups.map((group) => (
            <li
              key={group.key}
              data-agent-program-group={group.key}
              className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 px-3 py-1.5 text-xs"
            >
              <span className="font-medium text-foreground">{group.label}</span>
              <GroupBody group={group} station={null} />
            </li>
          ))}
          {chip ? (
            <li data-agent-program-advice="" className="flex min-w-0 items-center px-2 py-1 text-xs">
              {chip}
            </li>
          ) : null}
        </ul>
      </section>
    );
  }
  const groupOf = (group: ProgramGroup, wrap: boolean) => (
    <div
      key={group.key}
      data-agent-program-group={group.key}
      className={`flex items-center gap-x-1.5 ${wrap ? "flex-wrap gap-y-1" : "shrink-0 flex-nowrap"}`}
    >
      <span className="whitespace-nowrap font-medium text-muted-foreground">{group.label}</span>
      <GroupBody group={group} station={station} onFilter={onFilter} />
    </div>
  );
  // AMR-7: the scale group comes first in both forms, before Now: it says how big the map is.
  const scaleOf = (wrap: boolean) =>
    scale && scale.length > 0 ? <ScaleGroup facts={scale} onScale={onScale} workingOn={workingOn} topologyOn={topologyOn} wrap={wrap} /> : null;
  return (
    <div data-agent-program="map" className="shrink-0 border-b border-border px-3 py-1.5 text-xs">
      {/* At md and wider: a row that wraps, so no fact hides behind an arrow. */}
      <div
        role="group"
        aria-label={PROGRAM_LABEL}
        data-agent-program-line="wrap"
        className="hidden flex-wrap items-center gap-x-5 gap-y-1 md:flex"
      >
        {scaleOf(true)}
        {groups.map((group) => groupOf(group, true))}
        {chip}
      </div>
      {/* Under md: one ScrollStrip row, with a fade and an arrow at an edge with facts behind it. */}
      <div data-agent-program-line="scroll" className="flex md:hidden">
        <ScrollStrip label={PROGRAM_LABEL} className="flex-nowrap gap-x-5 whitespace-nowrap">
          {scaleOf(false)}
          {groups.map((group) => groupOf(group, false))}
          {chip}
        </ScrollStrip>
      </div>
    </div>
  );
}

export default AgentProgramStrip;
