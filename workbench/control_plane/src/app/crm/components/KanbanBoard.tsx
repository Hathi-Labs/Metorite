"use client";

/**
 * The kanban — the deals board is the landing view (specs/crm_app.md §5
 * surface 1), and CRM-Q3 draws the Leads board through the same component.
 * `entity` picks the card and the lane header. The drop, the lane and the
 * Mirror-mode rule are shared, so the two boards cannot disagree about them.
 *
 * Deal lanes are the chosen pipeline's stages in `orderLanes` order, colored.
 * The page may hide the empty ones (`lib/emptyStages.ts`). Lead lanes
 * are the Lead Status values. Cards carry name / company / amount / owner /
 * stage-age, and the next activity (CRM-X3, `lib/nextActivity.ts`). Dragging a card issues a `PATCH` of `status_id`. Each deal lane
 * header shows its count and ₹ total for the WHOLE lane, not the page of cards
 * returned.
 *
 * The geometry, the move plan and the optimistic re-tally are pure and live
 * in ../lib/board.ts — this file is the pixels and the HTML5 drag events.
 *
 * CRM-X8b: a member chooses the fields of a card, folds a lane to a narrow
 * strip, and can put the won and the lost deals in one lane. The rules are in
 * ../lib/boardShape.ts. A folded lane and each stage row of the closed lane
 * bind the same three drop handlers (`dropProps`), so a stage move does not
 * change.
 *
 * CRM-X10b: at phone width the board draws ONE lane, and a picker above it
 * chooses the lane. Each card has "Move to…", a list of stages, for a move with
 * no drag. It calls the same `onMove` as a drop. The rules are in
 * ../lib/phoneLane.ts. At any other width the board is as before.
 *
 * WS-53 CRM-C2: a lane is the shared `BoardColumn`, and a card is the shared
 * `TaskCardShell`. So this board has the shape of the Projects and My Tasks
 * boards. The lane colour is `stageAccent`, in the inset chip of the header.
 */

import { Board } from "@/components/board/Board";
import { BoardColumn } from "@/components/board/BoardColumn";
import { StageChip } from "@/components/board/StageChip";
import Icon from "@/components/Icon";
import { TaskCardShell, TaskCardTitle } from "@/components/TaskCardShell";
import { TaskMeta } from "@/components/TaskMeta";
import Button from "@/components/ui/Button";
import InfoTip from "@/components/ui/InfoTip";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonBoard } from "@/components/ui/Skeleton";
import { useViewMode } from "@/components/ViewModeProvider";
import { accentForHue } from "@/lib/statusAccent";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import type { MetaChip } from "@/lib/taskCard";
import { useEffect, useRef, useState } from "react";
import {
  dealForecastLine,
  leadForecastLines,
  needsLostReason,
  planMove,
  rotLevel,
  ROT_TONES,
  stageAccent,
  stageIcon,
  type BoardLane,
  type DealMove,
  type LeadLane,
  type RotLevel,
} from "../lib/board";
import {
  cardFacts,
  cardNextChip,
  groupsClosed,
  shownCardFields,
  splitClosed,
  toggleId,
  type CardFact,
} from "../lib/boardShape";
import { cardLabel } from "../lib/cardLabel";
import { helpNames, termText, type HelpNames, type ModuleHelp } from "../lib/moduleHelp";
import { HelpLink } from "./ModuleHelpLine";
import { isLocked, type CrmMode } from "../lib/connect";
import { isRetired } from "../lib/emptyStages";
import { ownerName, type FieldDef } from "../lib/fields";
import { money, stageAgeLabel } from "../lib/format";
import { CLOSED_CHOICE, laneChoices, moveTargets, MOVE_LABEL, shownChoice, showsMoveTo } from "../lib/phoneLane";
import { plusLabel } from "../lib/reports";
import { STATUS_TYPE_LABELS } from "../lib/settings";
import { useCompactMoney } from "../lib/useCompactMoney";
import { nextActivityChip } from "../lib/nextActivity";
import type { Deal, Lead, Status } from "../lib/types";
import type { BoardShapeControl } from "../lib/useBoardShape";

type Card = Deal | Lead;

/** The name of the lane that holds the won and the lost deals. */
export const CLOSED_LANE_TITLE = "Won and lost";

export default function KanbanBoard({
  entity = "deals",
  lanes,
  loading,
  readOnly = false,
  onMove,
  onOpen,
  hiddenEmpty = 0,
  mode = null,
  cursorId = null,
  emptyNote,
  help,
  onNew,
  names,
  onMore,
  moreLane = null,
  failed = false,
  shape = null,
  fieldDefs = null,
}: {
  /** Which record the cards are. Deals unless stated. */
  entity?: "deals" | "leads";
  lanes: BoardLane[] | LeadLane[];
  loading: boolean;
  /** Mirror mode: Zoho owns every record, so no card drags (CRM-Z7). */
  readOnly?: boolean;
  /** `lostReason` is resolved by the caller before the move is sent — the
   *  gateway refuses a lost move without one BEFORE writing anything. */
  onMove: (move: DealMove, target: Status) => void;
  onOpen: (id: string) => void;
  /** How many empty stages the page hid (`lib/emptyStages.ts`). */
  hiddenEmpty?: number;
  /** The CRM mode. In Mirror mode a lane colour skips the stored `gray` (CRM-C2). */
  mode?: CrmMode;
  /** The record that the sheet shows. Its card wears the cursor ring (CRM-X4). */
  cursorId?: string | null;
  /**
   * CRM-Q17b item 4: the caller gives it when no lane holds a record. It says
   * why: a filter, a module that Zoho turned off, or no record yet.
   */
  emptyNote?: string;
  /**
   * CRX-HELP: what this board is for. An empty board, with no filter on, says
   * it, offers "What is a deal?" and the add button.
   */
  help?: ModuleHelp;
  /** The add button of an empty board. Absent: the caller may not create. */
  onNew?: () => void;
  /** The org's record names, for the tips of the lane heads. */
  names?: HelpNames;
  /**
   * "Show more" in a lane whose count is larger than its cards: read the
   * next page of that lane. Omitted, no lane draws the button.
   */
  onMore?: (statusId: string) => void;
  /** The lane whose next page is loading (the button shows its spinner). */
  moreLane?: string | null;
  /** The last read failed. With no lane to show, the board says so (CRM-U15). */
  failed?: boolean;
  /**
   * The member's choices for this board (CRM-X8b). Omitted, the board draws
   * the standard card, no lane folds and no lane is merged.
   */
  shape?: BoardShapeControl | null;
  /** The custom fields that a card can show. */
  fieldDefs?: FieldDef[] | null;
}) {
  const [dragging, setDragging] = useState<Card | null>(null);
  const [over, setOver] = useState<string | null>(null);
  // CRM-X10b: the phone shows one lane. The pick lives in this component only.
  const { isMobile: phone } = useViewMode();
  const [phonePick, setPhonePick] = useState<string | null>(null);
  const isDeals = entity === "deals";
  const fields = shownCardFields(entity, shape?.shape.cardFields ?? null, fieldDefs);
  const folded = new Set(shape?.shape.folded ?? []);
  const openClosed = new Set(shape?.shape.openClosed ?? []);
  // A fold moves its button to another place in the page, so the focus goes
  // back to it. Without this the keyboard falls to the top of the page.
  const refocus = useRef<string | null>(null);
  const foldedKey = shape?.shape.folded.join(" ") ?? "";
  useEffect(() => {
    const id = refocus.current;
    if (!id) return;
    refocus.current = null;
    document.querySelector<HTMLElement>(`[data-lane-fold="${CSS.escape(id)}"]`)?.focus();
  }, [foldedKey]);

  if (loading && lanes.length === 0) {
    // CRM-U15: the first read of a board shows lanes to come, not blank space.
    return <SkeletonBoard className="flex-1" />;
  }

  if (!loading && lanes.length === 0 && failed) {
    // CRM-U15: the read failed and the old lanes are gone. The banner above
    // holds the error and Retry. This line stops the "no stage" hint, which
    // would say something false.
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
        <p className="text-sm text-muted-foreground">The board did not load.</p>
      </div>
    );
  }

  if (!loading && lanes.length === 0 && hiddenEmpty > 0) {
    // Every stage is empty and hidden. Say so, and do not claim that no
    // stage exists.
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
        <p className="text-sm text-muted-foreground">{emptyNote ?? "No deals match this view."}</p>
        <p className="max-w-sm text-xs text-muted-foreground">
          {hiddenEmpty} empty {hiddenEmpty === 1 ? "stage is" : "stages are"} hidden. Turn on
          &quot;Empty stages&quot; in Board options to show {hiddenEmpty === 1 ? "it" : "them"}.
        </p>
      </div>
    );
  }

  if (!loading && lanes.length === 0) {
    // CRM-Q17b item 4: a Mirror board with no stage and no record says why,
    // for example "Deals is turned off in your Zoho." A Native board keeps
    // the hint, because there a stage is the next step.
    if (readOnly && emptyNote) {
      return (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
          <p className="text-sm text-muted-foreground">{emptyNote}</p>
        </div>
      );
    }
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
        <p className="text-sm text-muted-foreground">
          {isDeals ? "No deal stages are configured yet." : "No lead statuses are set yet."}
        </p>
        <p className="max-w-sm text-xs text-muted-foreground">
          {isDeals
            ? "Stages are set in CRM settings."
            : "Lead statuses are set in CRM settings."}
        </p>
      </div>
    );
  }

  const all = lanes as Array<BoardLane | LeadLane>;
  // CRM tidy 3a: with "Won and Lost at the end", the open stages in order, then
  // the won and the lost apart. Off, the board keeps the saved order (D137).
  const { open, closed } = groupsClosed(shape?.shape) ? splitClosed(all) : { open: all, closed: [] };

  /** The three drop handlers of one stage: a lane, folded or not, or a row of the closed lane. */
  const dropProps = (status: Status) => ({
    onDragOver: (e: React.DragEvent) => {
      e.preventDefault();
      setOver(status.id);
    },
    onDragLeave: () => setOver((v) => (v === status.id ? null : v)),
    onDrop: (e: React.DragEvent) => {
      e.preventDefault();
      setOver(null);
      if (!dragging || readOnly) return;
      const move = planMove(dragging, status.id);
      setDragging(null);
      // A drop back into the same lane is not a transition: sending
      // it would write a dwell of zero and a "Proposal → Proposal"
      // line onto the timeline.
      if (move) onMove(move, status);
    },
  });

  // CRM-X10b: the stages that "Move to…" lists, in board order.
  const targetsOf = (lane: BoardLane | LeadLane) =>
    phone && !readOnly ? moveTargets(all, lane.status.id) : [];

  const cardsOf = (lane: BoardLane | LeadLane) =>
    (lane.rows as Card[]).map((card) => (
      <RecordCard
        key={card.id}
        phone={phone}
        targets={targetsOf(lane)}
        onMoveTo={(target) => {
          const move = planMove(card, target.id);
          if (move) onMove(move, target);
        }}
        entity={entity}
        card={card}
        locked={readOnly}
        mode={mode}
        atCursor={card.id === cursorId}
        warnLost={needsLostReason(card, lane.status)}
        // WS-26h rot: presentation only. The card's EXISTING
        // stage-age badge changes colour and nothing else moves,
        // closes or hides — discipline by visibility, not locks.
        rot={rotLevel(
          (card as Deal).status_changed_at,
          isDeals ? lane.status.max_dwell_days : null,
        )}
        maxDwellDays={isDeals ? (lane.status.max_dwell_days ?? null) : null}
        // CRM-X3: overdue, today, later or none. A won or lost
        // lane gets no chip.
        next={cardNextChip(nextActivityChip(card.next_activity, lane.status.type), fields)}
        fields={fields}
        fieldDefs={fieldDefs}
        onDragStart={(e) => {
          // ⚠️ Firefox refuses to START a drag unless dragstart
          // sets something on the dataTransfer — without this the
          // board is inert there while working everywhere else.
          e.dataTransfer.setData("text/plain", card.id);
          e.dataTransfer.effectAllowed = "move";
          setDragging(card);
        }}
        onDragEnd={() => setDragging(null)}
        onOpen={() => onOpen(card.id)}
      />
    ));

  const moreButton = (lane: BoardLane | LeadLane) =>
    onMore && lane.rows.length < lane.count ? (
      <Button
        variant="secondary"
        size="sm"
        loading={moreLane === lane.status.id}
        onClick={() => onMore(lane.status.id)}
      >
        {showMoreLabel(lane.count - lane.rows.length)}
      </Button>
    ) : undefined;

  const foldButton = (status: Status, isFolded: boolean) => {
    const label = `${isFolded ? "Unfold" : "Fold"} ${status.name}`;
    return shape ? (
      <Button
        variant="ghost"
        size="icon-xs"
        className="shrink-0"
        icon={isFolded ? "ChevronsLeftRight" : "ChevronsRightLeft"}
        aria-label={label}
        title={label}
        aria-expanded={!isFolded}
        data-lane-fold={status.id}
        onClick={() => {
          refocus.current = status.id;
          shape.change({ folded: toggleId(shape.shape.folded, status.id) });
        }}
      />
    ) : undefined;
  };

  /** One open lane. On a phone it fills the width and does not fold. */
  const openLane = (lane: BoardLane | LeadLane, laneIndex: number) => {
    const isTarget = over === lane.status.id;
    const isFolded = !phone && folded.has(lane.status.id);
    return (
      <BoardColumn
        key={lane.status.id}
        // One ring for one column: the first stage carries the guide anchor.
        guideAnchor={laneIndex === 0}
        header={{
          accent: stageAccent(lane.status, mode),
          title: lane.status.name,
          count: lane.count,
          icon: stageIcon(lane.status.type),
        }}
        folded={isFolded}
        fullWidth={phone}
        headerActions={phone ? undefined : foldButton(lane.status, isFolded)}
        dropTarget={isTarget && !readOnly}
        // CRM-C3: a hidden stage, or one that Zoho no longer lists, shows
        // only with records, and says so.
        hidden={isRetired(lane.status)}
        empty={lane.rows.length === 0 ? "Nothing here" : undefined}
        totals={<LaneTotals lane={lane} isDeals={isDeals} names={names} />}
        footer={moreButton(lane)}
        {...dropProps(lane.status)}
        {...(DESIGN_REFRESH ? { "data-rf-crm-lane": "" } : {})}
      >
        {cardsOf(lane)}
      </BoardColumn>
    );
  };

  const noun = (n: number) => (isDeals ? (n === 1 ? "deal" : "deals") : n === 1 ? "lead" : "leads");

  /** The won and lost lane: narrow and quiet, at the end (CRM-X8b, tidy 3a). */
  const closedLane = () => (
    <BoardColumn
      key="closed"
      guideAnchor={open.length === 0}
      header={{
        accent: accentForHue("gray"),
        title: CLOSED_LANE_TITLE,
        // A count of cards. The lane draws no money of its own.
        count: closed.reduce((n, lane) => n + lane.count, 0),
        icon: "Archive",
      }}
      fullWidth={phone}
      // `data-quiet-lane` draws the lane narrow and dashed, with and without the
      // refresh look (globals.css). A phone shows the lane at full width.
      {...(phone ? {} : { "data-quiet-lane": "" })}
      {...(DESIGN_REFRESH ? { "data-rf-crm-lane": "" } : {})}
    >
      {closed.map((lane) => {
        const { status } = lane;
        const showing = openClosed.has(status.id);
        return (
          <div
            key={status.id}
            role="group"
            aria-label={`${status.name}, ${lane.count} ${noun(lane.count)}`}
            data-closed-stage={status.id}
            className={`tech-transition flex shrink-0 flex-col gap-2 rounded-md border border-border bg-background p-2 ${
              over === status.id && !readOnly ? "ring-2 ring-primary/40" : ""
            }`}
            {...dropProps(status)}
          >
            <div className="flex min-w-0 items-center gap-2">
              <StageChip
                accent={stageAccent(status, mode)}
                title={status.name}
                count={lane.count}
                icon={stageIcon(status.type)}
              />
              {isRetired(status) ? (
                <span className="shrink-0 text-[10px] text-muted-foreground">Hidden</span>
              ) : null}
            </div>
            <div className="px-1 text-[10px] text-muted-foreground">
              {/* The figures of this stage, as the gateway sent them. */}
              <LaneTotals lane={lane} isDeals={isDeals} paged={showing} />
            </div>
            {lane.count > 0 ? (
              <Button
                variant="ghost"
                size="sm"
                className="w-full justify-start"
                icon={showing ? "ChevronDown" : "ChevronRight"}
                aria-expanded={showing}
                aria-label={`${showing ? "Hide" : "Show"} the ${status.name} ${noun(2)}`}
                disabled={!shape}
                onClick={() =>
                  shape?.change({ openClosed: toggleId(shape.shape.openClosed, status.id) })
                }
              >
                {showing ? `Hide ${noun(2)}` : `Show ${noun(2)}`}
              </Button>
            ) : null}
            {showing ? cardsOf(lane) : null}
            {showing ? moreButton(lane) : null}
          </div>
        );
      })}
    </BoardColumn>
  );

  const emptyLine =
    !loading && emptyNote ? (
      // The lanes stay, so the stages stay in view (CRM-Q17b item 4).
      <div
        role="status"
        data-testid="board-empty-line"
        className="flex shrink-0 flex-wrap items-center gap-x-2 gap-y-1 border-b border-border px-4 py-2 text-xs text-muted-foreground"
      >
        <span>{emptyNote}</span>
        {help ? (
          <>
            <span>{help.purpose}</span>
            <HelpLink help={help} />
            {onNew ? (
              <Button variant="secondary" size="sm" icon="Plus" onClick={onNew}>
                {`New ${help.noun}`}
              </Button>
            ) : null}
          </>
        ) : null}
      </div>
    ) : null;

  if (phone) {
    // CRM-X10b: one lane, and a picker with each stage name and its count.
    const choices = laneChoices(open, closed, CLOSED_LANE_TITLE);
    const shown = shownChoice(phonePick, choices);
    const shownIndex = open.findIndex((lane) => lane.status.id === shown);
    return (
      <>
        {emptyLine}
        <div className="shrink-0 px-3 pt-3" data-phone-lane-picker="">
          <SelectButton
            label="Lane"
            prefix="Lane"
            widthClass="w-full"
            value={shown ?? ""}
            options={choices.map((choice) => ({
              value: choice.id,
              label: choice.label,
              hint: String(choice.count),
            }))}
            onChange={setPhonePick}
          />
        </div>
        <Board data-guide="crm.pipeline" className="flex-1" {...(DESIGN_REFRESH ? { "data-rf-crm-board": "" } : {})}>
          {shown === CLOSED_CHOICE
            ? closedLane()
            : shownIndex >= 0
              ? openLane(open[shownIndex], shownIndex)
              : null}
        </Board>
      </>
    );
  }

  return (
    <>
      {emptyLine}
      <Board data-guide="crm.pipeline" className="flex-1" {...(DESIGN_REFRESH ? { "data-rf-crm-board": "" } : {})}>
        {open.map(openLane)}
        {closed.length > 0 ? closedLane() : null}
      </Board>
    </>
  );
}

/** The label of the lane foot button: how many cards the lane still holds. */
export function showMoreLabel(remaining: number): string {
  return `Show more (${remaining} more)`;
}

/**
 * The stat block under a lane's chip (CRM-U6). A deal lane shows two figures
 * with labels. The total and the weighted total are always drawn, and zero
 * reads as zero. A lead lane shows the count and the expected conversions.
 *
 * The figures cover the whole lane. The cards below are one page of it. A
 * header that counted only the cards would understate the busy lane.
 */
function LaneTotals({
  lane,
  isDeals,
  paged = true,
  names,
}: {
  lane: BoardLane | LeadLane;
  isDeals: boolean;
  /** The org's record names, for the tip of the win chance (CRX-HELP). */
  names?: HelpNames;
  /** The cards of the lane show, so "showing N" has a meaning. */
  paged?: boolean;
}) {
  const compact = useCompactMoney();
  // The lane's other currencies (task 887). The app adds no two currencies.
  const plus = isDeals ? plusLabel(lane.others, (o) => o.amount) : "";
  // Only an open stage has a forecast to explain: won, lost and on hold have none.
  const forecasted = isDeals && !["won", "lost", "on_hold"].includes(lane.status.type);
  const tipNames = names ?? helpNames();
  const lines = isDeals
    ? {
        first: `${compact(lane.amount, lane.currency)} total`,
        second: dealForecastLine(lane.status, compact(lane.weighted, lane.currency)),
      }
    : (() => {
        const lead = leadForecastLines(lane);
        return { first: lead.count, second: lead.expected };
      })();
  return (
    <span className="flex flex-col gap-0.5 tabular-nums" data-testid="lane-stat-block">
      <span className="text-xs font-medium text-foreground">{lines.first}</span>
      <span className="text-muted-foreground">
        {lines.second}
        {forecasted ? (
          // CRX-HELP: the win chance and "weighted", in words.
          <InfoTip label="Win chance and weighted" title="Win chance and weighted">
            <p>{termText("win-chance", tipNames)}</p>
            <p>{termText("weighted", tipNames)}</p>
          </InfoTip>
        ) : null}
      </span>
      {isDeals && plus && (
        <span className="text-muted-foreground" data-testid="lane-other-currencies">
          {plus}
        </span>
      )}
      {paged && lane.rows.length < lane.count && (
        <span className="text-muted-foreground">showing {lane.rows.length}</span>
      )}
    </span>
  );
}

function RecordCard({
  entity,
  card,
  locked,
  atCursor,
  warnLost,
  rot,
  maxDwellDays,
  next,
  fields,
  fieldDefs,
  onDragStart,
  onDragEnd,
  onOpen,
  mode,
  phone,
  targets,
  onMoveTo,
}: {
  entity: "deals" | "leads";
  card: Card;
  /** Phone width: the card offers "Move to…" (CRM-X10b). */
  phone: boolean;
  /** The stages that "Move to…" lists. */
  targets: Status[];
  onMoveTo: (target: Status) => void;
  /** Mirror mode: the card never drags. */
  locked: boolean;
  mode: CrmMode;
  /** The sheet shows this record. `j` and `k` move it (CRM-X4). */
  atCursor: boolean;
  warnLost: boolean;
  rot: RotLevel;
  maxDwellDays: number | null;
  /** The next-activity chip, or null for none (`lib/nextActivity.ts`). */
  next: MetaChip | null;
  /** The fields that the member put on a card (CRM-X8b). */
  fields: ReadonlySet<string>;
  fieldDefs: FieldDef[] | null;
  onDragStart: (e: React.DragEvent) => void;
  onDragEnd: () => void;
  onOpen: () => void;
}) {
  const deal = entity === "deals" ? (card as Deal) : null;
  const lead = entity === "leads" ? (card as Lead) : null;
  const title = deal ? deal.name : (lead?.lead_name ?? "");
  const company = deal ? deal.organization_name : (lead?.organization_name ?? lead?.email);
  const detail = fields.has("company") ? company : null;
  const overdue = next?.tone === "danger";
  const facts: CardFact[] = cardFacts(card, fields, fieldDefs, detail);
  const showAmount = Boolean(deal) && fields.has("amount");
  const showAge = Boolean(deal) && fields.has("stage_age");
  const source = lead && fields.has("source") ? lead.lead_source : null;
  const showOwner = fields.has("owner");
  // The one rule of a drag and of "Move to…": Mirror mode and a record that
  // Zoho owns do not move here.
  const canMove = !locked && !isLocked(card as unknown as Record<string, unknown>, mode);
  return (
    <TaskCardShell
      // A record that Zoho owns does not move here (CRM-Z7): the write would
      // be refused, and a card that snaps back reads as a bug. In Mirror mode
      // no card moves at all.
      draggable={canMove}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onActivate={() => onOpen()}
      // A `role="button"` is read by its name only, so the name carries the
      // card: the money or the company, the next step and the warnings.
      ariaLabel={cardLabel({
        title,
        amount: deal && showAmount ? money(deal.amount, deal.currency) : null,
        detail,
        next,
        overdue,
        facts: facts.map((fact) => fact.text),
        stageAge: deal && showAge ? stageAgeLabel(deal.status_changed_at) : null,
        rot: deal && showAge ? rot : undefined,
        needsReason: warnLost,
      })}
      atCursor={atCursor}
      // A won or a lost deal is closed, not done. The lane chip says so, so
      // the card is not dimmed and not struck through.
      completed={false}
      // CRM-X3: an overdue card wears a red left edge. The shell draws it,
      // from the shared status colours.
      overdue={overdue}
    >
      <TaskCardTitle>{title}</TaskCardTitle>
      {/* organization_name is projected by the gateway's LEFT JOIN — the
          browser never joins the org list, which is paged at 100. */}
      {detail && (
        <p className="flex items-center gap-1 truncate text-[10px] text-muted-foreground">
          <Icon name="Building2" className="w-3 h-3 shrink-0" />
          {detail}
        </p>
      )}
      {next && <TaskMeta chips={[next]} />}
      {showAmount || showAge ? (
        <div className="flex items-center justify-between gap-2">
          {deal && showAmount ? (
            <span className="text-xs font-medium text-foreground">
              {money(deal.amount, deal.currency)}
            </span>
          ) : null}
          {deal && showAge ? (
            <span
              className={`ml-auto text-[10px] ${ROT_TONES[rot]}`}
              title={
                maxDwellDays === null
                  ? "Time in this stage"
                  : `Time in this stage — this stage allows ${maxDwellDays} day(s)`
              }
            >
              {stageAgeLabel(deal.status_changed_at)}
            </span>
          ) : null}
        </div>
      ) : null}
      {source ? <p className="truncate text-[10px] text-muted-foreground">{source}</p> : null}
      {facts.map((fact) => (
        <p
          key={fact.key}
          data-card-fact={fact.key}
          title={fact.text}
          className="truncate text-[10px] text-muted-foreground"
        >
          {fact.text}
        </p>
      ))}
      {showOwner || warnLost ? (
        <div className="flex items-center gap-1 text-[10px] text-muted-foreground">
          {showOwner ? (
            <>
              <Icon name="User" className="w-3 h-3 shrink-0" />
              <span className="truncate" title={card.owner_email ?? undefined}>
                {ownerName(card as unknown as Record<string, unknown>)}
              </span>
            </>
          ) : null}
          {warnLost && (
            <span className="ml-auto text-[10px] text-warning" title="Marking this lost will ask for a reason">
              needs reason
            </span>
          )}
        </div>
      ) : null}
      {showsMoveTo(phone, canMove, targets.length) ? (
        // The list sits in the card, so a tap or a key on it must not open the
        // record. A portalled list bubbles through React, so the wrapper stops both.
        <div
          data-card-move=""
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => e.stopPropagation()}
        >
          <SelectButton
            label={`Move ${title} to a stage`}
            widthClass="w-full"
            value=""
            prompt={MOVE_LABEL}
            options={targets.map((target) => ({
              value: target.id,
              label: target.name,
              hint:
                target.type === "won" || target.type === "lost"
                  ? STATUS_TYPE_LABELS[target.type]
                  : undefined,
            }))}
            onChange={(id) => {
              const target = targets.find((t) => t.id === id);
              if (target) onMoveTo(target);
            }}
          />
        </div>
      ) : null}
    </TaskCardShell>
  );
}
