"use client";

/**
 * The Agents view · the work path of the picked task (WS-MCP AMR-11, task
 * 4229, `agent_coordination.md` §3.12.15).
 *
 * Reading this as: one section of the details dock, under the task rows and
 * above the run panel. It matches the job list of AMR-6 beside it: the same
 * small head, the same squares and the same link icon.
 *
 * A member picks a task in the dock and sees one path of its steps, from
 * Claimed to Live. The current step is a chip. A failed or late step takes the
 * AMR-9 tone. A handoff stands inline, with the giver and the taker. On a
 * desktop the path is one row that wraps, with an arrow between two items. On
 * a phone it is a vertical list.
 *
 * ⚠️ Every name is untrusted text, drawn as text. A link draws only when
 * `safeLink` kept it (http or https), and it opens with `noopener noreferrer`.
 * Each colour is a token of `statusAccent.ts`, through `agentBaton.ts`.
 */
import Icon from "@/components/Icon";
import { AGENT_DONE_KEY, agentMarkFill } from "@/lib/statusAccent";

import { NO_DATA_MARK, toneChip, toneMark } from "../lib/agentBaton";
import {
  type PathItem,
  type PathStep,
  type WorkPath,
  WORK_PATH_LABEL,
  handoffWords,
  stepTime,
  stepWords,
} from "../lib/agentWorkPath";

/**
 * The list classes. A phone reads a vertical list. From `md` the path is one
 * row that wraps. The dock and the phone sheet share this body, so a
 * breakpoint, not a prop, picks the layout.
 */
export const PATH_LIST_CLASS = "flex flex-col gap-1 md:flex-row md:flex-wrap md:items-center md:gap-x-1 md:gap-y-1.5";

function mark(s: PathStep): string {
  if (s.status === "current") return s.tone === "ok" ? agentMarkFill("working") : toneMark(s.tone);
  if (s.tone === "failed") return toneMark("failed");
  if (s.status === "done") return agentMarkFill(AGENT_DONE_KEY);
  return NO_DATA_MARK;
}

function StepLink({ s }: { s: PathStep }) {
  if (!s.link) return null;
  return (
    <a
      href={s.link}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`Open ${s.label}`}
      title={s.link}
      data-agent-path-link=""
      className="inline-flex shrink-0 items-center text-primary hover:underline"
    >
      <Icon name="ExternalLink" size={11} aria-hidden />
    </a>
  );
}

function Step({ s, nowMs }: { s: PathStep; nowMs: number }) {
  const inner = [s.who, s.role, s.note].filter(Boolean).join(", ");
  const when = stepTime(s.at, nowMs);
  const current = s.status === "current";
  const ink = s.status === "todo" ? "text-muted-foreground" : "text-foreground";
  return (
    <span
      className={`inline-flex min-w-0 items-center gap-1.5 text-xs ${current ? `rounded-full px-1.5 py-0.5 ${toneChip(s.tone)}` : ink}`}
      title={stepWords(s, nowMs)}
    >
      <i aria-hidden className={`block size-2 shrink-0 rounded-xs ${mark(s)}`} />
      <span className={`min-w-0 break-words ${current ? "font-medium" : ""}`}>
        {s.label}
        {inner ? <span className={current ? "" : "text-muted-foreground"}> ({inner})</span> : null}
      </span>
      {when ? <span className="shrink-0 tabular-nums text-muted-foreground">{when}</span> : null}
      <StepLink s={s} />
    </span>
  );
}

function Item({ item, nowMs, last }: { item: PathItem; nowMs: number; last: boolean }) {
  const arrow = last ? null : (
    <Icon name="ArrowRight" size={11} className="hidden shrink-0 text-muted-foreground md:inline" aria-hidden />
  );
  if (item.kind === "handoff") {
    return (
      <li
        className="flex min-w-0 items-center gap-1 text-xs text-muted-foreground"
        data-agent-path-handoff=""
        aria-label={handoffWords(item.handoff, nowMs)}
      >
        <Icon name="ArrowRightLeft" size={11} className="shrink-0" aria-hidden />
        <span className="min-w-0 break-words">{handoffWords(item.handoff, nowMs)}</span>
        {arrow}
      </li>
    );
  }
  const s = item.step;
  return (
    <li
      className="flex min-w-0 items-center gap-1"
      data-agent-path-step={s.key}
      data-agent-path-status={s.noData ? "no-data" : s.status}
      data-agent-path-tone={s.tone}
      aria-current={s.status === "current" ? "step" : undefined}
      aria-label={stepWords(s, nowMs)}
    >
      <Step s={s} nowMs={nowMs} />
      {arrow}
    </li>
  );
}

/** The path of one task, or nothing when the read gives no stages. */
export function AgentWorkPath({ path, nowMs }: { path: WorkPath | null; nowMs: number }) {
  if (!path) return null;
  return (
    <section aria-label={WORK_PATH_LABEL} className="flex flex-col gap-1" data-agent-work-path="">
      <h4 className="text-[11px] font-medium text-muted-foreground">{WORK_PATH_LABEL}</h4>
      <ol className={PATH_LIST_CLASS}>
        {path.items.map((item, i) => (
          <Item
            key={item.kind === "step" ? item.step.key : `h${i}`}
            item={item}
            nowMs={nowMs}
            last={i === path.items.length - 1}
          />
        ))}
      </ol>
    </section>
  );
}

export default AgentWorkPath;
