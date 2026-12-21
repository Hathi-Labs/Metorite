"use client";

/**
 * `?tab=settings` — CRM settings (WS-26f f2, WS-53 CRM-Q3).
 *
 * The cards, in this order: Setup and sync (it holds the connection, CRM-X0),
 * Access, Deal stages, Lead statuses, Lost reasons, Fields, Field mapping and
 * Sync health. A card heading is the label of its rail row (CRM-C1). The page passes Setup and Access in for an admin. Fields is for an
 * admin. The Field map (CRM-Q7a) and Sync health (CRM-Q9) are for an admin in
 * Mirror mode. In Native mode the Field mapping section holds the
 * lead-conversion mapping (CRM-C6a), for a studio admin only. The Fields
 * section also holds Record names (CRM-Z10g), under the Fields card.
 *
 * **Sections** (WS-53 CRM-C1, crm_platform.md §20.4). With a `section`, the
 * component draws the cards of that section only, and the rail opens one
 * section at a time. `lib/settingsSections.ts` holds the list of sections.
 * With no `section`, it draws every card in one column, as before.
 *
 * The cards drive the EXISTING admin API: deal stages, lead statuses, lost
 * reasons. Before this existed the API was headless — every stage rename,
 * reorder or probability was a curl, which is the second half of why the live
 * board was wrong (§5.1's delivery gap 2).
 *
 * **The stage list is the board** (WS-53 CRM-U11, D137, §20.15). Deal stages
 * and Lead statuses are each one `StageList`: one row for each stage, in the
 * order of `orderLanes`, the function the board calls. A move saves at once
 * through the order route. Edit opens one `Modal` for the rest.
 *
 * **One way to save** (CRM-U17b-2b, crm_platform.md §20.21). Each control that
 * saves on change runs through `useAction` and shows a `SaveMark`: the stage
 * order, "Column order", the lost reason order, each Hidden box and a rename.
 * The writes and their Undo are in `../lib/saveUndo.ts`.
 *
 * Gated on `feature:crm` like the rest of the app (D-CRM-3 — the sales team
 * manages its own pipeline). The one control that needs more is the Zoho pull,
 * which is floored on `admin:access:manage` server-side; hiding it here is the
 * courtesy half.
 *
 * Native mode with several pipelines (CRM-Q2) shows one read-only section for
 * each, or `PipelineStages` (CRM-M3c) behind `CRM_STAGE_EDIT_ORGS`. Mirror mode takes any count of pipelines,
 * with a picker over the list.
 *
 * **Mirror mode** (WS-53 CRM-C3, crm_platform.md §20.6 item 14). Zoho owns the
 * stages, and an admin edits the Metorite overlay: the order, the win chance,
 * the colour, hide and the warning days. The sync never writes the overlay,
 * and nothing here writes Zoho (D95). A member who is not an admin still reads
 * the lists.
 *
 * Everything server-shaped is pure and lives in ../lib/settings.ts: what a
 * drop renumbers, which rows that actually PATCHes, and the client half of
 * D-CRM-10's won=100 / lost=0 rule.
 */

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton, { type SelectOption } from "@/components/ui/SelectButton";
import Tabs, { type TabDef } from "@/components/Tabs";
import { useAction } from "@/lib/useAction";
import SaveMark from "@/components/ui/SaveMark";
import { useEffect, useId, useRef, useState } from "react";
import {
  orderLanes,
  REQUIREABLE_FIELD_LABELS,
  REQUIREABLE_FIELDS,
  stageAccent,
  stageIcon,
} from "../lib/board";
import * as api from "../lib/api";
import { TRY_AGAIN } from "../lib/api";
import { colorOptions } from "../lib/colorOptions";
import { defaultDealName, defaultFeedOption, defaultFeedWords, type PipelineKind } from "../lib/newPipeline";
import { orderedPipelines, placesOf, showPicker } from "../lib/pipelines";
import {
  hideSave,
  reasonDraftKey,
  reasonDrop,
  renameSave,
  rowMark,
  stageOrderView,
  stageSave,
  writeBusy,
  type MovedOrder,
  type WrittenReason,
} from "../lib/pipelineSaves";
import { feedSpec } from "../lib/saveUndo";
import {
  CLAMPED_PROBABILITY,
  draftOf,
  orderAfterMove,
  overlayPatch,
  planStatusEdit,
  reorder,
  STATUS_TYPE_LABELS,
  toggleRequirement,
  validateLostReasonDraft,
  validateOverlayProbability,
  validateStatusDraft,
  vocabularyShows,
  type VocabularyState,
} from "../lib/settings";
import type { SettingsSectionId } from "../lib/settingsSections";
import type { FieldDef } from "../lib/fields";
import { needOptions, orderedNeeds, type NeedOption } from "../lib/stageRules";
import { useCrmStore } from "../lib/store";
import { useFieldDefs, useStageRulesFlag } from "../lib/useCrmMode";
import ConvertMappingCard from "./ConvertMappingCard";
import FieldMapCard from "./FieldMapCard";
import MarkLine from "./MarkLine";
import NewPipelineDialog from "./NewPipelineDialog";
import FieldsCard from "./FieldsCard";
import RecordNamesCard from "./RecordNamesCard";
import { Card, NameList, PipelineSections, STATE_ROW, VocabularyNotice } from "./SettingsCards";
import StageTidyCard from "./StageTidyCard";
import SuggestionsCard from "./Suggestions";
import SyncHealthCard from "./SyncHealthCard";
import type {
  DealPipeline,
  LostReason,
  Status,
  StatusKind,
  StatusType,
} from "../lib/types";
import { productName } from "@/lib/brand";

/**
 * The draft of one row, kept in the CRM store under `key` (CRM-C1 review).
 * A section change unmounts the row, and the draft stays for its return. A
 * re-read of `served` drops it, as the local state did before.
 *
 * `refused` (CRM-U17a): the last save was refused. A refused save re-reads the
 * list, and the new rows would drop the draft. So the draft stays, and it
 * moves to the new base. The member fixes the value and saves again.
 */
function useSettingsDraft<T>(
  key: string,
  served: T,
  refused = false
): [T, (next: T) => void, () => void] {
  const stored = useCrmStore((state) => state.settingsDrafts[key]);
  const setDraft = useCrmStore((state) => state.setSettingsDraft);
  useEffect(() => {
    if (refused && stored && stored.base !== served) setDraft(key, { base: served, value: stored.value });
  }, [refused, stored, served, key, setDraft]);
  return [
    refused && stored ? (stored.value as T) : draftOf(stored, served),
    (next: T) => setDraft(key, Object.is(next, served) ? null : { base: served, value: next }),
    // A saved draft leaves the store. Kept, it would come back when another
    // admin sets the served value back to its base, and a Save would then
    // overwrite their newer value (CRM-C1 re-review).
    () => setDraft(key, null),
  ];
}

/** Up and Down for one row. They write the same order as a drag does. */
function MoveButtons({
  name,
  index,
  count,
  disabled,
  onMove,
}: {
  name: string;
  index: number;
  count: number;
  disabled: boolean;
  onMove: (to: number) => void;
}) {
  return (
    <span className="flex items-center">
      <Button
        variant="ghost"
        size="icon-xs"
        icon="ChevronUp"
        aria-label="Move up"
        title={`Move ${name} up`}
        disabled={disabled || index === 0}
        onClick={() => onMove(index - 1)}
      />
      <Button
        variant="ghost"
        size="icon-xs"
        icon="ChevronDown"
        aria-label="Move down"
        title={`Move ${name} down`}
        disabled={disabled || index === count - 1}
        onClick={() => onMove(index + 1)}
      />
    </span>
  );
}

/** Why a won or a lost stage has a fixed win chance (D-CRM-10). */
export function pinnedReason(type: StatusType): string | undefined {
  const pinned = CLAMPED_PROBABILITY[type];
  if (pinned === undefined) return undefined;
  return `A ${STATUS_TYPE_LABELS[type].toLowerCase()} stage always forecasts ${pinned}%. The type decides this.`;
}

/**
 * The colour of a Mirror row (CRM-C3, item 16): `colorOptions`, and "by type"
 * for no Metorite colour. Zoho has no stage colour, so with none the board
 * colours the lane by its type.
 */
function overlayColorOptions(stored: string | null | undefined): SelectOption[] {
  return [{ value: "", label: "by type" }, ...colorOptions(stored)];
}

export default function PipelineSettings({
  dealStatuses,
  leadStatuses,
  lostReasons,
  vocabularyState = "loaded",
  vocabularyError = null,
  onRetryVocabulary,
  saving,
  onSaveStatus,
  onRemoveStatus,
  onSaveLostReason,
  onRemoveLostReason,
  setup,
  access,
  pipelines = null,
  leadPipelines = null,
  pipelineId = null,
  showAdminCards = false,
  readOnly = false,
  studioAdmin = false,
  pipelineCreate = false,
  stageEditor,
  section,
  questions,
  rules,
  memberScope = null,
}: {
  /** The member and the organization, for the "Not now" of the setup check. */
  memberScope?: string | null;
  /**
   * The settings section on screen (CRM-C1). Only its cards draw. With no
   * value, every card draws. The page decides which sections the caller and
   * the mode can open, and these props hide the rest of the cards.
   */
  section?: SettingsSectionId;
  /** Mirror mode: Zoho owns the stages, and the gateway refuses a write. */
  readOnly?: boolean;
  /**
   * Open questions (CRM-Q32-3), Mirror mode only. The page passes it only
   * while the read of the questions says the section is on, because a 404
   * `questions_off` hides it (§18.14.5).
   */
  questions?: React.ReactNode;
  /**
   * Business rules (CRM-Q33), Mirror mode only, for each member. The page
   * passes it only while `GET /crm/rules` says the section is on.
   */
  rules?: React.ReactNode;
  /**
   * `studio_admin` of the layout (CRM-C6a). In Native mode it draws the
   * lead-conversion mapping. The page gives the same value to the sections.
   */
  studioAdmin?: boolean;
  /**
   * WS-CRM CRM-M3a: the caller is an admin, the CRM is Native, and
   * `CRM_PIPELINES_ORGS` holds the org (`pipeline_create` of `GET /crm/mode`).
   * Then the Deal stages card shows "New pipeline". The route checks again.
   */
  pipelineCreate?: boolean;
  /**
   * CRM-M3c: the stage editor of each pipeline, for a Native CRM with two or
   * more. The page passes it only on `CRM_STAGE_EDIT_ORGS` and for an admin.
   * It takes the "New pipeline" button for its header.
   */
  stageEditor?: (action: React.ReactNode) => React.ReactNode;
  /** The Setup hub (it holds the connection, CRM-X0) and the Access card of an admin, in this order. */
  setup?: React.ReactNode;
  access?: React.ReactNode;
  /** The deal pipelines (CRM-Q2). `null` while the gateway has no such route. */
  pipelines?: DealPipeline[] | null;
  /**
   * WS-CRM CRM-M4a: the lead pipelines (`GET /crm/pipelines?kind=lead`). With
   * one or more, the Native Lead statuses card lists them to read, beside the
   * default lead list.
   */
  leadPipelines?: DealPipeline[] | null;
  /** The pipeline the Deals board shows (CRM-U11). The stage list opens on it. */
  pipelineId?: string | null;
  /** The Fields and Sync health cards are for an admin. */
  showAdminCards?: boolean;
  dealStatuses: Status[];
  leadStatuses: Status[];
  lostReasons: LostReason[];
  /** The first read of the three lists above (CRM-U17a). With none, they are read. */
  vocabularyState?: VocabularyState;
  /** The reason of a failed read. */
  vocabularyError?: string | null;
  /** The Retry of a failed read. */
  onRetryVocabulary?: () => void;
  saving: boolean;
  onSaveStatus: (
    kind: StatusKind,
    statusId: string | null,
    body: Record<string, unknown>
  ) => Promise<boolean>;
  onRemoveStatus: (kind: StatusKind, statusId: string) => Promise<boolean>;
  onSaveLostReason: (
    reasonId: string | null,
    body: Record<string, unknown>
  ) => Promise<boolean>;
  onRemoveLostReason: (reasonId: string) => Promise<boolean>;
}) {
  const several = showPicker(pipelines);
  // In the store, so the dialog stays open when the page mounts its phone tree.
  const newPipelineOpen = useCrmStore((state) => state.newPipeline.open);
  const newPipelineKind: PipelineKind = useCrmStore((state) => state.newPipeline.kind) ?? "deal";
  const setNewPipeline = useCrmStore((state) => state.setNewPipeline);
  const createPipeline = useCrmStore((state) => state.createPipeline);
  // One dialog makes both kinds (CRM-M4a). A button of the other kind starts
  // a fresh draft, so a deal draft never becomes a lead pipeline.
  const openNew = (kind: PipelineKind) =>
    setNewPipeline(kind === newPipelineKind ? { open: true, kind } : { open: true, kind, draft: null });
  // CRM-M3a: "New pipeline", on the Native Deal stages card, for an admin.
  const newPipeline =
    pipelineCreate && !readOnly ? (
      <Button
        variant="secondary"
        size="sm"
        icon="Plus"
        data-guide="crm.new-pipeline"
        disabled={saving}
        onClick={() => openNew("deal")}
      >
        New pipeline
      </Button>
    ) : undefined;
  // CRM-M4a: the same, on the Native Lead statuses card. It opens the dialog
  // in lead mode.
  const newLeadPipeline = newPipeline ? (
    <Button variant="secondary" size="sm" icon="Plus" disabled={saving} onClick={() => openNew("lead")}>
      New pipeline
    </Button>
  ) : undefined;
  const leadSections = leadPipelines && leadPipelines.length > 0 ? leadPipelines : null;
  const addStage = useCrmStore((state) => state.addStageBeforeClosed);
  /** Does the section on screen hold this card? With no section, each does. */
  const show = (id: SettingsSectionId) => !section || section === id;
  // A list with no rows is loading or failed until a read says "empty"
  // (CRM-U17a). The notice stands in for the card, with its title.
  const held = (title: string, count: number, card: React.ReactNode): React.ReactNode => {
    const shows = vocabularyShows(vocabularyState, count);
    return shows === "loading" || shows === "failed" ? (
      <VocabularyNotice title={title} state={shows} error={vocabularyError} onRetry={onRetryVocabulary} />
    ) : (
      card
    );
  };
  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      {show("setup") && setup}
      {show("access") && access}
      {/* CRM-Q33: the business rules, for each member in Mirror mode. */}
      {readOnly && show("rules") && rules}
      {readOnly && showAdminCards ? (
        <>
          {show("stages") &&
            held(
              "Deal stages",
              dealStatuses.length,
              <StageList
                kind="deal"
                mode="mirror"
                statuses={dealStatuses}
                pipelines={pipelines}
                pipelineId={pipelineId}
                saving={saving}
                onSave={onSaveStatus}
              />
            )}
          {show("lead-statuses") &&
            held(
              "Lead statuses",
              leadStatuses.length,
              <StageList
                kind="lead"
                mode="mirror"
                statuses={leadStatuses}
                saving={saving}
                onSave={onSaveStatus}
              />
            )}
          {show("lost-reasons") &&
            held(
              "Lost reasons",
              lostReasons.length,
              <MirrorReasonGrid reasons={lostReasons} saving={saving} />
            )}
        </>
      ) : readOnly ? (
        <>
          {show("stages") &&
            held(
              "Deal stages",
              dealStatuses.length,
              <PipelineSections
                pipelines={pipelines}
                fallback={dealStatuses}
                note="Stages come from Zoho."
              />
            )}
          {show("lead-statuses") &&
            held(
              "Lead statuses",
              leadStatuses.length,
              <Card title="Lead statuses" note="Lead Status values come from Zoho.">
                <NameList names={leadStatuses.map((x) => x.name)} />
              </Card>
            )}
          {show("lost-reasons") &&
            held(
              "Lost reasons",
              lostReasons.length,
              <Card title="Lost reasons" note="Lost reasons come from Zoho.">
                <NameList names={lostReasons.map((x) => x.label)} />
              </Card>
            )}
        </>
      ) : (
        <>
          {showAdminCards && (show("stages") || show("lead-statuses")) && (
            // CRM tidy 3a: proposals for an admin. It writes nothing by itself.
            <StageTidyCard
              dealStatuses={dealStatuses}
              leadStatuses={leadStatuses}
              kinds={section === "stages" ? ["deal"] : section === "lead-statuses" ? ["lead"] : ["deal", "lead"]}
              scope={memberScope ?? null}
              saving={saving}
            />
          )}
          {show("stages") &&
            held(
              "Deal stages",
              dealStatuses.length,
              several && stageEditor && showAdminCards ? (
                stageEditor(newPipeline)
              ) : several ? (
                <PipelineSections
                  pipelines={pipelines}
                  fallback={dealStatuses}
                  note={SEVERAL_PIPELINES_NOTE}
                  action={newPipeline}
                />
              ) : (
                <StageList
                  kind="deal"
                  mode="native"
                  statuses={dealStatuses}
                  pipelines={pipelines}
                  saving={saving}
                  onSave={onSaveStatus}
                  onRemove={onRemoveStatus}
                  onAdd={addStage}
                  action={newPipeline}
                />
              )
            )}
          {newPipeline && (
            <NewPipelineDialog
              open={newPipelineOpen}
              kind={newPipelineKind}
              pipelines={newPipelineKind === "lead" ? leadPipelines : pipelines}
              dealPipelines={pipelines}
              saving={saving}
              onClose={() => setNewPipeline({ open: false, draft: null })}
              onCreate={async (body) => {
                const refused = await createPipeline(body);
                if (refused === null) setNewPipeline({ open: false, draft: null });
                return refused;
              }}
            />
          )}

          {show("lead-statuses") &&
            held(
              "Lead statuses",
              leadStatuses.length,
              leadSections ? (
                // CRM-M4a: with a lead pipeline, the default list counts as the
                // first one, as the default deal pipeline does. The card reads
                // only until the status editor of each pipeline.
                <PipelineSections
                  title="Lead statuses"
                  pipelines={[defaultLeadList(leadStatuses), ...leadSections]}
                  fallback={leadStatuses}
                  note={LEAD_PIPELINES_NOTE}
                  action={newLeadPipeline}
                  lineOf={(p) => feedsLine(p, pipelines)}
                  controlOf={(p) =>
                    newPipeline && pipelines && p.id !== DEFAULT_LEAD_LIST_ID ? (
                      <FeedPicker pipeline={p} dealPipelines={pipelines} saving={saving} onPick={api.setPipelineFeed} />
                    ) : null
                  }
                  emptyLine={vocabularyState === "loading" ? "Loading statuses…" : "No statuses yet."}
                />
              ) : (
                <StageList
                  kind="lead"
                  mode="native"
                  statuses={leadStatuses}
                  saving={saving}
                  onSave={onSaveStatus}
                  onRemove={onRemoveStatus}
                  onAdd={addStage}
                  action={newLeadPipeline}
                />
              )
            )}

          {show("lost-reasons") &&
            held(
              "Lost reasons",
              lostReasons.length,
              <ReasonGrid
                reasons={lostReasons}
                saving={saving}
                onSave={onSaveLostReason}
                onRemove={onRemoveLostReason}
              />
            )}
        </>
      )}
      {showAdminCards && (
        <>
          {show("fields") && <FieldsCard readOnly={readOnly} />}
          {/* CRM-Z10g: the names of the record types. Editable in Native
              mode, one line in Mirror mode. */}
          {show("fields") && <RecordNamesCard isAdmin={showAdminCards} />}
          {/* The Field map and Sync health read the mirror, so Native mode
              does not draw them. */}
          {readOnly && show("field-mapping") && <FieldMapCard />}
          {/* CRM-C6a: the lead-conversion mapping, Native mode, a studio admin. */}
          {!readOnly && studioAdmin && show("field-mapping") && <ConvertMappingCard />}
          {/* CRM-Q32-3: the open questions, Mirror mode only, before Suggestions. */}
          {readOnly && show("questions") && questions}
          {/* CRM-Q20-2: the suggestions of the mapping, Mirror mode only. */}
          {readOnly && show("suggestions") && <SuggestionsCard />}
          {readOnly && show("sync-health") && <SyncHealthCard />}
        </>
      )}
    </div>
  );
}

// ── CRM-U11 · the stage list is the board (D137, crm_platform.md §20.15) ────

/** The words of one list: the deal stages or the lead statuses. */
const LIST_WORDS: Record<
  StatusKind,
  { title: string; line: string; zoho: string; add: string; empty: Record<"mirror" | "native", string> }
> = {
  deal: {
    title: "Deal stages",
    line: "These are the columns of your Deals board, left to right. Drag a stage, or use its arrows, to move its column.",
    zoho: `Zoho owns the stage names. Your order, colours and win chances stay in ${productName()}. Nothing here changes Zoho.`,
    add: "Add stage",
    empty: {
      mirror: "No stages from Zoho yet. The next sync brings them.",
      native: "No stages yet. Add the first one.",
    },
  },
  lead: {
    title: "Lead statuses",
    line: "These are the columns of your Leads board, left to right. Drag a status, or use its arrows, to move its column.",
    zoho: `Zoho owns the status names. Your order, colours and win chances stay in ${productName()}. Nothing here changes Zoho.`,
    add: "Add status",
    empty: {
      mirror: "No statuses from Zoho yet. The next sync brings them.",
      native: "No statuses yet. Add the first one.",
    },
  },
};

/**
 * The Native Deal stages card with two or more pipelines (CRM-M3a). It reads
 * only while `CRM_STAGE_EDIT_ORGS` is off (CRM-M3c), so it says what is
 * coming. The words hold for any count of pipelines.
 */
export const SEVERAL_PIPELINES_NOTE =
  "Each pipeline lists its stages here to read. Stage editing for each pipeline comes in a " +
  "later release. Until then, the stages stay as they are.";

/**
 * The Native Lead statuses card with a lead pipeline (CRM-M4a). It reads only
 * until the status editor of each lead pipeline, a later slice.
 */
export const LEAD_PIPELINES_NOTE =
  "The default list holds each lead with no pipeline, and every lead status. Each lead " +
  "pipeline lists its statuses here to read. Status editing for each pipeline comes in a " +
  "later release. Until then, the statuses stay as they are.";

/** The id of the default lead list on the read-only card. It is no pipeline. */
export const DEFAULT_LEAD_LIST_ID = "default-lead-list";

/**
 * The default lead list as one more section: each lead status in lane order.
 * A lead with no pipeline sits on it, so it comes first.
 */
export function defaultLeadList(statuses: readonly Status[]): DealPipeline {
  return {
    id: DEFAULT_LEAD_LIST_ID,
    name: "Default list",
    is_default: false,
    position: Number.MIN_SAFE_INTEGER,
    kind: "lead",
    stages: statuses.map((s) => ({ id: s.id, name: s.name, position: s.position, type: s.type })),
  };
}

/** Where the deals of one lead pipeline go, in words. None for the default list. */
export function feedsLine(
  pipeline: DealPipeline,
  dealPipelines: readonly DealPipeline[] | null | undefined,
): string | null {
  if (pipeline.id === DEFAULT_LEAD_LIST_ID) return null;
  const fed = pipeline.feeds_pipeline_id
    ? dealPipelines?.find((p) => p.id === pipeline.feeds_pipeline_id)?.name
    : null;
  return `Feeds deals into ${fed ?? defaultFeedWords(defaultDealName(dealPipelines))}.`;
}

/**
 * CRM-M4b: what one lead pipeline feeds, for an admin of a Native CRM on the
 * flag. A pick saves at once. A refusal shows in the banner of the page, and
 * the picker keeps the stored feed.
 */
export function FeedPicker({
  pipeline,
  dealPipelines,
  saving,
  onPick,
}: {
  pipeline: DealPipeline;
  dealPipelines: readonly DealPipeline[];
  saving: boolean;
  onPick: (id: string, feeds: string | null) => unknown;
}) {
  const action = useAction();
  const known = dealPipelines.some((p) => p.id === pipeline.feeds_pipeline_id);
  const value = known ? (pipeline.feeds_pipeline_id ?? "") : "";
  return (
    <div className="px-4 pt-1.5">
      <SelectButton
        label={`${pipeline.name}: feeds deals into`}
        prefix="Feeds deals into:"
        value={value}
        options={[
          defaultFeedOption(defaultDealName(dealPipelines)),
          ...orderedPipelines(dealPipelines).map((p) => ({ value: p.id, label: p.name })),
        ]}
        defaultValue=""
        disabled={writeBusy(saving, action.phase)}
        onChange={(next) => {
          if (next === value) return;
          void action.run(
            feedSpec({
              put: onPick,
              id: pipeline.id,
              name: pipeline.name,
              before: value || null,
              after: next || null,
            }),
          );
        }}
        widthClass="w-full sm:w-96"
      />
      <SaveMark action={action} />
    </div>
  );
}

/** The two choices of "Column order" (Mirror mode). */
const ORDER_TABS: TabDef[] = [
  { id: "zoho", label: "Same as Zoho" },
  { id: "custom", label: "Custom" },
];

/** The Edit dialog of a stage that does not exist yet. */
const NEW = "new";

const NO_PLACES: ReadonlyMap<string, number> = new Map();

/** A status as a lane of `orderLanes`, the board's one order. */
const laneOf = (status: Status) => ({ status, pipeline_position: null });

/**
 * The stage list of one kind: the columns of its board, left to right.
 *
 * The list orders the stages with `orderLanes`, the function the board calls,
 * with the places of the pipeline on screen. So a move here shows the same
 * order on the board. A move saves at once, every id of the kind, through the
 * order route. The `SaveMark` under the list shows the result and offers
 * Undo. On a failure the row goes back and the mark shows the reason. One mark
 * serves the list, so it stays when a row moves.
 *
 * Mirror mode serves any count of pipelines. Native mode edits the one
 * pipeline on screen, and `PipelineSections` lists the stages of each pipeline
 * to read when there are two or more.
 */
export function StageList({
  kind,
  mode,
  statuses,
  pipelines = null,
  pipelineId = null,
  saving,
  onSave,
  onRemove,
  onAdd,
  action,
}: {
  kind: StatusKind;
  mode: "mirror" | "native";
  /** One control at the right end of the header ("New pipeline", CRM-M3a). */
  action?: React.ReactNode;
  /** Every row of the kind, hidden and gone ones included. */
  statuses: Status[];
  /** `GET /crm/pipelines`, or null with no such route. */
  pipelines?: DealPipeline[] | null;
  /** The pipeline the list opens on. Null: the default pipeline. */
  pipelineId?: string | null;
  saving: boolean;
  onSave: (
    kind: StatusKind,
    statusId: string | null,
    body: Record<string, unknown>
  ) => Promise<boolean>;
  /** Native mode: Delete in the Edit dialog. */
  onRemove?: (kind: StatusKind, statusId: string) => Promise<boolean>;
  /** Native mode: "Add stage". The id of the new stage, or null. */
  onAdd?: (kind: StatusKind, body: Record<string, unknown>) => Promise<string | null>;
}) {
  const words = LIST_WORDS[kind];
  const mirror = mode === "mirror";
  const [served, setServed] = useState<Status[]>(statuses);
  // The order that the list wrote, until the re-read brings the server's.
  const [moved, setMoved] = useState<MovedOrder>(null);
  const [dragging, setDragging] = useState<number | null>(null);
  const [picked, setPicked] = useState<string | null>(pipelineId);
  const [editing, setEditing] = useState<string | null>(null);
  // The stage whose delete the member is asked to confirm (CRM-U17a). The
  // Edit dialog closes first, so no dialog opens over another one.
  const [confirmingDelete, setConfirmingDelete] = useState<string | null>(null);
  // The delete was refused: the Edit dialog opens again, with the reason.
  const [deleteRefused, setDeleteRefused] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  // The server's answer is the truth, as in the lost reasons grid. Adjusted
  // during render, so a re-read never paints the stale order once.
  if (served !== statuses) {
    setServed(statuses);
    setMoved(null);
  }

  const several = mirror && kind === "deal" && showPicker(pipelines);
  const onScreen =
    several && pipelines
      ? (pipelines.find((p) => p.id === picked) ??
        pipelines.find((p) => p.is_default) ??
        orderedPipelines(pipelines)[0])
      : null;
  const places = kind === "deal" ? placesOf(pipelines, onScreen?.id ?? picked) : NO_PLACES;
  // Every stage that some pipeline lists. Null with no pipeline list.
  const listed =
    kind === "deal" && pipelines && pipelines.length > 0
      ? new Set(pipelines.flatMap((p) => p.stages.map((stage) => stage.id)))
      : null;
  const { fullIds, stored, saved } = stageOrderView({
    mode,
    moved,
    adminOrder: statuses.some((status) => status.admin_order),
    servedIds: orderLanes(statuses.map(laneOf), mode, places).map((l) => l.status.id),
  });
  const byId = new Map(statuses.map((status) => [status.id, status]));
  // With two pipelines the list is a part: the stages of the pipeline on
  // screen, and the stages that no pipeline lists.
  const shown = fullIds
    .map((id) => byId.get(id))
    .filter(
      (status): status is Status =>
        !!status && (!several || places.has(status.id) || !listed?.has(status.id))
    );
  const order = useAction();
  // One write at a time. The controls are off, so no click is lost unseen.
  const busy = writeBusy(saving, order.phase);

  async function saveOrder(ids: string[] | null) {
    await order.run(stageSave({ kind, mode, stored, ids, moved, setMoved }));
  }

  async function move(from: number, to: number) {
    const ids = orderAfterMove(fullIds, shown.map((status) => status.id), from, to);
    if (ids) await saveOrder(ids);
  }

  async function drop(to: number) {
    // A drop while a save runs would send a second order call (verifier F1).
    if (dragging === null || busy) return;
    const from = dragging;
    setDragging(null);
    await move(from, to);
  }

  function chooseOrder(choice: string) {
    if (busy) return;
    if (choice === "zoho") {
      // With no saved order the list is the Zoho order already.
      if (saved) setConfirmingReset(true);
      return;
    }
    // "Custom" keeps the order on screen as the saved order.
    if (!saved) void saveOrder(fullIds);
  }

  const close = () => {
    setEditing(null);
    setDeleteRefused(false);
  };
  const doomed = confirmingDelete ? (statuses.find((s) => s.id === confirmingDelete) ?? null) : null;

  return (
    <section className="rounded-xl border border-border bg-card/40" aria-label={words.title}>
      <header className="space-y-3 border-b border-border px-4 py-3">
        <div className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h2 className="text-sm font-semibold text-foreground">{words.title}</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">{words.line}</p>
          </div>
          {action && <div className="shrink-0">{action}</div>}
        </div>
        {mirror && (
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-foreground">Column order</span>
              <fieldset disabled={busy} className="min-w-0 disabled:opacity-60">
                <Tabs
                  tabs={ORDER_TABS}
                  activeTab={saved ? "custom" : "zoho"}
                  onTabChange={chooseOrder}
                  variant="segmented"
                  chrome="inline"
                />
              </fieldset>
            </div>
            <p className="text-xs text-muted-foreground">{words.zoho}</p>
          </div>
        )}
        {several && pipelines && onScreen && (
          <SelectButton
            label="Pipeline"
            prefix="Pipeline:"
            value={onScreen.id}
            options={orderedPipelines(pipelines).map((p) => ({ value: p.id, label: p.name }))}
            defaultValue={onScreen.id}
            onChange={setPicked}
            widthClass="w-64 max-w-full"
          />
        )}
      </header>
      <ul>
        {shown.map((status, index) => (
          <li
            key={status.id}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              void drop(index);
            }}
            className="border-b border-border/60 last:border-b-0"
          >
            <StageRow
              mode={mode}
              status={status}
              index={index}
              count={shown.length}
              saving={busy}
              notInPipeline={mirror && listed !== null && !places.has(status.id)}
              onMove={(to) => void move(index, to)}
              onDragStart={(e) => {
                e.dataTransfer.setData("text/plain", status.id);
                e.dataTransfer.effectAllowed = "move";
                setDragging(index);
              }}
              onDragEnd={() => setDragging(null)}
              onEdit={() => setEditing(status.id)}
            />
          </li>
        ))}
        {shown.length === 0 && (
          <li className={STATE_ROW}>{words.empty[mode]}</li>
        )}
      </ul>
      {!mirror && onAdd && (
        <div className="border-t border-border px-4 py-3">
          <Button
            variant="secondary"
            size="sm"
            icon="Plus"
            disabled={saving}
            onClick={() => setEditing(NEW)}
          >
            {words.add}
          </Button>
        </div>
      )}
      <MarkLine action={order} at="list" />
      <ConfirmDialog
        open={confirmingReset}
        title="Use the Zoho order again?"
        body="Your custom order will be lost."
        confirmLabel="Use the Zoho order"
        busy={busy}
        onCancel={() => setConfirmingReset(false)}
        onConfirm={async () => {
          setConfirmingReset(false);
          await saveOrder(null);
        }}
      />
      <ConfirmDialog
        open={doomed !== null}
        title={`Delete “${doomed?.name ?? ""}”?`}
        body={DELETE_STAGE_BODY}
        confirmLabel="Delete"
        busy={saving}
        onCancel={() => {
          // Back to the Edit dialog. Its draft is in the store.
          setEditing(confirmingDelete);
          setConfirmingDelete(null);
        }}
        onConfirm={async () => {
          const id = confirmingDelete;
          setConfirmingDelete(null);
          if (!id || !onRemove) return;
          if (await onRemove(kind, id)) {
            useCrmStore.getState().setSettingsDraft(`status:${kind}:${id}`, null);
            setDeleteRefused(false);
          } else {
            setDeleteRefused(true);
            setEditing(id);
          }
        }}
      />
      <StageEditModal
        kind={kind}
        mode={mode}
        editing={editing}
        statuses={statuses}
        saving={saving}
        refused={deleteRefused}
        onClose={close}
        onSave={async (statusId, body) => {
          const ok = await onSave(kind, statusId, body);
          if (ok) close();
          return ok;
        }}
        onAskRemove={(statusId) => {
          setEditing(null);
          setDeleteRefused(false);
          setConfirmingDelete(statusId);
        }}
        onAdd={async (body) => {
          const id = onAdd ? await onAdd(kind, body) : null;
          if (id) close();
          return id !== null;
        }}
      />
    </section>
  );
}

/** One row: one line. No input, Save, Cancel or Reset sits on a row. */
export function StageRow({
  mode,
  status,
  index,
  count,
  saving,
  notInPipeline,
  onMove,
  onDragStart,
  onDragEnd,
  onEdit,
}: {
  mode: "mirror" | "native";
  status: Status;
  index: number;
  count: number;
  saving: boolean;
  notInPipeline: boolean;
  onMove: (to: number) => void;
  onDragStart: (e: React.DragEvent<HTMLElement>) => void;
  onDragEnd: () => void;
  onEdit: () => void;
}) {
  const chance = CLAMPED_PROBABILITY[status.type] ?? status.probability ?? 0;
  return (
    <div className="flex items-center gap-2 px-4 py-2">
      <span
        draggable={!saving}
        onDragStart={onDragStart}
        onDragEnd={onDragEnd}
        className="shrink-0 cursor-grab text-muted-foreground hover:text-foreground"
        title="Drag to move this column"
      >
        <Icon name="GripVertical" className="w-4 h-4" />
      </span>
      <MoveButtons name={status.name} index={index} count={count} disabled={saving} onMove={onMove} />
      <span
        aria-hidden="true"
        className={`h-2 w-2 shrink-0 rounded-full ${stageAccent(status, mode).dot}`}
      />
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">
        <span className="min-w-0 max-w-full truncate text-sm text-foreground">{status.name}</span>
        <StageTags status={status} notInPipeline={notInPipeline} />
      </div>
      <span className="shrink-0 text-xs tabular-nums text-muted-foreground" title="Win chance">
        {chance}%
      </span>
      <Button size="sm" variant="ghost" aria-label={`Edit ${status.name}`} onClick={onEdit}>
        Edit
      </Button>
    </div>
  );
}

/** The tags of a row, only where one applies. */
function StageTags({ status, notInPipeline }: { status: Status; notInPipeline: boolean }) {
  const icon = stageIcon(status.type) ?? undefined;
  return (
    <>
      {status.type === "won" && <Badge icon={icon}>Won</Badge>}
      {status.type === "lost" && <Badge icon={icon}>Lost</Badge>}
      {status.type === "on_hold" && <Badge icon={icon}>On hold</Badge>}
      {status.hidden && (
        <Badge icon="EyeOff" title="The board shows this column only while it holds records.">
          Hidden
        </Badge>
      )}
      {notInPipeline && (
        <Badge title="The Zoho pipeline does not list this stage.">Not in the Zoho pipeline</Badge>
      )}
      {status.source_gone_at && (
        <Badge tone="warning" title="The Zoho picklist no longer lists this value. Its records keep it.">
          Removed in Zoho
        </Badge>
      )}
    </>
  );
}

/** The Edit dialog of a stage, and the empty one of "Add stage". */
function StageEditModal({
  kind,
  mode,
  editing,
  statuses,
  saving,
  refused,
  onClose,
  onSave,
  onAskRemove,
  onAdd,
}: {
  kind: StatusKind;
  mode: "mirror" | "native";
  /** The id of the stage, `NEW`, or null when closed. */
  editing: string | null;
  statuses: Status[];
  saving: boolean;
  /** A delete was refused, and the dialog opens on its reason. */
  refused: boolean;
  onClose: () => void;
  onSave: (statusId: string, body: Record<string, unknown>) => Promise<boolean>;
  /** Delete: the list closes this dialog and asks to confirm. */
  onAskRemove: (statusId: string) => void;
  onAdd: (body: Record<string, unknown>) => Promise<boolean>;
}) {
  const status = editing && editing !== NEW ? (statuses.find((s) => s.id === editing) ?? null) : null;
  const adding = editing === NEW && mode === "native";
  const open = adding || status !== null;
  // CRX 9d (task 6150): the Needs picker, on `CRM_STAGE_RULES_ORGS`. The fields
  // that the company made are read only while the dialog is open.
  const rulesOn = useStageRulesFlag(mode === "native");
  const { defs, loading, refresh, refreshing } = useFieldDefs(
    rulesOn && open ? (kind === "deal" ? "deals" : "leads") : null,
  );
  return (
    <Modal
      open={open}
      // While a write runs, Escape and the scrim do not close the dialog, so
      // its refusal keeps a place to show.
      onClose={saving ? () => undefined : onClose}
      title={adding ? LIST_WORDS[kind].add : status?.name}
      size="md"
      className="max-h-[85vh]"
    >
      {status && mode === "mirror" ? (
        <MirrorStageForm
          key={status.id}
          kind={kind}
          status={status}
          saving={saving}
          onSave={(body) => onSave(status.id, body)}
          onCancel={onClose}
        />
      ) : open ? (
        <NativeStageForm
          key={status?.id ?? NEW}
          kind={kind}
          status={status}
          saving={saving}
          refused={refused}
          rules={rulesOn ? { defs, loading, retry: refresh, retrying: refreshing } : undefined}
          onSave={(body) => (status ? onSave(status.id, body) : Promise.resolve(false))}
          onAdd={onAdd}
          onRemove={() => status && onAskRemove(status.id)}
          onCancel={onClose}
        />
      ) : null}
    </Modal>
  );
}

/** What the delete confirm of a stage says. The store's refusal names the records that hold it. */
export const DELETE_STAGE_BODY =
  "The stage leaves the settings and the board. You cannot delete it while a record is still in it.";

/** One field of the Edit dialog: a label, the control, and a help line. */
export function Field({
  label,
  htmlFor,
  help,
  children,
}: {
  label: string;
  htmlFor?: string;
  help?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={htmlFor} className="block text-xs font-medium text-foreground">
        {label}
      </label>
      {children}
      {help && <p className="text-xs text-muted-foreground">{help}</p>}
    </div>
  );
}

/** "Hide on the board" (CRM-C3). Checked means hidden. */
function ShowOnBoardField({
  kind,
  hidden,
  onChange,
}: {
  kind: StatusKind;
  hidden: boolean;
  onChange: (hidden: boolean) => void;
}) {
  return (
    <div className="space-y-1">
      <label className="flex items-center gap-2 text-xs text-foreground">
        <Checkbox size="sm" checked={hidden} onChange={(e) => onChange(e.target.checked)} />
        Hide on the board
      </label>
      <p className="pl-5 text-xs text-muted-foreground">
        {kind === "deal"
          ? "A hidden stage still shows while it holds a deal."
          : "A hidden status still shows while it holds a lead."}
      </p>
    </div>
  );
}

/** "Warn when a deal stays more than N days" (WS-26h). Empty: never warn. */
export function DwellField({
  id,
  days,
  onChange,
}: {
  id: string;
  days: number | null | undefined;
  onChange: (days: number | null) => void;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="flex flex-wrap items-center gap-2 text-xs text-foreground">
        Warn when a deal stays more than
        <Input
          id={id}
          inputSize="sm"
          type="number"
          min={1}
          max={32767}
          value={days ?? ""}
          // An emptied box is "never", which is null. The gateway refuses 0.
          onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
          className="w-20"
        />
        days
      </label>
      <p className="text-xs text-muted-foreground">Leave it empty to never warn.</p>
    </div>
  );
}

/** "Fields a deal needs to enter this stage" (WS-26h). The move gate reads them. */
function RequiredFieldsField({
  value,
  onChange,
}: {
  value: string[];
  onChange: (fields: string[]) => void;
}) {
  return (
    <fieldset className="space-y-1">
      <legend className="text-xs font-medium text-foreground">
        Fields a deal needs to enter this stage
      </legend>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {REQUIREABLE_FIELDS.map((field) => {
          const on = value.includes(field);
          return (
            <label key={field} className="flex items-center gap-1.5 text-xs text-foreground">
              <Checkbox
                size="sm"
                checked={on}
                // Rebuilt from the allowlist, so the stored order is always
                // the allowlist's, whatever the order of the clicks. A held
                // name that no box shows stays (CRX 9d, `toggleRequirement`).
                onChange={() => onChange(toggleRequirement(value, field))}
              />
              {REQUIREABLE_FIELD_LABELS[field]}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

/**
 * "Needs" (CRX 9d, task 6150): the fields a record must carry to enter this
 * stage, on `CRM_STAGE_RULES_ORGS`. The fixed fields of the kind come first,
 * then the fields that the company made. A field that the stage holds and that
 * is retired shows last, ticked, so an admin can clear it. The stored order is
 * the order of the list, whatever the order of the clicks.
 */
export function NeedsField({
  kind,
  options,
  value,
  onChange,
  fields = "ready",
  onRetry,
  retrying = false,
}: {
  kind: StatusKind;
  options: NeedOption[];
  value: string[];
  onChange: (fields: string[]) => void;
  /**
   * The read of the fields that the company made. Until it answers, the
   * picker offers the fixed fields only, calls no field "retired", and keeps
   * each stored rule as it is (`orderedNeeds`).
   */
  fields?: "ready" | "loading" | "failed";
  onRetry?: () => void;
  /** The read runs again after "Try again". The button waits, and says so. */
  retrying?: boolean;
}) {
  const fixed = options.filter((option) => !option.own && !option.gone);
  const own = options.filter((option) => option.own || option.gone);
  const box = (option: NeedOption) => {
    const on = value.includes(option.key);
    return (
      <label key={option.key} className="flex items-center gap-1.5 text-xs text-foreground">
        <Checkbox
          size="sm"
          checked={on}
          onChange={() =>
            onChange(orderedNeeds(options, on ? value.filter((k) => k !== option.key) : [...value, option.key]))
          }
        />
        {option.label}
        {option.gone && <span className="text-muted-foreground">(retired)</span>}
      </label>
    );
  };
  return (
    <fieldset className="space-y-2">
      <legend className="text-xs font-medium text-foreground">Needs</legend>
      <p className="text-xs text-muted-foreground">
        {kind === "deal"
          ? "A deal must have these before it can enter this stage."
          : "A lead must have these before it can enter this status."}
      </p>
      <div className="flex flex-wrap gap-x-4 gap-y-1">{fixed.map(box)}</div>
      {fields === "loading" && (
        <p role="status" className="text-xs text-muted-foreground">
          Loading the fields your company added…
        </p>
      )}
      {fields === "failed" && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-destructive">
          The fields your company added did not load. Each rule on them stays as it is.
          {onRetry && (
            <Button type="button" size="sm" variant="secondary" loading={retrying} onClick={onRetry}>
              {retrying ? "Loading…" : "Try again"}
            </Button>
          )}
        </div>
      )}
      {fields === "ready" && own.length > 0 && (
        <div className="space-y-1">
          <p className="text-xs text-muted-foreground">Fields your company added</p>
          <div className="flex flex-wrap gap-x-4 gap-y-1">{own.map(box)}</div>
        </div>
      )}
    </fieldset>
  );
}

/** The error of the dialog: the client rule, or the refusal of the server. */
export function FormError({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <p role="alert" className="px-4 pb-2 text-xs text-destructive">
      {text}
    </p>
  );
}

/** One line of help for each stage type (CRM-U11 item 6). */
export const TYPE_HELP: Record<StatusKind, Record<StatusType, string>> = {
  deal: {
    open: "Work in progress. Its deals count in the forecast.",
    ongoing: "Work in progress, as Open.",
    on_hold: "Paused. Its deals stay out of the forecast.",
    won: "A deal here is won. It always forecasts 100%.",
    lost: "A deal here is lost. A move here asks for a lost reason.",
  },
  lead: {
    open: "A lead that is still in work.",
    ongoing: "A lead that is still in work, as Open.",
    on_hold: "A lead that waits.",
    won: "The funnel ends here, with a win.",
    lost: "The funnel ends here, with a loss.",
  },
};

/**
 * The type choices: Open, On hold, Won and Lost. "In progress" shows only for
 * a stage that has it already, so an old stage keeps its type.
 */
export function typeOptions(kind: StatusKind, current: StatusType): SelectOption[] {
  const types: StatusType[] = ["open", "on_hold", "won", "lost"];
  if (current === "ongoing") types.splice(1, 0, "ongoing");
  return types.map((type) => ({
    value: type,
    label: STATUS_TYPE_LABELS[type],
    description: TYPE_HELP[kind][type],
  }));
}

/** The empty draft of "Add stage". One object, so the draft store can see it. */
const NEW_STAGE: Status = {
  id: "",
  name: "",
  color: "gray",
  position: 0,
  type: "open",
  is_default: false,
  probability: 0,
  required_fields: [],
  max_dwell_days: null,
  hidden: false,
};

/**
 * The create body of "Add stage": the name, the type, and what was set. With
 * `rules` (CRX 9d), a lead status sends its needs too.
 */
function newStageBody(kind: StatusKind, draft: Status, rules = false): Record<string, unknown> {
  const body: Record<string, unknown> = {
    name: draft.name.trim(),
    type: draft.type,
    probability: CLAMPED_PROBABILITY[draft.type] ?? draft.probability ?? 0,
  };
  if (draft.color && draft.color !== "gray") body.color = draft.color;
  if (draft.hidden) body.hidden = true;
  if (draft.is_default) body.is_default = true;
  if (kind === "deal") {
    if ((draft.required_fields ?? []).length > 0) body.required_fields = draft.required_fields;
    if (draft.max_dwell_days != null) body.max_dwell_days = draft.max_dwell_days;
  } else if (rules && (draft.required_fields ?? []).length > 0) {
    body.required_fields = draft.required_fields;
  }
  return body;
}

/**
 * The Edit dialog of a Native stage, and of "Add stage". The admin owns every
 * field: the name, the type, the colour, the win chance, show, the default,
 * and for a deal stage the warning and the required fields.
 */
export function NativeStageForm({
  kind,
  status,
  saving,
  refused = false,
  onSave,
  onAdd,
  onRemove,
  onCancel,
  rules,
}: {
  kind: StatusKind;
  /** Null for "Add stage". */
  status: Status | null;
  saving: boolean;
  /** The dialog opens on a refusal (a refused delete). */
  refused?: boolean;
  /**
   * CRX 9d: on `CRM_STAGE_RULES_ORGS`, the Needs picker replaces the box list of
   * the deal fields, for a deal stage and a lead status. `defs` are the fields
   * that the company made, or null while they load. Absent: the form of before.
   */
  rules?: { defs: FieldDef[] | null; loading?: boolean; retry?: () => void; retrying?: boolean };
  onSave: (body: Record<string, unknown>) => Promise<boolean>;
  onAdd: (body: Record<string, unknown>) => Promise<boolean>;
  /** Delete. The list confirms it, outside this dialog (CRM-U17a). */
  onRemove: () => void;
  onCancel: () => void;
}) {
  // In the store, as each settings draft is (CRM-C1), so a closed dialog
  // keeps an edit for its return. A re-read of the stage drops it.
  const [failed, setFailed] = useState(refused);
  const [draft, setDraft, clearDraft] = useSettingsDraft(`status:${kind}:${status?.id ?? NEW}`, status ?? NEW_STAGE, failed);
  const [invalid, setInvalid] = useState<string | null>(null);
  const storeError = useCrmStore((state) => state.error);
  const id = useId();
  const pinned = CLAMPED_PROBABILITY[draft.type];
  // CRX 9d: what the Needs picker offers, with each name the stage holds now.
  const options = rules ? needOptions(kind, rules.defs, status?.required_fields ?? []) : null;
  // The read of the company fields: answered, in flight, or failed (null after the read).
  const fieldsState: "ready" | "loading" | "failed" | null = !rules
    ? null
    : rules.defs !== null
      ? "ready"
      : rules.loading
        ? "loading"
        : "failed";

  async function save() {
    const needs = options ? options.map((option) => option.key) : undefined;
    setFailed(false);
    if (!status) {
      const message = validateStatusDraft(
        {
          name: draft.name,
          type: draft.type,
          probability: pinned ?? draft.probability,
          color: draft.color,
          required_fields: draft.required_fields,
          max_dwell_days: draft.max_dwell_days,
        },
        kind,
        needs
      );
      setInvalid(message);
      if (message) return;
      if (await onAdd(newStageBody(kind, draft, Boolean(options)))) clearDraft();
      else setFailed(true);
      return;
    }
    // CRX 9d: each rule that the stage holds passes, so a rename keeps them all.
    const plan = planStatusEdit(kind, status, draft, needs);
    setInvalid("invalid" in plan ? plan.invalid : null);
    if ("invalid" in plan) return;
    const { patch } = plan;
    if (Object.keys(patch).length === 0) {
      onCancel();
      return;
    }
    if (await onSave(patch)) clearDraft();
    else setFailed(true);
  }

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
        <Field label="Name" htmlFor={`${id}-name`}>
          <Input
            id={`${id}-name`}
            inputSize="sm"
            autoFocus={!status}
            value={draft.name}
            onChange={(e) => setDraft({ ...draft, name: e.target.value })}
          />
        </Field>
        <Field label="Type" htmlFor={`${id}-type`} help={TYPE_HELP[kind][draft.type]}>
          <SelectButton
            id={`${id}-type`}
            label="Type"
            value={draft.type}
            options={typeOptions(kind, status?.type ?? draft.type)}
            defaultValue={draft.type}
            onChange={(type) => {
              // A won or lost type fixes the win chance, so the draft follows
              // it and the server never sees a contradiction.
              const fixed = CLAMPED_PROBABILITY[type as StatusType];
              setDraft({
                ...draft,
                type: type as StatusType,
                ...(fixed !== undefined ? { probability: fixed } : {}),
              });
            }}
            widthClass="w-full sm:w-56"
          />
        </Field>
        <Field label="Colour" htmlFor={`${id}-colour`}>
          <SelectButton
            id={`${id}-colour`}
            label="Colour"
            value={draft.color || "gray"}
            options={colorOptions(draft.color)}
            defaultValue={draft.color || "gray"}
            onChange={(color) => setDraft({ ...draft, color })}
            widthClass="w-full sm:w-56"
          />
        </Field>
        <Field label="Win chance" htmlFor={`${id}-chance`} help={pinnedReason(draft.type)}>
          <span className="flex items-center gap-1 text-xs text-muted-foreground">
            <Input
              id={`${id}-chance`}
              inputSize="sm"
              type="number"
              min={0}
              max={100}
              value={pinned ?? draft.probability ?? 0}
              disabled={pinned !== undefined}
              onChange={(e) => setDraft({ ...draft, probability: Number(e.target.value) })}
              className="w-20"
            />
            %
          </span>
        </Field>
        <ShowOnBoardField
          kind={kind}
          hidden={Boolean(draft.hidden)}
          onChange={(hidden) => setDraft({ ...draft, hidden })}
        />
        <label className="flex items-center gap-2 text-xs text-foreground">
          <Checkbox
            size="sm"
            checked={draft.is_default}
            onChange={(e) => setDraft({ ...draft, is_default: e.target.checked })}
          />
          {kind === "deal" ? "New deals start in this stage" : "New leads start in this status"}
        </label>
        {kind === "deal" && (
          <>
            <DwellField
              id={`${id}-dwell`}
              days={draft.max_dwell_days}
              onChange={(days) => setDraft({ ...draft, max_dwell_days: days })}
            />
            {!options && (
              <RequiredFieldsField
                value={draft.required_fields ?? []}
                onChange={(fields) => setDraft({ ...draft, required_fields: fields })}
              />
            )}
          </>
        )}
        {options && (
          <NeedsField
            kind={kind}
            options={options}
            value={draft.required_fields ?? []}
            onChange={(fields) => setDraft({ ...draft, required_fields: fields })}
            fields={fieldsState ?? "ready"}
            onRetry={rules?.retry}
            retrying={rules?.retrying ?? false}
          />
        )}
      </div>
      <FormError text={invalid ?? (failed ? (storeError ?? TRY_AGAIN) : null)} />
      <div className="flex flex-wrap items-center gap-2 border-t border-border px-4 py-3">
        {status && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            icon="Trash2"
            disabled={saving}
            onClick={onRemove}
          >
            {kind === "deal" ? "Delete stage" : "Delete status"}
          </Button>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={saving}
            onClick={() => {
              clearDraft();
              onCancel();
            }}
          >
            Cancel
          </Button>
          <Button type="submit" size="sm" loading={saving}>
            {status ? "Save" : LIST_WORDS[kind].add}
          </Button>
        </div>
      </div>
    </form>
  );
}

/**
 * The Edit dialog of a Mirror stage (CRM-C3 overlay). Zoho owns the name and
 * the type. The admin sets the Metorite colour, win chance, show, and for a
 * deal stage the warning. Nothing here writes Zoho (D95).
 */
export function MirrorStageForm({
  kind,
  status,
  saving,
  onSave,
  onCancel,
}: {
  kind: StatusKind;
  status: Status;
  saving: boolean;
  onSave: (body: Record<string, unknown>) => Promise<boolean>;
  onCancel: () => void;
}) {
  // In the store, as each settings draft is (CRM-C1).
  const [failed, setFailed] = useState(false);
  const [draft, setDraft, clearDraft] = useSettingsDraft(`overlay:${kind}:${status.id}`, status, failed);
  const [invalid, setInvalid] = useState<string | null>(null);
  const storeError = useCrmStore((state) => state.error);
  const id = useId();
  const pinned = CLAMPED_PROBABILITY[status.type];
  const zoho = status.source_probability ?? 0;

  async function save() {
    const message = validateOverlayProbability(draft.ui_probability);
    setInvalid(message);
    setFailed(false);
    if (message) return;
    const patch = overlayPatch(
      kind,
      status as unknown as Record<string, unknown>,
      draft as unknown as Record<string, unknown>
    );
    if (Object.keys(patch).length === 0) {
      onCancel();
      return;
    }
    if (await onSave(patch)) clearDraft();
    else setFailed(true);
  }

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
        <Field
          label="Colour"
          htmlFor={`${id}-colour`}
          help="Zoho has no stage colour. With none, the type picks it."
        >
          <SelectButton
            id={`${id}-colour`}
            label="Colour"
            value={draft.ui_color ?? ""}
            options={overlayColorOptions(draft.ui_color)}
            defaultValue={draft.ui_color ?? ""}
            onChange={(color) => setDraft({ ...draft, ui_color: color || null })}
            widthClass="w-full sm:w-56"
          />
        </Field>
        <Field label="Win chance" htmlFor={`${id}-chance`} help={pinnedReason(status.type)}>
          <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span className="flex items-center gap-1">
              <Input
                id={`${id}-chance`}
                inputSize="sm"
                type="number"
                min={0}
                max={100}
                value={pinned ?? draft.ui_probability ?? ""}
                // Empty: the Zoho value applies, and the placeholder shows it.
                placeholder={String(zoho)}
                disabled={pinned !== undefined}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    ui_probability: e.target.value === "" ? null : Number(e.target.value),
                  })
                }
                className="w-20"
              />
              %
            </span>
            {pinned === undefined && (
              <>
                <span>Zoho: {zoho}%</span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={draft.ui_probability == null}
                  onClick={() => setDraft({ ...draft, ui_probability: null })}
                >
                  Use Zoho&apos;s value
                </Button>
              </>
            )}
          </span>
        </Field>
        <ShowOnBoardField
          kind={kind}
          hidden={Boolean(draft.hidden)}
          onChange={(hidden) => setDraft({ ...draft, hidden })}
        />
        {kind === "deal" && (
          <DwellField
            id={`${id}-dwell`}
            days={draft.max_dwell_days}
            onChange={(days) => setDraft({ ...draft, max_dwell_days: days })}
          />
        )}
      </div>
      <FormError text={invalid ?? (failed ? (storeError ?? TRY_AGAIN) : null)} />
      <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-3">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={saving}
          onClick={() => {
            clearDraft();
            onCancel();
          }}
        >
          Cancel
        </Button>
        <Button type="submit" size="sm" loading={saving}>
          Save
        </Button>
      </div>
    </form>
  );
}

/** The "hidden" box of a row (CRM-C3). No picker offers a hidden row. */
function HideBox({
  checked,
  disabled = false,
  onChange,
}: {
  checked: boolean;
  disabled?: boolean;
  onChange: (hidden: boolean) => void;
}) {
  return (
    <label
      className="flex items-center gap-1 text-xs text-muted-foreground"
      title="No picker offers a hidden row. A board shows its lane only when the lane holds records."
    >
      <Checkbox
        size="sm"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      Hidden
    </label>
  );
}

/** The lost reasons of a Mirror org: the labels come from Zoho, and hide stays here. */
export function MirrorReasonGrid({
  reasons,
  saving,
}: {
  reasons: LostReason[];
  saving: boolean;
}) {
  return (
    <Card
      title="Lost reasons"
      note="The reasons come from Zoho. A hidden reason stays on its deals, and no picker offers it."
    >
      {reasons.length === 0 ? (
        <p className={STATE_ROW}>None yet.</p>
      ) : (
        <ul>
          {[...reasons]
            .sort((a, b) => a.position - b.position)
            .map((reason) => (
              <MirrorReasonRow key={reason.id} reason={reason} saving={saving} />
            ))}
        </ul>
      )}
    </Card>
  );
}

/**
 * One lost reason row: what it wrote over the served row, and its one mark. A
 * re-read brings a new row and ends the override.
 */
function useReasonSave(reason: LostReason, saving: boolean) {
  const action = useAction();
  const [served, setServed] = useState(reason);
  const [written, setWritten] = useState<WrittenReason>({});
  if (served !== reason) {
    setServed(reason);
    setWritten({});
  }
  const current: LostReason = { ...reason, ...written };
  return {
    action,
    current,
    written,
    setWritten,
    busy: writeBusy(saving, action.phase),
    checked: Boolean(current.hidden),
    hide: (hidden: boolean) => void action.run(hideSave({ current, hidden, written, setWritten })),
  };
}

function MirrorReasonRow({ reason, saving }: { reason: LostReason; saving: boolean }) {
  const { action, busy, checked, hide } = useReasonSave(reason, saving);
  return (
    <li className="border-b border-border/60 last:border-b-0">
      <div className="flex items-center gap-2 px-4 py-2">
        <span className="min-w-32 flex-1 truncate text-sm text-foreground">{reason.label}</span>
        <HideBox checked={checked} disabled={busy} onChange={hide} />
      </div>
      <MarkLine action={action} at="row" />
    </li>
  );
}

// ── f2 · lost reasons ───────────────────────────────────────────────────────

function ReasonGrid({
  reasons,
  saving,
  onSave,
  onRemove,
}: {
  reasons: LostReason[];
  saving: boolean;
  onSave: (
    reasonId: string | null,
    body: Record<string, unknown>
  ) => Promise<boolean>;
  onRemove: (reasonId: string) => Promise<boolean>;
}) {
  // The order after a drag, until the re-read brings the server's.
  const [moved, setMoved] = useState<LostReason[] | null>(null);
  const rows = moved ?? reasons;
  const order = useAction();
  const busy = writeBusy(saving, order.phase);
  const [served, setServed] = useState<LostReason[]>(reasons);
  const [dragging, setDragging] = useState<number | null>(null);
  const [newLabel, setNewLabel] = useSettingsDraft("new-reason", "");
  const [error, setError] = useState<string | null>(null);
  if (served !== reasons) {
    setServed(reasons);
    setMoved(null);
  }

  async function drop(to: number) {
    const spec = reasonDrop({ rows, moved, from: dragging, to, busy, setMoved });
    setDragging(null);
    if (spec) await order.run(spec);
  }

  async function add() {
    const invalid = validateLostReasonDraft(newLabel);
    setError(invalid);
    if (invalid) return;
    if (await onSave(null, { label: newLabel.trim() })) setNewLabel("");
  }

  return (
    <section className="rounded-xl border border-border bg-card/40">
      <header className="border-b border-border px-4 py-3">
        <h2 className="text-sm font-semibold text-foreground">Lost reasons</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          A member must pick one of these when a deal is lost.
        </p>
      </header>

      <div className="flex items-center gap-2 border-b border-border px-4 py-2">
        <Input
          inputSize="sm"
          value={newLabel}
          placeholder="Add a reason — e.g. Price"
          onChange={(e) => setNewLabel(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void add();
          }}
        />
        <Button size="sm" loading={saving} onClick={() => void add()}>
          Add
        </Button>
      </div>
      {error && (
        <p className="border-b border-border px-4 py-2 text-xs text-destructive">
          {error}
        </p>
      )}

      <ul>
        {rows.map((reason, index) => (
          <li
            key={reason.id}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              void drop(index);
            }}
            className="border-b border-border/60 last:border-b-0"
          >
            <ReasonRow
              reason={reason}
              saving={busy}
              onDragStart={(e) => {
                e.dataTransfer.setData("text/plain", reason.id);
                e.dataTransfer.effectAllowed = "move";
                setDragging(index);
              }}
              onDragEnd={() => setDragging(null)}
              onRemove={() => onRemove(reason.id)}
            />
          </li>
        ))}
        {rows.length === 0 && (
          <li className={STATE_ROW}>
            No lost reasons yet. Deals cannot be marked lost until there is at least one.
          </li>
        )}
      </ul>
      <MarkLine action={order} at="list" />
    </section>
  );
}

function ReasonRow({
  reason,
  saving,
  onDragStart,
  onDragEnd,
  onRemove,
}: {
  reason: LostReason;
  saving: boolean;
  onDragStart: (e: React.DragEvent<HTMLElement>) => void;
  onDragEnd: () => void;
  onRemove: () => Promise<boolean>;
}) {
  // In the store, as in `StatusRow`, so a section change keeps it (CRM-C1).
  const [refused, setRefused] = useState(false);
  // One mark for the row: the rename and the Hidden box.
  const { action, current, written, setWritten, busy, checked, hide } = useReasonSave(reason, saving);
  const [label, setLabel] = useSettingsDraft(reasonDraftKey(reason.id), current.label, refused);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  // Which act the mark shows.
  const [renamed, setRenamed] = useState(false);

  async function save() {
    const message = validateLostReasonDraft(label);
    setInvalid(message);
    setRefused(false);
    if (message || busy) return;
    setRenamed(true);
    const result = await action.run(renameSave({ current, next: label.trim(), written, setWritten }));
    // The typed text stays, also when the re-read brings another name.
    if (result.status === "failed") setRefused(true);
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-2 px-4 py-2">
        <span
          draggable={!saving}
          onDragStart={onDragStart}
          onDragEnd={onDragEnd}
          className="cursor-grab text-muted-foreground hover:text-foreground"
          title="Drag to reorder"
        >
          <Icon name="GripVertical" className="w-4 h-4" />
        </span>
        <Input
          inputSize="sm"
          value={label}
          readOnly={busy}
          aria-label={`Name of ${current.label}`}
          onChange={(e) => setLabel(e.target.value)}
          className="min-w-32 flex-1"
        />
        <Button
          size="icon-sm"
          variant="ghost"
          icon="Check"
          aria-label="Save"
          disabled={label === current.label || busy}
          onClick={() => void save()}
        />
        <HideBox
          checked={checked}
          disabled={busy}
          onChange={(hidden) => {
            setRenamed(false);
            hide(hidden);
          }}
        />
        <Button
          size="icon-sm"
          variant="ghost"
          icon="Trash2"
          aria-label="Delete"
          disabled={busy}
          onClick={() => setConfirming(true)}
        />
        {invalid && (
          <p role="alert" className="w-full text-xs text-destructive">
            {invalid}
          </p>
        )}
        <DeleteReasonDialog
          open={confirming}
          reason={reason}
          saving={saving}
          onCancel={() => setConfirming(false)}
          onConfirm={async () => {
            setConfirming(false);
            await onRemove();
          }}
        />
      </div>
      <MarkLine action={rowMark(action, renamed, () => void save())} at="row" />
    </>
  );
}

/**
 * The one destructive control on this screen, and it does not look like one.
 *
 * `crm_deals.lost_reason_id` is `ON DELETE SET NULL`, so deleting a reason does
 * not fail and does not warn — it silently blanks the attribution on every deal
 * that cited it, and that attribution is exactly what WS-26g's lost-reason
 * breakdown reads. The row keeps its `lost_note`, so the loss is partial and
 * therefore invisible: nothing on screen changes, and the report is simply
 * thinner next quarter.
 *
 * So the dialog names the consequence rather than asking "are you sure". It
 * does NOT claim a count — the endpoint does not return one, and inventing
 * "this will affect N deals" would be worse than saying nothing. Counting
 * before deleting is the better answer and is deferred, recorded in the ticket.
 */
function DeleteReasonDialog({
  open,
  reason,
  saving,
  onCancel,
  onConfirm,
}: {
  open: boolean;
  reason: LostReason;
  saving: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  // On `ConfirmDialog` (CRM-U2): the one "are you sure?" dialog, on the
  // alert layer, with focus on the delete button so Enter confirms and
  // Escape cancels.
  return (
    <ConfirmDialog
      open={open}
      title={`Delete “${reason.label}”?`}
      body={
        "Every deal closed for this reason keeps its note but loses the reason itself. " +
        "The lost-reason breakdown in the reports will no longer count them."
      }
      note={
        "Nothing on the board changes, so this is not something you will notice later. " +
        "Renaming the reason keeps the attribution. Deleting it does not."
      }
      confirmLabel="Delete anyway"
      busy={saving}
      onCancel={onCancel}
      onConfirm={onConfirm}
    />
  );
}
