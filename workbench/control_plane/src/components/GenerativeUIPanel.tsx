"use client";

/**
 * GenerativeUIPanel — renders AG-UI generative-UI payloads inline in chat.
 *
 * M2.6 foundation: agents can push structured state (STATE_SNAPSHOT) and named
 * CUSTOM events to the frontend without per-agent UI code. Until typed renderers
 * exist (M3: clickup_task_card, zoho_deal_chip, approval_request, …) this panel
 * renders a generic, readable view: tables for array/object state and a labelled
 * card per custom event. A renderer registry keyed by `name` plugs in later.
 */

import GenerativeUINode from "@/components/GenerativeUINode";
import Icon from "@/components/Icon";
import { ToolCardShell } from "@/components/ToolCardShell";

type Json = unknown;

interface GenerativeUIPanelProps {
  agentState?: Record<string, unknown>;
  customEvents?: { name: string; value: unknown }[];
}

/** Render a primitive/array/object value as compact, readable JSX. */
function JsonView({ value }: { value: Json }): React.ReactElement {
  if (value === null || value === undefined) {
    return <span className="text-muted-foreground">—</span>;
  }
  if (Array.isArray(value)) {
    // Array of objects → table; array of primitives → comma list.
    const allObjects =
      value.length > 0 && value.every((v) => v && typeof v === "object" && !Array.isArray(v));
    if (allObjects) {
      const cols = Array.from(
        new Set(value.flatMap((row) => Object.keys(row as object))),
      );
      return (
        <div className="overflow-x-auto glass:rounded-[10px] glass:bg-secondary">
          <table className="w-full text-left text-xs glass:text-footnote">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                {cols.map((c) => (
                  <th key={c} className="px-2 py-1 font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {value.map((row, i) => (
                <tr key={i} className="border-b border-border/60">
                  {cols.map((c) => (
                    <td key={c} className="px-2 py-1 align-top text-foreground">
                      <JsonView value={(row as Record<string, unknown>)[c]} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    return (
      <span className="text-foreground">
        {value.map((v) => String(v)).join(", ")}
      </span>
    );
  }
  if (typeof value === "object") {
    return (
      <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
        {Object.entries(value as Record<string, unknown>).map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="text-foreground">
              <JsonView value={v} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  return <span className="text-foreground">{String(value)}</span>;
}

/**
 * Events this panel must NOT show:
 *  • HITL control events (ask_questions / ask_user / confirm) — rendered by the
 *    inline ElicitationCard / ConfirmationCard, not a generic data view. Filtered
 *    so sessions persisted by older builds don't show a stale "Interactive view".
 *  • generative_ui — the on-the-fly UI tree is ALREADY rendered inline, as a
 *    first-class element with onAction, in MessageBubble. Showing it again inside
 *    this collapsible blue "Interactive view" fold duplicates it (a read-only
 *    copy) and crowds the chat with an AG-UI pill on every emit. The inline copy
 *    is the canonical one; keep this panel for state snapshots + other events.
 */
const PANEL_HIDDEN_EVENTS = new Set([
  "elicitation_requested",
  "user_input_requested",
  "confirmation_requested",
  // A closed card. The chat translator saves every custom event on the
  // message, so a reloaded thread carries this one too.
  "confirmation_resolved",
  // A question card that the server closed (ASK-1): saved on the message too.
  "question_resolved",
  // A refused approve (task 3827): saved on the message like the one above.
  "confirmation_not_done",
  // WT-6a: the Undo of an archive receipt. The receipt line draws it.
  "confirmation_undo",
  // SBX-3b: the row results of a held sandbox card. The receipt line draws them.
  "confirmation_row_results",
  "generative_ui",
  // A dispatched browser action (H-164): a side effect with nothing to show.
  "frontend_tool",
  // The one assistant's mailbox mark (§7.1.1 rule 6). The transcript draws
  // it as a line, so the fold must not show it again as data.
  "email_mailbox_mark",
  // The "used your profile" mark (PZ-20b). The message footer draws it.
  "assistant_profile_used",
  // A file the turn wrote. `ArtifactCard` already renders it, with Open and
  // Download; the fold showed the same event again as raw data (UX review
  // 2026-09-23).
  "artifact_created",
  "artifact_updated",
  // The tier of one model request (WS-45 S2). A label, not a view: the
  // answer's details menu names it (S3), and raw JSON here would show a
  // fold on every answer of a covered agent.
  "ai.route",
  // An app update cut the run (incident 2026-10-09). The chat draws the
  // "interrupted" notice with Continue for it (`lib/chatRecovery.ts`).
  "run_interrupted",
  // The offer of the pill "Continue in a fresh chat" (WT-2). The chat draws
  // the pill, and the fold must not show the event as data.
  "chat_continue_offer",
  // The switch line of a turn that loaded another tool pack (WT-4). The
  // chat draws one line, and the fold must not show the event as data.
  "chat_pack_switched",
  // The step-line mark of a turn (task 5843, `lib/stepNarration.ts`). A
  // label: the chat draws the step lines, and the fold shows no data for it.
  "step_narration",
  // The map card of show_map (STU-MAPS MAPS-1b-i). `MapToolCard` draws it, so the fold must not
  // show its points again as data.
  "map_card",
]);

/** A typed renderer for a specific custom-event `name`, returning the card body
 *  (the panel supplies the wrapper). */
export type CustomEventRenderer = (value: unknown) => React.ReactNode;

/**
 * name → renderer registry.  Empty by default: an unregistered event falls back
 * to the generic JsonView below.  Register a typed card here (e.g.
 * `CUSTOM_EVENT_RENDERERS.clickup_task_card = (v) => <ClickupTaskCard data={v} />`)
 * and it renders automatically — no change to this panel.  This is the "renderer
 * registry keyed by name" the module docstring referred to.
 */
export const CUSTOM_EVENT_RENDERERS: Record<string, CustomEventRenderer> = {
  // generative_ui is filtered out before this registry (PANEL_HIDDEN_EVENTS) —
  // it renders inline in MessageBubble with onAction, so this entry is a
  // read-only fallback that only fires if that filter is ever removed.
  generative_ui: (value) => <GenerativeUINode spec={value} />,
  // Typed approval card — a richer, self-describing confirmation surface than
  // the generic JSON view. Interactive approval still flows through the
  // blocking ConfirmationCard/HITL path; this renders an informational record.
  approval_request: (value) => {
    const v = (value ?? {}) as Record<string, unknown>;
    return (
      <div className="space-y-1">
        <div className="text-[12px] font-semibold text-foreground glass:text-subhead">
          {String(v.title ?? "Approval request")}
        </div>
        {v.detail != null && (
          <div className="text-[12px] text-muted-foreground">{String(v.detail)}</div>
        )}
        {v.status != null && (
          <span className="inline-block text-[10px] px-1.5 py-0.5 rounded border border-border text-muted-foreground">
            {String(v.status)}
          </span>
        )}
      </div>
    );
  },
};

/**
 * State keys the fold must NOT show. `segments` and `todos` are the chat's own
 * bookkeeping: the answer text and the plan, both already drawn by the
 * message. A reloaded message whose state held only these drew an empty
 * "Interactive view" fold (WS-27bm S8 visual review, 2026-09-24).
 */
export const STATE_HIDDEN_KEYS: ReadonlySet<string> = new Set(["segments", "todos"]);

/** The part of an agent state worth showing, or null when nothing is. Pure. */
export function displayableState(
  agentState: Record<string, unknown> | null | undefined,
): Record<string, unknown> | null {
  if (!agentState || typeof agentState !== "object") return null;
  const kept = Object.entries(agentState).filter(([k]) => !STATE_HIDDEN_KEYS.has(k));
  return kept.length ? Object.fromEntries(kept) : null;
}

export default function GenerativeUIPanel({
  agentState,
  customEvents,
}: GenerativeUIPanelProps): React.ReactElement | null {
  const displayEvents = (customEvents ?? []).filter(
    (ev) => !PANEL_HIDDEN_EVENTS.has(ev.name),
  );
  const shownState = displayableState(agentState);
  const hasState = shownState !== null;
  const hasCustom = displayEvents.length > 0;
  if (!hasState && !hasCustom) return null;

  // The fold is the shared tool card (`ToolCardShell`): one toggle, one
  // header and one chevron with every other chat card (owner report,
  // 2026-10-13: this row drew text triangles on a bare button). Closed at
  // first, and a closed card mounts nothing.
  return (
    <div className="mt-3">
      <ToolCardShell title="Interactive view" icon={<Icon name="LayoutTemplate" size={13} />} defaultCollapsed>
        <div className="space-y-3">
          {hasState && (
            <div className="rounded-md bg-card/50 p-2 glass:rounded-[10px] glass:bg-secondary glass:p-3">
              <JsonView value={shownState} />
            </div>
          )}
          {hasCustom &&
            displayEvents.map((ev, i) => {
              const renderer = CUSTOM_EVENT_RENDERERS[ev.name];
              return (
                <div key={i} className="rounded-md bg-card/50 p-2 glass:rounded-[10px] glass:bg-secondary glass:p-3">
                  {renderer ? (
                    renderer(ev.value)
                  ) : (
                    <>
                      <div className="mb-1 text-[10px] uppercase tracking-wide text-muted-foreground">
                        {ev.name || "custom"}
                      </div>
                      <JsonView value={ev.value} />
                    </>
                  )}
                </div>
              );
            })}
        </div>
      </ToolCardShell>
    </div>
  );
}
