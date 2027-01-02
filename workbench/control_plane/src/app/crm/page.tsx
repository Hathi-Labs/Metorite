"use client";

/**
 * /crm — the native CRM (spec: project-docs/specs/crm_app.md §5).
 *
 * Views over one dataset: Deals (the landing view, as a board or a list), Leads
 * (a list or a board of Lead Status columns), and a list for Contacts and
 * Companies on the shared list contract. CRM-Q3 removed the "Pipeline" row: the
 * board is a layout of Deals, and a picker chooses the pipeline when the org
 * has two or more. `?tab=pipeline` and `?tab=board` still open Deals as a board. Since WS-53 CRM-U1 the app opens
 * with `AppTopBar`, and a rail of `RailRow`s (`components/CrmRail.tsx`)
 * replaced the tab strip. The rail writes the same `?tab=` the tabs did, so
 * every old link still opens its view. The record sheet opens OVER
 * whichever list is showing, driven by `?deal=`/`?lead=`/`?contact=`/
 * `?organization=` — v1 has no saved-views table, so view state lives in the
 * URL and canned views are code.
 *
 * ⚠️ Everything server-shaped lives elsewhere on purpose: the request
 * contract in lib/filters.ts, the board geometry in lib/board.ts, the URL
 * grammar in lib/urlState.ts, the conversion rules in lib/convert.ts — each
 * pure and unit-tested. This file is composition and effects.
 */

import Icon from "@/components/Icon";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AppTopBar, railLabel } from "@/components/AppTopBar";
import { useMobileDrawer } from "@/components/AppShell";
import { AppHomeCanvas, HOME_NAV_LABEL, dashboardName, useAppHome } from "@/components/appHome/appHomeView";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { CARD_PAGE_ATTR } from "@/components/CardPanel";
import SidePanelMotion from "@/components/ui/SidePanelMotion";
import { useViewMode } from "@/components/ViewModeProvider";
import { useAccess } from "@/components/AccessProvider";
import { DESIGN_REFRESH } from "@/lib/designRefresh";
import { ShellJob } from "@/lib/shell/doJob";
import { focusPageFilter } from "@/lib/shell/pageFilter";
import { NEW_DEAL_MIRROR, NEW_LEAD_MIRROR, refusalOf } from "./lib/access";
import { useUndoScope } from "@/components/UndoProvider";
import { claimCrmScope, crmUndoScope, leaveCrm, undoFailureWords } from "./lib/undoScope";
import { CrmModeContext } from "./lib/modeContext";
import FormsSection from "./components/forms/FormsSection";
import { showFormsRow, useFormsGate } from "./lib/forms/formsFlag";
import { formsDirty, setFormsDirty } from "./lib/forms/leaveGuard";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import {
  CRM_JOB_IDS,
  afterDialogsClose,
  findRecordPlan,
  focusAskFor,
  logCallPlan,
  type FocusAsk,
  type JobPlan,
} from "./lib/shellJobs";
import { hasCapability } from "@/lib/access";
import { railClass, useRailFold } from "@/lib/railFold";
import { AccessSection } from "./components/AccessPanel";
import SetupHubSection from "./components/SetupHub";
import { SetupStartPanel } from "./components/SetupStart";
import CrmBoundary from "./components/CrmBoundary";
import CrmHome from "./components/CrmHome";
import ConvertModal from "./components/ConvertModal";
import CrmRail, { type RailSettings } from "./components/CrmRail";
import CrmViewBar from "./components/CrmViewBar";
import FilterBar from "./components/FilterBar";
import FirstOpen from "./components/FirstOpen";
import { ImportProgress, MirrorNote, SetupLink, StalledBanner } from "./components/MirrorBanner";
import KanbanBoard from "./components/KanbanBoard";
import MoveModal from "./components/MoveModal";
import ChangeHistoryCard from "./components/ChangeHistory";
import PipelineSettings from "./components/PipelineSettings";
import PipelineStages from "./components/PipelineStages";
import QuickCreateModal from "./components/QuickCreateModal";
import RecordList from "./components/RecordList";
import ConversionStrip from "./components/ConversionStrip";
import { stripDealPipeline } from "./lib/funnelStrip";
import StageTime from "./components/StageTime";
import FunnelScreen from "./components/FunnelScreen";
import ExploreScreen from "./components/ExploreScreen";
import ProductsScreen from "./components/ProductsScreen";
import { SalesStretch } from "../company-map/components/CompanyMap";
import { MAP_KEYS } from "../company-map/lib/api";
import { STRETCH_START } from "../company-map/lib/stretchUrl";
import { productsTabGone } from "./lib/prices";
import { mayLeaveQuote, releaseQuote } from "./lib/quoteGuard";
import LeadReports from "./components/LeadReports";
import Reports from "./components/Reports";
import RecordSheet from "./components/RecordSheet";
import ModuleList from "./components/ModuleList";
import ModuleRecordSheet from "./components/ModuleRecordSheet";
import BulkDialog, { BulkBar, type BulkWhat } from "./components/BulkEdit";
import RecordTags from "./components/RecordTags";
import QuoteTemplatesCard from "./components/QuoteTemplatesCard";
import { useTemplatesLeft } from "./lib/quoteTemplates";
import TagsCard from "./components/TagsCard";
import LeadAssignCard from "./components/LeadAssignCard";
import DeleteRecord, { type DeleteAsk } from "./components/DeleteRecord";
import ImportCard from "./components/ImportCard";
import DuplicatesCard from "./components/DuplicatesCard";
import RecycleBinCard from "./components/RecycleBinCard";
import TargetsCard from "./components/TargetsCard";
import ValueGroupsCard from "./components/ValueGroupsCard";
import { TAG, tagFilters, withTags } from "./lib/tags";
import { useTags } from "./lib/useTags";
import { LEAD_SOURCE, leadSourceFilters, withLeadSource } from "./lib/valueGroups";
import { isImportEntity, type ImportEntity } from "./lib/importData";
import { useValueGroups } from "./lib/useValueGroups";
import NewModuleDialog from "./components/NewModuleDialog";
import NewModuleRecordDialog from "./components/NewModuleRecordDialog";
import { useCachedResource } from "@/lib/useCachedResource";
import type { FieldDef } from "./lib/fields";
import { isOwn, makeModuleOffered } from "./lib/ownModules";
import { moduleLabel, ownHelpOf, type ModuleLink } from "./lib/modules";
import { helpNames, inSentence, moduleHelp, termText } from "./lib/moduleHelp";
import { useKnownEmpty } from "./lib/useKnownEmpty";
import ModuleHelpLine from "./components/ModuleHelpLine";
import InfoTip from "@/components/ui/InfoTip";
import { openModuleRecord, selectModule } from "./lib/urlState";
import { NO_PICK, filterWords, isPicked, pickScreen, togglePick, type Picked } from "./lib/bulkEdit";
import { useCoreStates, useModules, useOverlays, useSalesMapRead, useSourceLabels } from "./lib/useCrmMode";
import { SlotSuggestionArea, useSuggestions } from "./components/Suggestions";
import OpenQuestionsCard, { useQuestions } from "./components/OpenQuestions";
import BusinessRulesCard, { useRules } from "./components/BusinessRules";
import { openCount, railCount } from "./lib/questions";
import { suggestionFor } from "./lib/suggestions";
import * as api from "./lib/api";
import { ConnectResultCardView } from "../integrations/components/ApiConnect";
import type { ResultCard } from "../integrations/lib/apiConnect";
import { CrmError } from "./lib/api";
import {
  ADMIN_CAPABILITY,
  canCreate,
  returnTarget,
  mirrorStalled,
  NEW_DISABLED_REASON,
  modeLine,
  returnNotice,
  zohoResultCard,
  startFailureMessage,
  syncFailureMessage,
  type ConnectionInfo,
  type CrmMode,
  type SyncStatus,
} from "./lib/connect";
import {
  boardTotals,
  leadLanesOf,
  orderLanes,
  missingRequiredFields,
  needsLostReason,
  stageAccent,
  stageHue,
  type DealMove,
  type RequireableField,
} from "./lib/board";
import { railOpenFor, readBoardRail, writeBoardRail } from "./lib/boardRail";
import { needsOfRefusal, saveNeeds, stageNeeds, type StageNeed } from "./lib/stageRules";
import { readShowEmpty, showEmptyStages, writeShowEmpty } from "./lib/emptyStages";
import { groupsClosed, shownLanes } from "./lib/boardShape";
import { useBoardShape } from "./lib/useBoardShape";
import { readCardSort, writeCardSort, type CardSort } from "./lib/nextActivity";
import { chatScope } from "@/lib/sessions";
import { chipsFor, exportQuery, pointsLoadKey, queryString } from "./lib/filters";
import { EXPLORE_START } from "./lib/exploreUrl";
import { exploreHoldsReports, openExplore, reloadReportsTab } from "./lib/explore";
import { pickable, readColumns } from "./lib/fields";
import { customFilters, pruneFilters } from "./lib/filterBar";
import { placeKey, withPlaces } from "./lib/places";
import { makeMapIo } from "./lib/mapIo";
import MapLayout from "./components/MapLayout";
import { fetchTransport } from "@/lib/maps/host";
import { filterFields } from "./lib/filterFields";
import {
  clearFilters,
  isFiltered,
  moduleScope,
  resolveBareLink,
  type ViewEntity,
} from "./lib/savedViews";
import { useAllSavedViews } from "./lib/useSavedViews";
import { useViewActions } from "./lib/useViewActions";
import { useCrmViewCounts } from "./lib/useCrmViewCounts";
import {
  convertTarget,
  leadPipelineName,
  leadPipelineOptions,
  orderedPipelines,
  ownOrder,
  placesOf,
  readRemembered,
  remember,
  resolveLeadPipeline,
  resolvePipeline,
  showPicker,
} from "./lib/pipelines";
import { plusLabel } from "./lib/reports";
import { PIPELINE_GONE_NOTE, reportPipelineId } from "./lib/reportPipeline";
import { useCompactMoney } from "./lib/useCompactMoney";
import { sameId, setRefusalSink, useCrmStore } from "./lib/store";
import { invalidate } from "@/lib/dataCache";
import { dropCounts } from "@/lib/savedViews/counts";
import { useLiveRefresh } from "@/lib/liveRefresh";
import type { Deal, EntitySlug, Lead, Status } from "./lib/types";
import {
  applySort,
  closeRecord,
  hasBoard,
  hasLinked,
  listOnly,
  isBoardView,
  isEntity,
  openRecord,
  SHEET_ENTITY,
  SHEET_PARAMS,
  parseView,
  selectLayout,
  selectPipeline,
  selectRecordTab,
  selectSection,
  selectTab,
  viewHref,
  withMap,
  type CrmView,
  type SheetParam,
} from "./lib/urlState";
import {
  invalidateCrmMode,
  useBulkFlag,
  useCrmMode,
  useFieldDefs,
  useFieldLayout,
  useModulesFlag,
  useFlowFlag,
  useFunnelFlag,
  useImportFlag,
  useLeadReportsFlag,
  useExploreFlag,
  usePricesRead,
  useSavedFunnelsFlag,
  useJourneyFlag,
  useBinLeft,
  useLeadPointsFlag,
  useMergeFlag,
  useLeadAssignFlag,
  useRecycleFlag,
  useMonthTargets,
  useStageTimeFlag,
  useStageRulesFlag,
  useMapFlagKnown,
  usePlacesFlagKnown,
  useTargetsFlag,
  useQuotesFlag,
  useTaskLinksFlag,
  useOwners,
  useLeadPipelines,
  usePipelineCreate,
  useStageEdit,
  usePipelines,
  useSyncStatus,
} from "./lib/useCrmMode";
import { boundaryKey } from "./lib/boundary";
import { pushView, replaceView } from "./lib/history";
import {
  sectionLabel,
  sectionRedirect,
  shownSection,
  visibleSections,
  withShownSection,
  type SettingsSectionId,
} from "./lib/settingsSections";
import { convertSkippedNote } from "./lib/convertMapping";
import { emptyListLine, landing, landingPlan, railEntries, viewLabel, type Landing } from "./lib/views";
import { MORE_TAB, moduleOfTab, phoneNav, readNavDetail } from "./lib/phoneNav";

/** Which URL parameter opens a record of each collection. */
const PARAM_FOR: Record<EntitySlug, SheetParam> = {
  deals: "deal",
  leads: "lead",
  contacts: "contact",
  organizations: "organization",
};

/** What the page needs to know about the mode and the mirror (CRM-Z7). */
type MirrorContext = {
  mode: CrmMode;
  /** `null` when the mirror is off. */
  connection: ConnectionInfo | null;
  sync: SyncStatus | null;
  isAdmin: boolean;
  /** The mode read failed, so `mode` may be a guess (CRM-C1 review). */
  modeReadFailed: boolean;
  connecting: boolean;
  syncing: boolean;
  onConnect: () => void;
  onSyncNow: () => void;
  onDisconnect: () => Promise<void>;
  /** IN-9d: the result card of a good Zoho return. Null with the flag off. */
  connectCard: ResultCard | null;
  onDismissConnectCard: () => void;
};

function CrmPageInner({ ctx }: { ctx: MirrorContext }) {
  const toast = useToast();
  const compact = useCompactMoney();
  const searchParams = useSearchParams();
  // AH-6 (`navigation_shell.md` §4.6.9b): `/crm/home` draws THIS page, with
  // the CRM dashboard in the canvas, so the dashboard keeps the app bar, the
  // rail and the phone drawer of every other CRM view.
  const homeView = useAppHome("/crm");
  const showHome = homeView.onHome;
  // CRX 11a: off the flag a place key of the address is no filter, so an org
  // off `CRM_PLACES_ORGS` sees the list of before and no hidden filter.
  const placesFlag = usePlacesFlagKnown(ctx.mode === "native");
  // CRX 11d: off `CRM_MAP_ORGS` a `?layout=map` link opens the list.
  const mapFlag = useMapFlagKnown(ctx.mode === "native");
  const view = useMemo(
    () => withMap(withPlaces(parseView(searchParams.toString()), placesFlag), mapFlag),
    [searchParams, placesFlag, mapFlag]
  );

  const store = useCrmStore();
  // The generic modules, for the rail (CRM-Q6b). Mirror: each mirrored module.
  // Native (CRM-U17a): each module that still holds records. The server
  // decides which, so both modes read them.
  const { modules, loading: modulesLoading } = useModules(true);
  // CRM-Q17a-2 item 7: in Mirror mode, the source's names of the core
  // entities. CRM-Z10g: in Native mode, the names that an admin stored. A
  // CRM with no name, or a Mirror org off the list, keeps the CRM's names.
  // ⚠️ Not gated on `ctx.mode`. A member of a Native org off the mirror list
  // has no client mode (connection 404, settings 403), and the server serves
  // the names by its own mode. A 403 or 404 reads as no names.
  const labels = useSourceLabels(true);
  // CRM-Q20-2 (option A): the Zoho module that each core list opens, for
  // each member. With none, each list opens its own records.
  const overlays = useOverlays(ctx.mode === "mirror");
  // CRM-Q17b: whether each core entity holds records, and whether Zoho
  // turned it off. Mirror mode, for an org on `CRM_FILL_RANK_ORGS` only.
  const { states: coreStates, loading: statesLoading } = useCoreStates(ctx.mode === "mirror");
  // CRM-Q20-2 item 5: the suggestion of an empty list, for an admin only.
  const { list: suggestionList } = useSuggestions(ctx.isAdmin && ctx.mode === "mirror");
  /** The Refresh button of a module list reads page 1 again. */
  const [moduleReload, setModuleReload] = useState(0);
  /** The Refresh button of the Reports tab reads the Funnel card again too (task 6059). */
  const [funnelReload, setFunnelReload] = useState(0);
  // CRX-1b (task 2734): the modules that the company makes. "New module" is for
  // an admin of a Native CRM on `CRM_MODULES_ORGS`.
  const modulesFlag = useModulesFlag(ctx.mode === "native");
  // CRX 4d (task 6059): the Funnel screen of the Reports tab, with `CRM_FUNNEL_ORGS` on. The
  // server says it for a Native CRM, and for a Mirror CRM that may read its moves (CRX 7b).
  const funnelFlag = useFunnelFlag(true);
  // CRX 7b: the conversion strip of the board stays Native. Its window is the last 90
  // days, and each record of a Mirror CRM is undated, so it would always be empty.
  const stripFlag = funnelFlag && ctx.mode === "native";
  // CRX 6a (task 2735): the import of a file, for an admin of a Native CRM.
  const importFlag = useImportFlag(ctx.mode === "native") && ctx.isAdmin;
  // CRX 6c (task 6130): the ticks of a list, for an admin of a Native CRM.
  const bulkFlag = useBulkFlag(ctx.mode === "native") && ctx.isAdmin;
  const [bulkPick, setBulkPick] = useState<{ on: string; picked: Picked }>({ on: "", picked: NO_PICK });
  const [bulkEditing, setBulkEdit] = useState<{ on: string; what: BulkWhat } | null>(null);
  // CRX 6d (task 6114): a delete with an Undo, and the Recycle bin of an admin.
  const recycleFlag = useRecycleFlag();
  // CRX 6b (task 6131): the duplicates, for an admin.
  const mergeFlag = useMergeFlag(ctx.isAdmin);
  // CRX 10c: the mode read can come after the first list read. The effect below reads again then.
  const pointsLoad = pointsLoadKey(useLeadPointsFlag(), view.sort);
  // CRX 10b: the rules that give a new lead its owner, for an admin.
  const leadAssignFlag = useLeadAssignFlag(ctx.isAdmin);
  // The bin is off and it still holds records: an admin can delete one for good.
  const binLeft = useBinLeft(ctx.isAdmin && !recycleFlag && view.tab === "settings");
  // CRX 9c (task 6151): the targets of a Native CRM. The Reports tab reads the
  // lines of this month for the column of "By owner", and an admin sets them.
  const targetsFlag = useTargetsFlag(ctx.mode === "native");
  const monthTargets = useMonthTargets(targetsFlag && view.tab === "reports");
  const [deleting, setDeleting] = useState<DeleteAsk | null>(null);
  // The list that the Import button was pressed on says what the file holds.
  const [importEntity, setImportEntity] = useState<ImportEntity>("leads");
  // CRX 5c (task 6113): the flow charts under the funnel, with `CRM_FLOW_ORGS` on. The server
  // decides the mode, as for the funnel (CRX 7b).
  const flowFlag = useFlowFlag(true);
  // CRX 5e: a funnel with a name, and its pin on the CRM Home.
  const savedFunnelsFlag = useSavedFunnelsFlag(ctx.mode === "native");
  // CRX 5a (task 6105): the journey strip on a lead and a deal. The server says it for a
  // Native CRM on `CRM_JOURNEY_STRIP_ORGS` only, so `ctx.mode` adds nothing (see `labels`).
  const journeyFlag = useJourneyFlag(true);
  // CRX 8a (task 6141): the tasks of a record, on its Overview.
  const taskLinksFlag = useTaskLinksFlag();
  // CRX 10g-2 (task 7295): the quotes of a deal, on its Overview.
  const quotesFlag = useQuotesFlag();
  // CRX 10j-5: a Mirror CRM keeps the templates of before, and an admin can delete one.
  const templatesLeft = useTemplatesLeft(ctx.isAdmin && ctx.mode === "mirror" && quotesFlag && view.tab === "settings");
  // CRX 5b (task 6112): the time-in-stage card of the Reports tab.
  const stageTimeFlag = useStageTimeFlag(true);
  // CRX 9d (task 6150): the rules of a stage on the screen. Native and
  // `CRM_STAGE_RULES_ORGS` on. The fields that the company made give a need
  // its words and its input. Off the flag, no field read starts here.
  const stageRulesFlag = useStageRulesFlag(ctx.mode === "native");
  const { defs: dealRuleDefs } = useFieldDefs(stageRulesFlag ? "deals" : null);
  const { defs: leadRuleDefs } = useFieldDefs(stageRulesFlag ? "leads" : null);
  // CRX 5d (task 6126): "Leads by month" and "Which source pays", under the Funnel. Native
  // only (CRX 7b): a Mirror record has no entry date, so it is in no month, and both are empty.
  const leadReportsFlag = useLeadReportsFlag(ctx.mode === "native");
  // CRX 9a: Explore, under the Reports tab, on `CRM_EXPLORE_ORGS`.
  const exploreFlag = useExploreFlag(ctx.mode === "native");
  const canMakeModule = makeModuleOffered({ mode: ctx.mode, flag: modulesFlag, isAdmin: ctx.isAdmin });
  const [makingModule, setMakingModule] = useState(false);
  const [makingRecord, setMakingRecord] = useState(false);
  const [moduleSaving, setModuleSaving] = useState(false);
  // The module on screen is one that the company made (it has a board and its own New).
  const ownModule = view.tab === "module" && isOwn(modules, view.module);
  // The fields of that module, for the "New" dialog. The list read gives them, and one row is enough.
  const ownDefs = useCachedResource<FieldDef[] | null>(
    makingRecord && ownModule && view.module ? `crm:module-defs:${view.module}` : null,
    () =>
      api
        .listModuleRecords(view.module!, { page: 1, page_size: 1 })
        .then((res) => res.field_defs ?? null),
  );
  const { isMobile } = useViewMode();
  // The deal pipelines (CRM-Q3). Null until read, and null when the gateway
  // has no pipelines route: then there is one implicit pipeline and no picker.
  const { pipelines, loading: pipelinesLoading } = usePipelines(true);
  // CRM-M3a: "New pipeline" for an admin of a Native CRM on the flag.
  const pipelineCreate = usePipelineCreate(ctx.isAdmin && ctx.mode === "native");
  // CRM-M3c: the stage editor, and the own column order of each pipeline.
  const stageEdit = useStageEdit(ctx.mode === "native");
  const ownPlaces = ownOrder(stageEdit, pipelines);
  // CRM-FORMS-UI (task 4934): the Forms tab. Native and `CRM_FORMS_ORGS` on.
  const { gate: formsGate, flagOn: formsFlag, landing: formsLanding, studio: formsStudio, retry: formsRetry, draft: formsDraft, kit: formsKit } = useFormsGate(ctx.mode);
  const formsRow = showFormsRow(ctx.mode, formsFlag);
  // CRX 10f-1 (task 6199): the Products tab, while `prices` of `GET /crm/mode` is true.
  const pricesRead = usePricesRead(ctx.mode === "native");
  const productsRow = pricesRead.on;
  // A `?tab=products` with the flag off, or in Mirror mode, goes to the default tab.
  // `replaceView` leaves no bad link for Back to return to.
  const productsGone = productsTabGone(view.tab, pricesRead);
  useEffect(() => {
    if (productsGone) replaceView(viewHref(parseView("")));
  }, [productsGone]);
  // MAP-10 (task 7112): the Sales stretch of the Company map. With the flag off the tab goes, as above.
  const salesMapRead = useSalesMapRead(ctx.mode !== "mirror");
  const salesMapGone = view.tab === "sales-map" && salesMapRead.settled && !salesMapRead.on;
  useEffect(() => {
    if (salesMapGone) replaceView(viewHref(parseView("")));
  }, [salesMapGone]);
  const [formsReload, setFormsReload] = useState(0);
  // The rail row that a member clicked while the editor held edits (asks through ConfirmDialog).
  const [leaveTab, setLeaveTab] = useState<CrmView["tab"] | null>(null);
  // CRM-M4a: the lead pipelines of a Native CRM, for CRM settings. CRM-M4b: for
  // the Leads picker, a new lead and the convert dialog too.
  const { pipelines: leadPipelines, loading: leadPipelinesLoading } = useLeadPipelines(
    ctx.mode === "native",
  );
  const [remembered, setRemembered] = useState<string | null>(() => readRemembered());
  /** The pipeline a request filters by, or null for "no filter". */
  const pipelineId = resolvePipeline(pipelines, view.pipelineId, remembered);
  /** CRM-M4b: the lead pipeline on the Leads tab, `none` for the default list, or null for all. */
  const leadPipelineId =
    view.tab === "leads" ? resolveLeadPipeline(leadPipelines, view.pipelineId) : null;
  const shownLeadPipeline = leadPipelines?.find((p) => p.id === leadPipelineId) ?? null;
  /** The pipeline of the list on screen: of the deals, or of the leads. */
  const listPipelineId = view.tab === "leads" ? leadPipelineId : pipelineId;
  /** The Leads tab waits only when the link names a lead pipeline (CRM-M4b). */
  const leadsWait = view.tab === "leads" && Boolean(view.pipelineId) && leadPipelinesLoading;
  /** The Reports tab reads one pipeline only when the link names a known one (CRM-M3f). */
  const reportPipeline = view.tab === "reports" ? reportPipelineId(pipelines, view.pipelineId) : null;
  /** The view the loaders read: the URL's view plus the pipeline in effect. */
  /** The collection whose records the filters narrow: a list or a board. */
  const filterEntity: EntitySlug | null = isEntity(view.tab) ? view.tab : null;
  const { defs: filterDefs, loading: defsLoading } = useFieldDefs(filterEntity);
  // CRX 2b (task 6056): the groups of the lead sources. Off the flag there is none.
  const valueGroups = useValueGroups(filterEntity === "leads");
  // CRX 6e (task 6132): the tags of the company. Off the flag there is none.
  const tags = useTags();
  const checkDefs = useMemo(
    () => withTags(withLeadSource(filterEntity, filterDefs, valueGroups.on), tags.on),
    [filterEntity, filterDefs, valueGroups.on, tags.on],
  );
  /** The owner filter's choices: every member and record owner (CRM-X1). */
  // Always read: every surface names an owner by the name of this list.
  const owners = useOwners(true);
  // A filter the gateway would refuse is dropped before the fetch (CRM-Q8):
  // a saved view can name a custom field that is gone, and one 422 would
  // empty the whole list.
  const pruned = useMemo(
    () => pruneFilters(view, checkDefs, ctx.mode === "mirror"),
    [view, checkDefs, ctx.mode],
  );
  // The member, for the choices this browser keeps (`lib/emptyStages.ts`,
  // `lib/nextActivity.ts`). Each is kept per member and organization.
  const { access } = useAccess();
  const memberScope = chatScope(access.email, access.organization?.id);
  // The order of the cards in a deal lane (CRM-X3): five orders (Board options, Sort cards).
  const savedSort = useMemo(() => readCardSort(memberScope), [memberScope]);
  const [pickedSort, setPickedSort] = useState<{ scope: string | null; sort: CardSort } | null>(
    null
  );
  const cardSort: CardSort =
    pickedSort && pickedSort.scope === memberScope ? pickedSort.sort : savedSort;
  const exploring = exploreHoldsReports(view, exploreFlag);
  const loadView = useMemo(
    () => ({ ...pruned.view, pipelineId: listPipelineId, cardSort }),
    [pruned.view, listPipelineId, cardSort],
  );
  /** Custom filters wait for the definitions that check them. */
  const hasCustom = Object.keys(view.custom).length > 0;
  const waitingForDefs =
    (defsLoading && hasCustom) || (valueGroups.unknown && LEAD_SOURCE in view.custom) ||
    (tags.unknown && TAG in view.custom);
  /** The definitions failed: the custom filters cannot be checked, so nothing is fetched. */
  const unchecked = !defsLoading && pruned.unchecked;
  const boardOn = isBoardView(view);
  /** CRM-UI-4: the list holds the records of one company or contact only. */
  const linked = hasLinked(view);
  /** CRM-UI-4 and AH-5: a list that no board draws, over every pipeline. */
  const onlyList = listOnly(view);
  // Stable keys for the filters that are objects: the load effect watches them.
  const rangesKey = JSON.stringify(loadView.ranges);
  const closedKey = JSON.stringify(loadView.closed ?? {});
  const customKey = JSON.stringify(loadView.custom);
  // CRX 11a: the place filter is an object too.
  const placeFilterKey = placeKey(loadView);
  // Saved views (CRM-Q8, CRM-U8): chips in row 1 of each list. A link that
  // carries only `?view=<id>` needs the views of all four lists to find its tab.
  const allViews = useAllSavedViews();
  const savedList = useMemo(() => Object.values(allViews).flat(), [allViews]);
  const { open: openDrawer, close: closeDrawer } = useMobileDrawer();
  /** The rail of views: open from `lg` up, folded below, the member's call
   *  inside a band. The one rule My Tasks uses (`lib/railFold.ts`). */
  const rail = useRailFold();
  const [creating, setCreating] = useState<EntitySlug | null>(null);
  /** Local, not in the store: an in-flight download is this button's state,
   *  not the collection's, and reusing `saving` would grey out the sheet. */
  const [exporting, setExporting] = useState(false);
  const [converting, setConverting] = useState<Lead | null>(null);
  /**
   * Where the open record came from, for `j` and `k` (CRM-X4 item 5): the
   * list on screen, or one lane of the board. Null for a record opened from
   * a link, from Cmd-K or from a related list, which has no list behind it.
   */
  const [cameFrom, setCameFrom] = useState<
    { param: SheetParam; lane: string | null } | null
  >(null);
  /** A move the gateway would refuse as sent — held until the modal answers. */
  const [pendingMove, setPendingMove] = useState<{
    entity: "deals" | "leads";
    move: DealMove;
    status: Status;
    needsReason: boolean;
    missing: RequireableField[];
    /** A lead move from the record page: one `patchRecord`, and no record reload. */
    fromRecord?: boolean;
    /** CRX 9d: what the stage needs, on `CRM_STAGE_RULES_ORGS`. It replaces `missing`. */
    needs?: StageNeed[];
    /** CRX 9d: why the last save was refused. The dialog stays open with it. */
    error?: string | null;
  } | null>(null);

  /**
   * The view before a job link (CRM-X2). The command bar puts `/crm?do=<job>`
   * in place of the whole query, so the open record is gone from the address
   * when the job runs. This keeps the last view that named no job.
   */
  const viewBeforeJob = useRef<CrmView | null>(null);
  useEffect(() => {
    if (!searchParams.get("do")) viewBeforeJob.current = view;
  }, [view, searchParams]);
  /** A `log-call` ask for one record: its Timeline composer opens on Call. */
  const [callAsk, setCallAsk] = useState<{ n: number; id: string } | null>(null);
  /** The list whose search box a job asked to focus, once it is on screen. */
  const focusFor = useRef<FocusAsk | null>(null);
  const [focusAsk, setFocusAsk] = useState(0);
  /** The hint of `log-call` with no record, for the Deals list it opened. */
  const [jobHint, setJobHint] = useState<string | null>(null);

  /** Every navigation in this app is a URL rewrite — Back closes the sheet.
   *  ⚠️ `pushView`, never `router.push`: a router push waits on a server
   *  request before the view changes, and a held request left the rail dead
   *  (`lib/history.ts`). */
  const go = useCallback((next: CrmView) => pushView(viewHref(next)), []);
  // CRM-M3f: a chosen pipeline that the server answers with a 404 (it was deleted,
  // say) falls back to all pipelines, with one plain line, so the picker stays and
  // Retry does not send the same id again. Only a 404 of THIS pipeline counts: a
  // 502 keeps a valid choice. `replaceView` leaves no bad link for Back to return to.
  const [reportNotice, setReportNotice] = useState<string | null>(null);
  /** Set by the picker, read once by the next read of the tab (CRM-M3f). */
  const reportPick = useRef(false);
  const reportFailure = store.reportsFailure;
  useEffect(() => {
    if (view.tab !== "reports" || !reportPipeline || store.loading) return;
    if (reportFailure && reportFailure.status === 404 && reportFailure.pipelineId === reportPipeline) {
      setReportNotice(PIPELINE_GONE_NOTE);
      replaceView(viewHref(selectPipeline(view, null)));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view.tab, reportPipeline, reportFailure, store.loading]);
  // The line explains the fall back and no more: it goes when the member leaves the tab.
  useEffect(() => {
    if (view.tab !== "reports") setReportNotice(null);
  }, [view.tab]);
  // A click on the board or the list while a card is open shows that record in
  // the same card. It replaces the URL, so Back closes the card, as a step of
  // `j` or `k` does (ORC-1, D181).
  const cardOpen = view.record !== null || view.moduleRecord !== null;
  const openInCard = useCallback(
    (next: CrmView) => (cardOpen ? replaceView : pushView)(viewHref(next)),
    [cardOpen],
  );

  // A link that carries only `?view=<id>` opens that view (CRM-Q8).
  const search = searchParams.toString();
  useEffect(() => {
    const opened = resolveBareLink(search, savedList);
    if (opened) replaceView(viewHref(opened));
  }, [search, savedList]);

  // CRM-Q17b item 3: a bare `/crm` opens on the first row that holds
  // records (`lib/views.ts` `landing`). With no state from the gateway, only
  // the overlays count: a module that plays Deals opens in place of the
  // empty Deals board. Nothing loads until the answer is known, so the
  // empty board never shows first. A replace, so Back leaves the CRM.
  // ⚠️ ONCE for each mount (`landingPlan`). A bare `/crm` is also the Deals
  // board, so the member's own click on Deals, or a read of the mode that
  // comes again, must not land a second time (fix round 1, P1).
  const [landed, setLanded] = useState(false);
  const landingKnown = ctx.mode !== "mirror" || (!modulesLoading && !statesLoading);
  const landingTo: Landing | null =
    !landed && search === "" && ctx.mode === "mirror" && landingKnown
      ? landing(railEntries(modules, labels, overlays, coreStates), coreStates, modules, overlays)
      : null;
  const landingHref = landingTo
    ? viewHref(
        landingTo.kind === "module"
          ? selectModule(view, landingTo.module)
          : selectTab(view, landingTo.tab),
      )
    : null;
  const plan = landingPlan({
    // AH-6: the dashboard is the landing of `/crm/home`, and a member who
    // leaves it chose a view.
    decided: landed || showHome,
    search,
    mirror: ctx.mode === "mirror",
    known: landingKnown,
    target: landingHref,
    here: viewHref(view),
  });
  // State that follows the address: settled during the render, so no
  // effect sets state (the React rule for derived state).
  // AH-6: only a dashboard with the gate on decides the landing. With the
  // gate off, the address becomes `/crm` and the bare landing runs.
  if (plan.decide || (homeView.homeOn && !landed)) setLanded(true);
  const landingPending = plan.pending;
  useEffect(() => {
    if (plan.redirect) replaceView(plan.redirect);
  }, [plan.redirect]);

  useEffect(() => {
    store.loadVocabulary();
    // Loaded once: the vocabulary is small and every tab needs it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    // CRM-Q17b item 3: a bare `/crm` waits for its first screen.
    if (landingPending) return;
    // AH-6: the dashboard reads its own read. The view loads when the member leaves it.
    if (showHome) return;
    // Deals waits for the pipeline list, so the board loads once and not twice.
    if (view.tab === "deals" && pipelinesLoading) return;
    if (leadsWait) return;
    // Reports waits too, so a link with `?pipeline=` reads once (CRM-M3f).
    if (view.tab === "reports" && pipelinesLoading) return;
    if (waitingForDefs || unchecked) return;
    // CRX 9a: Explore holds the Reports tab, and its filters are not the filters of the reports. Reading them would waste reads and could put a banner over Explore.
    if (exploring) return;
    if (boardOn) {
      if (view.tab === "leads") store.loadLeadBoard(loadView);
      else store.loadBoard(loadView);
    }
    // ⚠️ `settings` and `reports` are tabs and NOT collections:
    // `loadList("settings", …)` would request `/crm/settings` and empty the
    // screen with a 404. The vocabulary settings edits is loaded once, above;
    // reports has four reads of its own.
    else if (view.tab === "reports") {
      const picked = reportPick.current;
      reportPick.current = false;
      store.loadReports(loadView, reportPipeline, picked);
    }
    else if (isEntity(view.tab)) store.loadList(view.tab, loadView);
    // ⚠️ Every field `listQuery` reads has to be in this list, `sort`/`dir`
    // included: a filter the effect does not watch is a control that changes
    // its own appearance and issues no request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    view.tab,
    view.layout,
    exploring,
    listPipelineId,
    reportPipeline,
    pipelinesLoading,
    leadsWait,
    view.q,
    view.statusId,
    view.includeConverted,
    view.owner,
    view.sort,
    view.dir,
    view.source,
    view.linked?.company_id,
    view.linked?.contact_id,
    view.state,
    closedKey,
    rangesKey,
    customKey,
    placeFilterKey,
    waitingForDefs,
    unchecked,
    cardSort,
    landingPending,
    showHome,
    pointsLoad,
  ]);

  useEffect(() => {
    if (view.record) store.loadRecord(view.record.entity, view.record.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view.record?.entity, view.record?.id]);

  /** The collection a LIST is showing. A board is not a list, so it is null there. */
  const listEntity: EntitySlug | null = isEntity(view.tab) && !boardOn ? view.tab : null;
  const listFieldDefs = filterDefs;
  // CRX 6c: the ticks belong to one list with one filter. Another one starts with none.
  const bulkQuery = listEntity
    ? queryString({ ...exportQuery(listEntity, loadView), sort: undefined, dir: undefined })
    : "";
  const bulkOn = `${listEntity}${bulkQuery}`;
  // CRX 11d: the reads of the Map layout. The points are read with the filters of the list
  // (`bulkQuery`), so the map holds the records of the list (`crm_complete.md` §18.1 rule 4).
  const mapIo = useMemo(
    () =>
      makeMapIo(listEntity ?? "leads", bulkQuery, {
        getMapPoints: api.getMapPoints,
        getRecord: api.getRecord,
        lookupPlace: api.lookupPlace,
        getAggregate: api.getAggregate,
        states: async () => new TextDecoder().decode((await fetchTransport({ kind: "boundary", name: "india-states" }, new AbortController().signal)) ?? new ArrayBuffer(0)),
      }),
    [listEntity, bulkQuery],
  );
  const picked = bulkFlag && bulkPick.on === bulkOn ? bulkPick.picked : NO_PICK;
  const setPicked = (next: Picked) => setBulkPick({ on: bulkOn, picked: next });
  const anyPicked = picked.all || picked.ids.length > 0;
  // The dialog belongs to that list too, so another list never opens it again.
  const bulkEdit = bulkEditing?.on === bulkOn ? bulkEditing.what : null;
  // How many fields the Columns dialog would offer. The button hides at 0.
  const { layout: columnLayout } = useFieldLayout(filterEntity);
  const columnChoices = pickable(
    columnLayout?.studio === true ? columnLayout.fields : listFieldDefs,
  ).length;

  // A job asked for the search box of a list (CRM-X2). The address may change
  // a render after the ask, so the ask waits here until that list is on screen.
  // It also waits for the command bar to finish closing, or the bar takes the
  // focus back (`afterDialogsClose`).
  useEffect(() => {
    const { focus, keep } = focusAskFor(focusFor.current, listEntity, Date.now());
    focusFor.current = keep;
    if (!focus) return;
    return afterDialogsClose(() => void focusPageFilter());
  }, [focusAsk, listEntity]);

  /**
   * Run the plan of a job (`lib/shellJobs.ts`). The address changes through
   * `replaceView`, as `shell/doJob.tsx` does, so nothing waits on the
   * server. A replace, not a push: the job link was the last entry, so Back
   * returns to the view before it.
   */
  function runJob(plan: JobPlan): void {
    replaceView(viewHref(plan.view));
    const opened = plan.view.record;
    if (plan.composeCall && opened) {
      setCallAsk((ask) => ({ n: (ask?.n ?? 0) + 1, id: opened.id }));
    }
    if (plan.focusSearch && isEntity(plan.view.tab)) {
      focusFor.current = { entity: plan.view.tab, at: Date.now() };
      setFocusAsk((n) => n + 1);
    }
    setJobHint(plan.hint);
  }
  /** The hint shows on the Deals list it was given for, and nowhere else. */
  const hintShown = jobHint && listEntity === "deals" && !view.record ? jobHint : null;

  /** The Map layout reads its points again when this changes (`reload`). */
  const [mapReload, setMapReload] = useState(0);
  // CRX 11e: "Customers nearby" moves the camera from outside the map, and
  // `MapLayout` reads the address once. So the press draws the map again, under
  // a new key. The key changes in the render that closes the record: a later one
  // lets the old map write its own camera back to the address.
  const [mapJump, setMapJump] = useState({ key: 0, pending: false });
  if (mapJump.pending && !view.record) setMapJump({ key: mapJump.key + 1, pending: false });
  /** What the Refresh button re-reads — one branch per kind of tab. */
  function reload(): void {
    // CRM-UI-3: a Refresh reads each count again, a failed one too.
    dropCounts(api.VIEW_COUNT_PREFIX);
    if (boardOn) {
      if (view.tab === "leads") void store.loadLeadBoard(loadView);
      else void store.loadBoard(loadView);
    }
    // The settings tab's collection IS the vocabulary the whole app renders
    // from, so its re-read is the same call the page makes on mount.
    else if (view.tab === "settings") void store.loadVocabulary();
    else if (view.tab === "reports") {
      // The funnel, and Explore when it is open, read again by this token.
      setFunnelReload((n) => n + 1);
      reloadReportsTab(view, exploreFlag, {
        clearNotice: () => setReportNotice(null),
        loadReports: () => void store.loadReports(loadView, reportPipeline),
      });
    }
    else if (view.tab === "module") setModuleReload((n) => n + 1);
    else if (view.tab === "forms") setFormsReload((n) => n + 1);
    // MAP-10: the open map reads again when its key drops (`useCachedResource`).
    else if (view.tab === "sales-map") invalidate(MAP_KEYS);
    else if (listEntity) {
      void store.loadList(listEntity, loadView);
      // CRX 11d: the Map layout reads its points again, as the list does.
      setMapReload((n) => n + 1);
    }
  }
  // Task #124: the assistant wrote a lead, a deal or an activity. Drop the
  // cached CRM reads and re-read the tab the member looks at, with no click.
  // `reload` is a fresh closure each render, so the hook keeps the latest.
  useLiveRefresh(() => {
    invalidate("crm:");
    reload();
  }, "crm");
  const statusesFor = (entity: EntitySlug | null): Status[] =>
    entity === "deals"
      ? store.dealStatuses
      : entity === "leads"
        ? store.leadStatuses
        : [];

  // CRX 11d: how a stage draws on the map, by the one stage colour of the CRM (`stageAccent`). The
  // pin, the dot of a row and the pill of a card read the same hue.
  const mapListStatuses = listEntity ? statusesFor(listEntity) : [];
  const mapStage = useMemo(() => {
    const looks = new Map(
      mapListStatuses.map((s) => {
        const accent = stageAccent(s, ctx.mode);
        return [s.id, { name: s.name, dot: accent.dot, chip: accent.chip, hue: stageHue(s, ctx.mode) }] as const;
      }),
    );
    return (id: string | null) => (id ? (looks.get(id) ?? null) : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [store.dealStatuses, store.leadStatuses, listEntity, ctx.mode]);

  const barDefs = filterDefs;

  /**
   * The saved views of the list on screen (CRM-U8): one controller for a
   * core list and for a module list. The scope is the key of the list. The
   * default view keeps its columns in this browser. A saved view keeps them
   * on the view (`lib/useViewActions.ts`).
   */
  const viewScope: ViewEntity | null =
    filterEntity ?? (view.tab === "module" && view.module ? moduleScope(view.module) : null);
  // A pick of the default view changes this browser's key, so the page draws again.
  const [, setColumnsTick] = useState(0);
  const viewActions = useViewActions({
    scope: viewScope,
    view,
    // A link that names a lead pipeline keeps it while the list loads (CRM-M4b).
    pipelineId: leadsWait ? view.pipelineId : listPipelineId,
    defaultColumns: viewScope ? readColumns(viewScope) : null,
    go,
    onError: store.setError,
    onSaved: (made) =>
      toast.show({ key: "crm-view", variant: "success", title: `Saved ${made.name}` }),
  });
  const activeSaved = viewActions.active;
  /** The member picked columns: a saved view keeps them, the default view keeps them here. */
  const onColumnsPicked = (keys: string[]) => {
    if (activeSaved) viewActions.setColumns(keys);
    else setColumnsTick((n) => n + 1);
  };
  const [choosingColumns, setChoosingColumns] = useState(false);
  // CRM-UI-3: the count of each view chip of the list on screen.
  const viewCounts = useCrmViewCounts({
    scope: landingPending ? null : viewScope,
    memberScope,
    views: viewActions.views,
    activeId: activeSaved?.id ?? null,
    view,
    me: access.email,
    ctx: {
      mirror: ctx.mode === "mirror",
      defs: checkDefs,
      defsLoading,
      pipelines,
      pipelinesLoading,
      remembered,
      leadPipelines,
      leadPipelinesLoading,
    },
  });

  /** The rail rows of the generic modules (CRM-Q6b), and where a lookup opens. */
  const railModules = {
    modules,
    active: !showHome && view.tab === "module" ? (view.module ?? null) : null,
    onSelect: (module: string) => {
      go(selectModule(view, module));
      if (isMobile) closeDrawer();
    },
    make: canMakeModule
      ? {
          onNew: () => {
            setMakingModule(true);
            if (isMobile) closeDrawer();
          },
        }
      : null,
  };
  function openLink(link: ModuleLink): void {
    if (link.kind === "record") openAlone(openRecord(view, PARAM_FOR[link.entity], link.id));
    else openAlone(openModuleRecord(view, link.module, link.id));
  }

  // The places of the pipeline on screen. The chips, the stage menu and the
  // board all read them (task #838).
  const places = useMemo(() => placesOf(pipelines, pipelineId, ownPlaces), [pipelines, pipelineId, ownPlaces]);
  // A deal sits in its own pipeline. One with none gets the default one.
  const recordPipeline =
    view.record?.entity === "deals"
      ? (store.record as { pipeline_id?: string | null } | null)?.pipeline_id ?? null
      : null;
  const recordPlaces = useMemo(
    // A deal with no pipeline is in the default one, not in the board's (CRM-M3).
    () => placesOf(pipelines, view.record?.entity === "deals" ? recordPipeline : pipelineId, ownPlaces),
    [pipelines, recordPipeline, pipelineId, view.record?.entity, ownPlaces],
  );
  const chips = listEntity
    ? chipsFor(listEntity, statusesFor(listEntity), view, ctx.mode, places)
    : [];
  /** CRM-Q20-2: the suggestion of the core list on screen, list or board. */
  // A filtered list (CRM-UI-4) shows its rows, never the suggestion.
  const slotSuggestion =
    isEntity(view.tab) && !linked ? suggestionFor(suggestionList, view.tab) : null;

  const totals = boardTotals(store.lanes);
  // CRM-M4b: the lanes of the lead pipeline on screen.
  const leadLanes = leadLanesOf(store.leadLanes, shownLeadPipeline);
  const leadCount = leadLanes.reduce((n, lane) => n + lane.count, 0);
  /** Every deal on the board, won and lost too, under the filters on screen. */
  const dealCount = store.lanes.reduce((n, lane) => n + lane.count, 0);

  /**
   * CRM-Q17b item 4: why the collection on screen holds no record. A filter
   * says "Nothing matches this view.", and with no filter the line says
   * why: Zoho turned the module off, Zoho sent none, or none exists yet.
   */
  const emptyLineOf = (entity: EntitySlug): string =>
    emptyListLine(viewLabel(entity, labels), {
      filtered: isFiltered(view),
      mirror: ctx.mode === "mirror",
      turnedOff: coreStates?.[entity]?.turned_off === true,
    });

  // CRX-HELP (task 6300): what the module on screen is for, in the org's own
  // record names. A list, a board and an empty state draw it.
  const helpNameSet = useMemo(() => helpNames(labels), [labels]);
  const pageHelp = useMemo(
    () =>
      filterEntity
        ? moduleHelp(filterEntity, helpNameSet, null, { mirror: ctx.mode === "mirror" })
        : view.tab === "module" && ownModule
          ? moduleHelp("module", helpNameSet, ownHelpOf(modules, view.module))
          : null,
    [filterEntity, helpNameSet, view.tab, view.module, ownModule, modules, ctx.mode],
  );
  // The pages with no list: Reports, Forms and the dashboard say what they are for too.
  const pageKindHelp = useMemo(
    () =>
      showHome
        ? moduleHelp("dashboard", helpNameSet)
        : view.tab === "reports"
          ? moduleHelp("reports", helpNameSet)
          : view.tab === "forms"
            ? moduleHelp("forms", helpNameSet)
            : null,
    [showHome, view.tab, helpNameSet],
  );

  // Empty stages on the Deals board (lib/emptyStages.ts). The member's choice
  // is kept in this browser per member and organization. With no choice, the
  // board hides them in Mirror mode and shows them in Native mode.
  const savedEmpty = useMemo(() => readShowEmpty(memberScope), [memberScope]);
  const [pickedEmpty, setPickedEmpty] = useState<{ scope: string | null; show: boolean } | null>(
    null
  );
  const showEmpty = showEmptyStages(
    ctx.mode,
    pickedEmpty && pickedEmpty.scope === memberScope ? pickedEmpty.show : savedEmpty
  );
  // CRM-X8b: card fields, folded lanes and the won and lost lane.
  const boardShape = useBoardShape(memberScope, view.tab === "leads" ? "leads" : "deals");
  // The one column order, for this mode (lib/board.ts `orderLanes`, D137).
  // The places come from the pipeline on screen, or from the default one when
  // the board sends no `pipeline_id`. CRM settings orders its list the same way.
  const dealLanes = shownLanes(
    orderLanes(store.lanes, ctx.mode, places),
    showEmpty,
    // With "Won and Lost at the end", a board where a card moves keeps each
    // of them, to drop on (CRM tidy 3a). Off, the saved order rules (D137).
    groupsClosed(boardShape.shape) && ctx.mode !== "mirror",
  );

  // An empty list explains itself in its empty state, with the add button. The line under
  // the view bar then waits, so one screen holds ONE explanation (and one link).
  // A load keeps the last known answer, so the line does not flip on a reload (M1).
  const listIsEmpty = useKnownEmpty(
    `${view.tab}|${view.module ?? ""}`,
    store.loading,
    !isFiltered(view) &&
      (boardOn
        ? (view.tab === "leads" ? leadCount === 0 && leadLanes.length > 0 : dealCount === 0 && dealLanes.length > 0)
        : store.total === 0),
  );
  // AH-6: the dashboard is no board, so its rail follows `rail`, as on a list.
  const dealBoard = !showHome && boardOn && view.tab === "deals";
  // CRM-UX-3: on the Deals board the rail starts folded at every width, and
  // the member's call is kept per member. Off the board `rail` rules as before.
  const savedBoardRail = useMemo(() => readBoardRail(memberScope), [memberScope]);
  const [pickedBoardRail, setPickedBoardRail] = useState<{
    scope: string | null;
    open: boolean;
  } | null>(null);
  const boardRailChoice =
    pickedBoardRail && pickedBoardRail.scope === memberScope
      ? pickedBoardRail.open
      : savedBoardRail;
  const railOpen = railOpenFor(dealBoard, boardRailChoice, rail.open);
  const toggleRail = () => {
    if (!dealBoard) return rail.toggle();
    const next = !railOpen;
    writeBoardRail(memberScope, next);
    setPickedBoardRail({ scope: memberScope, open: next });
  };
  // A rail row can lead to the Deals board, where the rail folds under it.
  // The focus then goes to the toggle that opens the rail again.
  const focusInRail = useRef(false);
  useEffect(() => {
    if (railOpen || !focusInRail.current) return;
    focusInRail.current = false;
    if (document.activeElement && document.activeElement !== document.body) return;
    const label = railLabel({ open: false, noun: "the views" });
    document.querySelector<HTMLElement>(`[aria-label="${label}"]`)?.focus();
  }, [railOpen]);
  const mayCreate = canCreate(ctx.mode);
  // The second lock (task 6070): the record page never draws a record whose id is
  // not the id in the address. It shows its loading state until the right one lands.
  const shownRecord =
    view.record && store.record && sameId(store.record.id, view.record.id) ? store.record : null;

  /** A board drop, or the status pill in the sheet. Same request either way. */
  async function moveDeal(move: DealMove, target: Status) {
    await moveCard("deals", move, target);
  }

  /**
   * A stage change from the record page: ONE save with no blank record. After a
   * good save the record is read again, so the Timeline has its stage line and
   * the link to Zoho (`ext_url`, which only the GET adds) stays. The re-read
   * runs only while the sheet still names this record.
   */
  async function saveStage(entity: "deals" | "leads", id: string, body: Record<string, unknown>) {
    if (await store.patchRecord(entity, id, body)) await store.refreshRecord(entity, id);
  }

  /** CRX 9d: the fields that the company made, for the needs of a stage of `entity`. */
  function ruleDefsOf(entity: "deals" | "leads"): FieldDef[] | null {
    return entity === "deals" ? dealRuleDefs : leadRuleDefs;
  }

  /**
   * CRX 9d: the save of the move dialog on `CRM_STAGE_RULES_ORGS`. ONE PATCH
   * carries the values and the stage, so a refused value moves nothing. The
   * dialog stays open while it saves. A refusal keeps it open with the words of
   * the gateway, and the card stays in its lane. Cancel leaves it there too.
   */
  async function confirmNeeds(
    pending: NonNullable<typeof pendingMove>,
    payload: Record<string, unknown>,
  ) {
    const { entity, move } = pending;
    const kind = entity === "deals" ? "deal" : "lead";
    // The one request of the move: the record page patches the record, and the
    // board moves the card. Each gives null when the record moved.
    const save = pending.fromRecord
      ? async (body: Record<string, unknown>) => {
          if (await store.patchRecord(entity, move.dealId, { status_id: move.toStatusId, ...body })) return null;
          const refusal = useCrmStore.getState().refusal;
          return { message: refusal?.message ?? null, detail: refusal?.detail };
        }
      : (body: Record<string, unknown>) =>
          entity === "leads" ? store.moveLead(move, body) : store.moveDeal(move, body);
    const result = await saveNeeds(pending.needs ?? [], payload, kind, ruleDefsOf(entity), save);
    if (result.moved) {
      setPendingMove(null);
      if (pending.fromRecord) await store.refreshRecord(entity, move.dealId);
      else if (view.record) void store.refreshRecord(view.record.entity, view.record.id);
      return;
    }
    // The dialog says it, so the page banner does not say it twice.
    if (!pending.fromRecord) store.setError(null);
    // The held needs stay, with their answers, and the refusal adds the ones it names.
    setPendingMove({ ...pending, needs: result.needs, error: result.error ?? api.TRY_AGAIN });
  }

  /** The same move for a lead on the Leads board. `move.dealId` holds the lead id. */
  async function moveCard(entity: "deals" | "leads", move: DealMove, target: Status) {
    const onBoard: Array<Record<string, unknown>> =
      entity === "deals"
        ? store.lanes.flatMap((l) => l.rows)
        : leadLanes.flatMap((l) => l.rows);
    const deal =
      onBoard.find((d) => d.id === move.dealId) ??
      (shownRecord && shownRecord.id === move.dealId ? (shownRecord as Record<string, unknown>) : null);
    // Both gates read forward, in the gateway's own order. It refuses either
    // one BEFORE writing any of the transition's three effects, so a board
    // that discovered them from an error toast would have already animated the
    // card into the lane it is not allowed to be in.
    const needsReason = Boolean(deal && needsLostReason(deal, target));
    // CRX 9d: on `CRM_STAGE_RULES_ORGS`, a lead status has needs too, and a
    // stage may need a field that the company made.
    const kind = entity === "deals" ? "deal" : "lead";
    const needs = stageRulesFlag && deal ? stageNeeds(deal, target, kind, ruleDefsOf(entity)) : null;
    // Entry requirements belong to deal stages. A lead status requires nothing.
    const missing = !needs && deal && entity === "deals" ? missingRequiredFields(deal, target) : [];
    if (needsReason || missing.length > 0 || (needs?.length ?? 0) > 0) {
      // The picker the organization requirement needs. Requested here rather
      // than on mount because the directory is a picker, not a mirror — and
      // unconditionally rather than only for that one field, because the call
      // is idempotent and a branch on which field is missing is a branch that
      // gets it wrong once.
      store.loadDirectories();
      setPendingMove({ entity, move, status: target, needsReason, missing, needs: needs ?? undefined });
      return;
    }
    const refused = entity === "leads" ? await store.moveLead(move) : await store.moveDeal(move);
    // CRX 9d: the gateway saw a need that the board did not (a value the card
    // row does not carry). The card is back in its lane, and the dialog asks.
    const asked = stageRulesFlag && refused ? needsOfRefusal(refused.detail, kind, ruleDefsOf(entity)) : null;
    if (asked) {
      store.setError(null);
      store.loadDirectories();
      setPendingMove({ entity, move, status: target, needsReason: false, missing: [], needs: asked });
      return;
    }
    // Guarded in the store: it reads only while the sheet still names this record.
    if (view.record) void store.refreshRecord(view.record.entity, view.record.id);
  }

  /**
   * The ids of the list the open record came from, in the order on screen.
   * Null when no list is behind it, or when the list no longer holds it (a
   * deal moved to another lane), so the arrows hide and the keys do nothing.
   */
  function recordOrder(): string[] | null {
    if (!cameFrom || !view.record || cameFrom.param !== view.record.param) return null;
    const rows: Array<Record<string, unknown>> =
      cameFrom.lane === null
        ? store.rows
        : ((view.tab === "leads" ? leadLanes : dealLanes).find(
            (lane) => lane.status.id === cameFrom.lane,
          )?.rows ?? []);
    const ids = rows.map((row) => String(row.id));
    return ids.includes(view.record.id) ? ids : null;
  }

  /**
   * Open a record in the card, from the list or lane *from*, which `j` and `k` then walk. Unsaved
   * lines of a quote ask first (CRX 10g-2). False: the member stays, and nothing changed.
   */
  function openFrom(from: typeof cameFrom, next: CrmView): boolean {
    if (!mayLeaveQuote(viewHref(next))) return false;
    setCameFrom(from);
    openInCard(next);
    return true;
  }

  /** Open a record and forget the list: it came from a link or a related row. */
  function openAlone(next: CrmView): void {
    if (!mayLeaveQuote(viewHref(next))) return;
    setCameFrom(null);
    go(next);
  }

  /** CRM-M4b: where the deal of the lead in the convert dialog opens. */
  const convertsTo = convertTarget(converting ?? {}, leadPipelines, pipelines, pipelineId);

  async function convert(body: Record<string, unknown>) {
    if (!converting) return;
    const result = await store.convertLead(
      converting.id,
      // The deal joins the pipeline on screen (CRM-M3). None: the one that the
      // lead's pipeline feeds (CRM-M4b), else the default one.
      convertsTo.send ? { ...body, pipeline_id: convertsTo.send } : body,
    );
    const dealId = result?.deal.id ?? null;
    setConverting(null);
    // CRM-C6a: say which lead values the conversion mapping did not copy.
    const note = convertSkippedNote(result?.skipped);
    if (note) {
      toast.show({ key: "crm-convert-skipped", variant: "success", title: "Lead converted", description: note });
    }
    if (dealId) {
      // Land on the deal that was just made: the conversion's whole point is
      // that the work continues there.
      openAlone(openRecord(selectTab(view, "deals"), "deal", dealId));
    }
  }

  // The settings section on screen (CRM-C1, crm_platform.md §20.4). A
  // missing or unknown section goes to the caller's default through
  // `replaceView`, so Back does not return to the bad URL. A known section
  // the caller cannot open draws the default and keeps its URL. Nothing is
  // rewritten while the access read loads or is stale, or while the mode
  // read failed: then the caller is a guess, and an admin's link would be
  // lost (`sectionRedirect`).
  const { loading: accessLoading, stale: accessStale } = useAccess();
  // CRM-C6a: the Native `field-mapping` section needs `studio_admin` of the
  // layout. The read is shared with the Fields card, which reads leads first.
  const studioProbe = useFieldLayout(ctx.isAdmin && ctx.mode !== "mirror" ? "leads" : null);
  const studioAdmin = studioProbe.layout?.studio_admin === true;
  // CRM-Q32-3 (§18.14.5): the open questions of an admin in Mirror mode. The
  // read decides the section, the rail count and the default section. A 404
  // `questions_off` hides all three.
  const questions = useQuestions(ctx.isAdmin && ctx.mode === "mirror");
  const questionsOpen = openCount(questions.read);
  // CRM-Q33: the business rules of each member in Mirror mode. A 404
  // `rules_off` hides the section.
  const rules = useRules(ctx.mode === "mirror");
  const sectionCtx = useMemo(
    () => ({
      isAdmin: ctx.isAdmin,
      mode: ctx.mode,
      studioAdmin,
      questions: questions.gate,
      openQuestions: questionsOpen,
      rules: rules.gate,
      valueGroups: valueGroups.on,
      imports: importFlag,
      tags: tags.on,
      quotes: quotesFlag,
      templatesLeft,
      recycle: recycleFlag || binLeft,
      targets: targetsFlag,
      merge: mergeFlag,
      leadAssign: leadAssignFlag,
    }),
    [ctx.isAdmin, ctx.mode, studioAdmin, questions.gate, questionsOpen, rules.gate, valueGroups.on, importFlag, tags.on, quotesFlag, templatesLeft, recycleFlag, binLeft, mergeFlag, targetsFlag, leadAssignFlag],
  );
  const settingsSection = shownSection(view.section, sectionCtx);
  // CRM-U17b-2a and U17b-3: the ONE undo scope of the CRM. It follows the tab
  // and the section that the page DRAWS, so an entry clears when its card leaves
  // the screen (`lib/undoScope.ts`).
  const undoScope = crmUndoScope(view.tab, settingsSection);
  const undoApi = useUndoScope(undoScope);
  // CRM-U17b-3: the claim, for a write that lands late, and the clear when the
  // CRM unmounts. `setScope` never changes, so the cleanup runs on unmount only.
  useEffect(() => claimCrmScope(undoScope), [undoScope]);
  const { setScope } = undoApi;
  useEffect(() => () => leaveCrm(setScope), [setScope]);
  // A Ctrl+Z whose undo failed has no mark to show it, so a toast does.
  const undoFailed = undoFailureWords(undoApi.error);
  useEffect(() => {
    if (undoFailed) toast.show({ key: "crm-undo-failed", variant: "error", title: undoFailed });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `toast` is a new object each render
  }, [undoFailed]);
  // The default section reads the open count, so a bare settings URL waits
  // for the read of the questions too.
  const sectionTrusted =
    !accessLoading && !accessStale && !ctx.modeReadFailed && questions.gate !== "unknown" &&
    rules.gate !== "unknown";
  useEffect(() => {
    const redirect = sectionRedirect(view, sectionCtx, sectionTrusted);
    if (redirect) replaceView(viewHref({ ...view, section: redirect }));
  }, [view, sectionCtx, sectionTrusted]);

  // The scope line beside the name. CRM-Z7 puts the mode here ("Native", or
  // "Synced from Zoho · 4 min ago"). Until a mode exists, it says what the
  // view on screen holds.
  const viewLine =
    boardOn && view.tab === "deals"
      ? // Weighted sits next to the raw total rather than replacing it:
        // "₹4.2Cr in the pipeline" is what is on the table and "₹1.6Cr
        // weighted" is what the forecast believes, and a line that showed
        // only one of them would be answering a different question.
        `${totals.count} open ${inSentence(helpNameSet.deals.plural)} · ${compact(totals.amount, totals.currency)} in the pipeline · ${compact(totals.weighted, totals.currency)} weighted${
          totals.others.length > 0 ? ` · ${plusLabel(totals.others, (o) => o.amount)}` : ""
        }`
      : boardOn
        ? `${leadCount} leads by status`
        : view.tab === "settings"
          ? `Settings · ${sectionLabel(settingsSection)}`
          : view.tab === "reports"
            ? "Forecast, funnel, win rate and who is carrying what"
            : view.tab === "forms"
            ? "Lead capture forms for your website"
            : view.tab === "products"
            ? "The prices of your products"
            : view.tab === "sales-map"
            ? `Last 12 months · ${view.stretch?.mine ? "the enquiries you own" : "every enquiry"}`
            : view.tab === "module"
              ? moduleLabel(modules, view.module)
              : // A list view names itself. With the rail folded, the four
              // lists share one layout, and this line is all that tells
              // Deals from Contacts.
              viewLabel(view.tab, labels);
  const mode = modeLine({ mode: ctx.mode, connection: ctx.connection, sync: ctx.sync });
  // CRM-X0: the mode part links an admin to the setup hub.
  // CRX-HELP: on the Deals board, "in the pipeline" and "weighted" carry a tip.
  const lineNode: ReactNode =
    boardOn && view.tab === "deals" && !isMobile ? (
      <>
        {`${totals.count} open ${inSentence(helpNameSet.deals.plural)} · ${compact(totals.amount, totals.currency)} in the pipeline`}
        <InfoTip label="In the pipeline" title="In the pipeline">
          <p>{termText("pipeline", helpNameSet)}</p>
          <p>The money is the sum of the open amounts, before any win chance.</p>
        </InfoTip>
        {` · ${compact(totals.weighted, totals.currency)} weighted`}
        <InfoTip label="Weighted" title="Weighted">
          <p>{termText("weighted", helpNameSet)}</p>
          <p>{termText("win-chance", helpNameSet)}</p>
        </InfoTip>
        {totals.others.length > 0 ? ` · ${plusLabel(totals.others, (o) => o.amount)}` : ""}
      </>
    ) : (
      viewLine
    );
  const subtitle = mode ? (
    <>
      <SetupLink isAdmin={ctx.isAdmin}>{mode}</SetupLink>
      {" · "}
      {lineNode}
    </>
  ) : (
    lineNode
  );

  /** A rail row, from the desktop column or the phone's drawer. */
  function chooseView(tab: CrmView["tab"]): void {
    // CRM-FORMS-UI: an editor with edits that are not saved asks first.
    if (view.tab === "forms" && tab !== view.tab && formsDirty()) return void setLeaveTab(tab);
    // A click on the view on screen adds no history entry (CRM-C1 review).
    // AH-6: on the dashboard, each row leaves it, also for the view the
    // address holds.
    const next = selectTab(view, tab);
    if (next !== view || showHome) go(next);
    if (isMobile) closeDrawer();
  }

  /** A settings section, from a child row of the rail (CRM-C1). */
  function chooseSection(section: SettingsSectionId): void {
    const next = selectSection(view, section);
    if (next !== view || showHome) go(next);
    if (isMobile) closeDrawer();
  }
  /** The child rows of the settings row: the sections this caller can open. */
  const railSettings: RailSettings = {
    sections: visibleSections(sectionCtx),
    active: !showHome && view.tab === "settings" ? settingsSection : null,
    onSelect: chooseSection,
    // CRM-Q32-3: the open count of an admin, on two rows. It hides at 0.
    questions: questions.gate === "on" ? railCount(questionsOpen) : null,
  };

  /**
   * AH-6: the Dashboard entry, first in the rail, while the Home is on. The
   * address changes through `pushView`, as each view of the rail does, and
   * this page shows the dashboard for that address.
   */
  const homeHref = homeView.href;
  const homeEntry =
    homeView.navEntry && homeHref
      ? {
          selected: showHome,
          onOpen: () => {
            if (!showHome) pushView(homeHref);
            if (isMobile) closeDrawer();
          },
        }
      : null;

  /** The whole rail, in the shell's drawer. The title and "More" both open it. */
  function openViews(): void {
    openDrawer(
      <nav aria-label="CRM views" className="p-2">
        <CrmRail
          tab={showHome ? null : view.tab}
          onSelect={chooseView}
          modules={railModules}
          settings={railSettings}
          labels={labels}
          overlays={overlays}
          states={coreStates}
          forms={formsRow}
          products={productsRow}
              salesMap={salesMapRead.on}
          home={homeEntry}
        />
      </nav>
    );
  }

  // CRM-U10: the CRM's tabs in the phone's bottom bar. The page owns the list
  // (mode, labels, rows the source turned off) and the shell draws it.
  const navBadge = questions.gate === "on" ? railCount(questionsOpen) : null;
  useEffect(() => {
    if (!isMobile) return;
    const detail = phoneNav(
      railEntries(modules, labels, overlays, coreStates),
      // AH-6: the dashboard is no tab of the bar. "More" holds it, in the drawer.
      { tab: showHome ? "home" : view.tab, module: view.module },
      navBadge,
      modules,
      coreStates
    );
    window.dispatchEvent(new CustomEvent("cc-crm-nav", { detail }));
  }, [isMobile, modules, labels, overlays, coreStates, view.tab, view.module, navBadge, showHome]);
  useEffect(
    () => () => {
      window.dispatchEvent(new CustomEvent("cc-crm-nav", { detail: null }));
    },
    []
  );
  // A tap on a tab. The handler reads the latest closures through a ref, so
  // the listener stays one for the life of the page.
  const tabTap = useRef<(id: string) => void>(() => {});
  tabTap.current = (id: string) => {
    const module = moduleOfTab(id);
    if (id === MORE_TAB) openViews();
    else if (module) railModules.onSelect(module);
    else chooseView(id as CrmView["tab"]);
  };
  useEffect(() => {
    const h = (e: Event) => {
      const id = readNavDetail((e as CustomEvent<unknown>).detail);
      if (id) tabTap.current(id);
    };
    window.addEventListener("cc-mobile-nav", h);
    return () => window.removeEventListener("cc-mobile-nav", h);
  }, []);

  // The app's verb sits next to its name, as Capture does in My Tasks. It is
  // the quick-create entry the old header held, at the bar's size.
  // In Mirror mode a record is made in Zoho. The verb stays, greyed out, and
  // says why (spec §3.3, CRM-U15).
  const actions = ownModule && !showHome ? (
    // CRX-1b: a module that the company made has its own New verb, as a deal list has.
    <Button
      variant="secondary"
      size="sm"
      icon="Plus"
      data-guide="crm.new"
      disabled={!mayCreate}
      title={mayCreate ? undefined : NEW_DISABLED_REASON}
      onClick={() => setMakingRecord(true)}
    >
      New
    </Button>
  ) :
    !showHome &&
    view.tab !== "settings" && view.tab !== "reports" && view.tab !== "module" && view.tab !== "forms" &&
    view.tab !== "products" && view.tab !== "sales-map" ? (
      <Button
        variant="secondary"
        size="sm"
        icon="Plus"
        data-guide="crm.new"
        disabled={!mayCreate}
        title={mayCreate ? undefined : NEW_DISABLED_REASON}
        onClick={() => setCreating(isEntity(view.tab) ? view.tab : "deals")}
      >
        New
      </Button>
    ) : null;

  const picker =
    view.tab === "deals" && showPicker(pipelines) && pipelines ? (
      <SelectButton
        label="Pipeline"
        value={pipelineId ?? ""}
        options={orderedPipelines(pipelines).map((p) => ({ value: p.id, label: p.name }))}
        defaultValue=""
        onChange={(id) => {
          remember(id);
          setRemembered(id);
          go(selectPipeline(view, id));
        }}
        widthClass="w-40"
      />
    ) : view.tab === "leads" && leadPipelines?.length ? (
      // CRM-M4b: one lead pipeline, the default list, or all leads.
      <SelectButton
        label="Lead pipeline"
        value={leadPipelineId ?? ""}
        options={leadPipelineOptions(leadPipelines)}
        defaultValue=""
        onChange={(id) => go(selectPipeline(view, id || null))}
        widthClass="w-40"
      />
    ) : null;

  // Since CRM-U8 the app bar keeps Refresh only. The layout switch, the
  // pipeline picker, the board toggles, Columns and Export are in row 1 of
  // the toolbar (`CrmViewBar`).
  const tools = (
    <Button
      variant="ghost"
      size="icon-sm"
      onClick={reload}
      aria-label="Refresh"
      title="Refresh"
    >
      <Icon name="RefreshCw" size={14} className={store.loading ? "animate-spin" : ""} />
    </Button>
  );

  return (
    // CRM-C2: the list, the reports and the status pill read the mode here.
    <CrmModeContext.Provider value={ctx.mode}>
    <div
      {...{ [CARD_PAGE_ATTR]: "" }}
      className="flex h-full w-full flex-col overflow-hidden bg-background"
      {...(DESIGN_REFRESH ? { "data-design-refresh": "crm" } : {})}
    >
      {/* ═══ The app's title bar (AGENTS.md rule 11, CRM-U1) ═══
          The rail toggle, the name and the scope, the New verb, then the
          tools at the right end. On a phone `AppTopBar` draws the compact
          bar by itself. There the title names the view on screen, and a tap
          opens the views in the shell's drawer, as the Email inbox does. */}
      <AppTopBar
        rail={{ open: railOpen, onToggle: toggleRail, noun: "the views" }}
        title={
          isMobile ? (
            <button
              type="button"
              onClick={openViews}
              className="inline-flex max-w-full items-center gap-1 align-middle tech-transition hover:opacity-80"
            >
              <span className="truncate">
                {showHome
                  ? dashboardName("CRM")
                  : view.tab === "module"
                    ? moduleLabel(modules, view.module)
                    : viewLabel(view.tab, labels)}
              </span>
              <Icon name="ChevronDown" size={14} className="shrink-0 text-muted-foreground" />
            </button>
          ) : (
            "CRM"
          )
        }
        subtitle={showHome ? (isMobile ? undefined : HOME_NAV_LABEL) : subtitle}
        actions={actions}
        tools={showHome ? undefined : tools}
      />

      <div className="flex min-h-0 flex-1 overflow-hidden" {...(DESIGN_REFRESH ? { "data-rf-crm-body": "" } : {})}>
        {/* The rail of views. It folds below `lg` and the toggle in the bar
            opens it (`useRailFold`, the My Tasks rule). A phone has no
            column: the views live in the drawer the title opens. */}
        {!isMobile && railOpen ? (
          <nav
            aria-label="CRM views"
            onFocus={() => {
              focusInRail.current = true;
            }}
            onBlur={(e) => {
              // A rail that folds gives no next target, so the mark stays.
              if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) {
                focusInRail.current = false;
              }
            }}
            className={`w-56 shrink-0 overflow-y-auto border-r border-border bg-card p-2 ${railClass(rail.settled)}`}
            {...(DESIGN_REFRESH ? { "data-rf-crm-rail": "" } : {})}
          >
            <CrmRail
              tab={showHome ? null : view.tab}
              onSelect={chooseView}
              modules={railModules}
              settings={railSettings}
              labels={labels}
              overlays={overlays}
              states={coreStates}
              forms={formsRow}
              products={productsRow}
              salesMap={salesMapRead.on}
              home={homeEntry}
            />
          </nav>
        ) : null}

        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {ctx.connectCard ? (
            // IN-9d: not a modal. A CRM row has a built-in app, so no next step.
            <ConnectResultCardView
              card={ctx.connectCard}
              onNext={() => undefined}
              onDismiss={ctx.onDismissConnectCard}
            />
          ) : null}
          {!showHome && <SetupStartPanel mode={ctx.mode} isAdmin={ctx.isAdmin} />}
          {ctx.mode === "mirror" && <MirrorNote />}
          {ctx.mode === "mirror" && mirrorStalled(ctx.connection) && (
            // CRM-X0: the banner leads to the setup hub, which offers the fix.
            <StalledBanner
              isAdmin={ctx.isAdmin}
              status={ctx.connection?.status ?? null}
              onOpenSetup={() => chooseSection("setup")}
            />
          )}
          {ctx.mode === "mirror" && ctx.sync?.state === "running" && (
            <ImportProgress status={ctx.sync} />
          )}
          {/* The two-row toolbar (CRM-U8). Row 1: which view. Row 2: what is
              filtered. It serves every list and board, and the module lists. */}
          {filterEntity && !landingPending && !showHome && (
            <>
              <CrmViewBar
                allLabel={`All ${viewLabel(filterEntity, labels).toLowerCase()}`}
                actions={viewActions}
                isAdmin={ctx.isAdmin}
                me={access.email}
                counts={viewCounts}
                // CRM-UI-4: a related list covers every pipeline, and a
                // board cannot filter by a relation. AH-5: so does a deal
                // filter of a Home link. Both come back when the member
                // removes the chip.
                picker={onlyList ? null : picker}
                layout={
                  !onlyList && hasBoard(view.tab)
                    ? {
                        mode: view.layout,
                        label: `${viewLabel(view.tab, labels)} layout`,
                        onPick: (next) => go(selectLayout(view, next)),
                        // CRX 11d: Map beside List and Board, for an org on `CRM_MAP_ORGS`.
                        map: mapFlag === true,
                      }
                    : mapFlag === true && isEntity(view.tab)
                      ? {
                          // Contacts, Companies, and a list that a relation filter holds: List and Map.
                          mode: view.layout,
                          label: `${viewLabel(view.tab, labels)} layout`,
                          onPick: (next) => go(selectLayout(view, next)),
                          board: false,
                          map: true,
                        }
                      : null
                }
                board={
                  dealBoard
                    ? {
                        showEmpty,
                        onToggleEmpty: () => {
                          const next = !showEmpty;
                          writeShowEmpty(memberScope, next);
                          setPickedEmpty({ scope: memberScope, show: next });
                        },
                        cardSort,
                        onPickCardSort: (next) => {
                          writeCardSort(memberScope, next);
                          setPickedSort({ scope: memberScope, sort: next });
                        },
                      }
                    : null
                }
                shape={boardOn ? boardShape : null}
                strip={boardOn && stripFlag}
                cardDefs={filterDefs}
                onColumns={
                  listEntity && columnChoices > 0 ? () => setChoosingColumns(true) : null
                }
                onExport={
                  // Task 4139: the board exports too. The file holds every record
                  // of the filter (the server reads them all), never a lane's page.
                  filterEntity
                    ? async (format) => {
                        // Fetched rather than navigated to (see lib/api.exportRecords).
                        // The endpoint REFUSES a filter wider than its row cap, naming
                        // the matched count, and a navigation would turn that refusal
                        // into a tab full of JSON instead of a sentence in the banner.
                        setExporting(true);
                        await store.exportList(filterEntity, loadView, format);
                        setExporting(false);
                      }
                    : null
                }
                exporting={exporting}
                onImport={
                  importFlag && isImportEntity(filterEntity)
                    ? () => {
                        setImportEntity(filterEntity);
                        go(selectSection(view, "import"));
                      }
                    : null
                }
              />
              {pageHelp && !listIsEmpty ? <ModuleHelpLine help={pageHelp} /> : null}
              <FilterBar
                entity={filterEntity}
                labels={labels}
                view={view}
                onChange={go}
                owners={owners}
                search={!boardOn || view.tab === "deals" || view.tab === "leads"}
                stages={boardOn ? [] : chips}
                fieldDefs={barDefs}
                extra={[
                  ...leadSourceFilters(filterEntity, valueGroups, view, filterDefs),
                  ...tagFilters(tags.on, tags.tags, view),
                ]}
                mirror={ctx.mode === "mirror"}
                removed={waitingForDefs ? [] : pruned.removed}
                unchecked={unchecked}
                count={boardOn || store.loading ? null : store.total}
              />
            </>
          )}

          {store.error && (
            // A refusal must surface: a control that silently no-ops reads as
            // broken, and a stale row after a 409 reads as success.
            <div className="flex shrink-0 items-start gap-2 border-b border-destructive/30 bg-destructive/10 px-4 py-2">
              <p className="flex-1 text-xs text-destructive">{store.error}</p>
              <Button variant="ghost" size="sm" icon="RefreshCw" onClick={reload}>
                Retry
              </Button>
              <Button
                variant="ghost"
                size="icon-xs"
                icon="X"
                onClick={() => store.setError(null)}
                aria-label="Dismiss"
              />
            </div>
          )}

          {hintShown && (
            // `log-call` with no record open (CRM-X2): the next step, in one
            // line. A record opened from this list takes the call.
            <div className="flex shrink-0 items-center gap-2 border-b border-border bg-muted/40 px-4 py-2">
              <Icon name="PhoneCall" size={14} className="shrink-0 text-muted-foreground" />
              <p className="flex-1 text-xs text-muted-foreground">{hintShown}</p>
              <Button
                variant="ghost"
                size="icon-xs"
                icon="X"
                onClick={() => setJobHint(null)}
                aria-label="Dismiss"
              />
            </div>
          )}

          {/* One boundary around the view. A throw ends on a sentence and a
              Reload button, and the rail stays. The key clears it when the
              member picks another view (CRM-Q3, spec section 18.6). */}
          {pageKindHelp ? <ModuleHelpLine help={pageKindHelp} /> : null}
          <CrmBoundary key={boundaryKey(withShownSection(view, sectionCtx), listPipelineId)}>
          {showHome ? (
            // AH-6: the CRM dashboard, in the canvas, beside the rail.
            <AppHomeCanvas>
              <CrmHome />
            </AppHomeCanvas>
          ) : landingPending ? (
            // CRM-Q17b item 3: the first screen is not known yet.
            <SkeletonRows className="p-4" />
          ) : slotSuggestion ? (
            // CRM-Q20-2 item 5: the list is empty, and Metorite knows where
            // its records are. The admin previews them first.
            <SlotSuggestionArea
              suggestion={slotSuggestion}
              listLabel={viewLabel(view.tab, labels)}
              labelOf={(slug) => viewLabel(slug, labels)}
            />
          ) : boardOn ? (
            <>
            {stripFlag && boardShape.shape.conversionStrip && !leadsWait && (
              <ConversionStrip
                entity={view.tab === "leads" ? "leads" : "deals"}
                dealPipelineId={stripDealPipeline(pipelineId, pipelines)}
                leadPipelineId={leadPipelineId}
                owner={view.owner ?? ""}
              />
            )}
            <KanbanBoard
              entity={view.tab === "leads" ? "leads" : "deals"}
              lanes={view.tab === "leads" ? leadLanes : dealLanes}
              hiddenEmpty={view.tab === "leads" ? 0 : store.lanes.length - dealLanes.length}
              loading={store.loading}
              // CRM-Q17b item 4: a board with no record says why.
              emptyNote={
                (view.tab === "leads" ? leadCount : dealCount) === 0
                  ? emptyLineOf(view.tab === "leads" ? "leads" : "deals")
                  : undefined
              }
              help={pageHelp && !isFiltered(view) ? pageHelp : undefined}
              onNew={mayCreate ? () => setCreating(view.tab === "leads" ? "leads" : "deals") : undefined}
              names={helpNameSet}
              readOnly={ctx.mode === "mirror"}
              // CRM-C2: the lane colour reads the mode, and the card of the
              // open record wears the cursor ring.
              mode={ctx.mode}
              cursorId={view.record?.id ?? null}
              onMove={
                view.tab === "leads"
                  ? (move, target) => void moveCard("leads", move, target)
                  : moveDeal
              }
              onOpen={(id) => {
                // `j` and `k` walk the cards of this lane (CRM-X4 item 5).
                const lanes = view.tab === "leads" ? leadLanes : dealLanes;
                const lane = lanes.find((l) => l.rows.some((row) => row.id === id));
                const param = view.tab === "leads" ? "lead" : "deal";
                openFrom({ param, lane: lane?.status.id ?? null }, openRecord(view, param, id));
              }}
              onMore={(id) => void store.loadLaneMore(id)}
              moreLane={store.moreLane}
              shape={boardShape}
              fieldDefs={filterDefs}
              failed={store.error !== null}
            />
            </>
          ) : view.tab === "module" && view.module ? (
            // A generic Zoho module (CRM-Q6b): the shared list, read only.
            <ModuleList
              module={view.module}
              label={moduleLabel(modules, view.module)}
              view={view}
              onChange={go}
              selectedId={view.moduleRecord?.id ?? null}
              otherCardOpen={Boolean(view.record)}
              onOpen={(id) => {
                openFrom(null, openModuleRecord(view, view.module!, id));
              }}
              reloadToken={moduleReload}
              actions={viewActions}
              isAdmin={ctx.isAdmin}
              me={access.email}
              onColumnsPicked={onColumnsPicked}
              counts={viewCounts}
              own={ownModule}
              onNew={ownModule && mayCreate ? () => setMakingRecord(true) : undefined}
              help={ownModule && pageHelp ? pageHelp : undefined}
            />
          ) : exploring && view.explore ? (
            <ExploreScreen
              view={view}
              choice={view.explore}
              onChange={go}
              owners={owners}
              mirror={ctx.mode === "mirror"}
              reloadToken={funnelReload}
              pipelines={pipelines}
              pipelinesLoading={pipelinesLoading}
              statuses={{ leads: store.leadStatuses, deals: store.dealStatuses }}
            />
          ) : view.tab === "reports" ? (
            <Reports
              reports={store.reports}
              loading={store.loading}
              pipelines={pipelines}
              pipelineId={reportPipeline}
              onPipeline={(id) => {
                setReportNotice(null);
                reportPick.current = true;
                go(selectPipeline(view, id));
              }}
              notice={reportNotice}
              stageTime={stageTimeFlag ? <StageTime pipelineId={reportPipeline} /> : null}
              funnelScreen={funnelFlag ? <FunnelScreen pipelines={pipelines} pipelineId={reportPipeline} reloadToken={funnelReload} flow={flowFlag} mirror={ctx.mode === "mirror"} saved={savedFunnelsFlag ? { id: view.funnelId ?? null, isAdmin: ctx.isAdmin, me: access.email || null, onOpen: (id) => go({ ...view, funnelId: id }) } : null} /> : null}
              leadReports={leadReportsFlag ? <LeadReports reloadToken={funnelReload} /> : null}
              targets={targetsFlag ? monthTargets : null}
              me={access.email || null}
              exploreEntry={
                exploreFlag ? (
                  <Button variant="secondary" size="sm" icon="ChartColumn" onClick={() => go(openExplore(view, EXPLORE_START))}>
                    Explore
                  </Button>
                ) : null
              }
            />
          ) : view.tab === "products" && productsRow ? (
            // CRX 10f-1 (task 6199): its own loads and writes, through `lib/prices.ts`.
            <ProductsScreen gst={quotesFlag} />
          ) : view.tab === "sales-map" && salesMapRead.on ? (
            // MAP-10 (task 7112): the same read and the same drawing as the Company map.
            <SalesStretch view={view.stretch ?? STRETCH_START} onView={(stretch) => replaceView(viewHref({ ...view, stretch }))} />
          ) : view.tab === "sales-map" ? (
            // The gateway did not say yet if it gives the map. With a "no" the tab goes.
            <SkeletonRows className="p-4" />
          ) : view.tab === "forms" ? (
            // CRM-FORMS-UI (task 4934): its own loads and writes, through `FormsApi`.
            <FormsSection
              gate={formsGate}
              landing={formsLanding}
              studio={formsStudio}
              banners={formsRetry}
              drafts={formsDraft}
              kit={formsKit}
              admin={ctx.isAdmin}
              memberEmail={access.email || null}
              canMakeModule={canMakeModule}
              view={view}
              reloadToken={formsReload}
              onNavigate={(next, replace) => (replace ? replaceView(viewHref(next)) : go(next))}
            />
          ) : view.tab === "settings" && settingsSection === "change-history" ? (
            // WS-CRM CRM-M1: an admin section of its own. `shownSection` sends
            // a member to the default, so only an admin reaches this card.
            <ChangeHistoryCard />
          ) : view.tab === "settings" && settingsSection === "value-groups" ? (
            // CRX 2b: an admin section of its own, as the Change history is.
            <ValueGroupsCard />
          ) : view.tab === "settings" && settingsSection === "tags" ? (
            // CRX 6e: an admin section of its own, as the value groups are.
            <TagsCard />
          ) : view.tab === "settings" && settingsSection === "quote-templates" ? (
            // CRX 10j-5: an admin section of its own, as the tags are.
            <QuoteTemplatesCard mirror={ctx.mode === "mirror"} />
          ) : view.tab === "settings" && settingsSection === "lead-assign" ? (
            // CRX 10b: an admin section of its own, as the tags are.
            <LeadAssignCard />
          ) : view.tab === "settings" && settingsSection === "import" ? (
            // CRX 6a: an admin section of its own, as the value groups are.
            <ImportCard startWith={importEntity} />
          ) : view.tab === "settings" && settingsSection === "targets" ? (
            // CRX 9c: an admin section of its own, as the value groups are.
            <TargetsCard />
          ) : view.tab === "settings" && settingsSection === "duplicates" ? (
            // CRX 6b: an admin section of its own, as the import is.
            <DuplicatesCard
              onOpen={(entity, id) => {
                const param = SHEET_PARAMS.find((p) => SHEET_ENTITY[p] === entity);
                if (param) go(openRecord(view, param, id));
              }}
            />
          ) : view.tab === "settings" && settingsSection === "recycle-bin" ? (
            // CRX 6d: an admin section of its own, as the import is.
            <RecycleBinCard
              onOpen={(back) => {
                const param = SHEET_PARAMS.find((p) => SHEET_ENTITY[p] === back.entity);
                if (param) go(openRecord(view, param, back.record_id));
              }}
            />
          ) : view.tab === "settings" ? (
            <PipelineSettings
              section={settingsSection}
              memberScope={memberScope}
              setup={
                // CRM-X0: the one setup hub. It holds the connection too.
                ctx.isAdmin ? (
                  <SetupHubSection
                    mode={ctx.mode}
                    connection={ctx.connection}
                    sync={ctx.sync}
                    syncing={ctx.syncing}
                    connecting={ctx.connecting}
                    onSyncNow={ctx.onSyncNow}
                    onConnect={ctx.onConnect}
                    onDisconnect={ctx.onDisconnect}
                  />
                ) : undefined
              }
              access={ctx.isAdmin ? <AccessSection /> : undefined}
              questions={questions.gate === "on" ? <OpenQuestionsCard /> : undefined}
              rules={rules.gate === "on" ? <BusinessRulesCard /> : undefined}
              pipelines={pipelines}
              leadPipelines={leadPipelines}
              pipelineId={pipelineId}
              showAdminCards={ctx.isAdmin}
              pipelineCreate={ctx.isAdmin && pipelineCreate}
              stageEditor={
                // CRM-M3c: an admin of a Native org on the flag.
                ctx.isAdmin && stageEdit && pipelines
                  ? (action) => (
                      <PipelineStages
                        pipelines={pipelines}
                        pipelineId={pipelineId}
                        statuses={store.dealStatuses}
                        saving={store.saving}
                        action={action}
                      />
                    )
                  : undefined
              }
              dealStatuses={store.dealStatuses}
              leadStatuses={store.leadStatuses}
              lostReasons={store.lostReasons}
              vocabularyState={store.vocabularyState}
              vocabularyError={store.vocabularyError}
              onRetryVocabulary={() => void store.loadVocabulary()}
              saving={store.saving}
              readOnly={ctx.mode === "mirror"}
              studioAdmin={studioAdmin}
              onSaveStatus={store.saveStatus}
              onRemoveStatus={store.removeStatus}
              onSaveLostReason={store.saveLostReason}
              onRemoveLostReason={store.removeLostReason}
            />
          ) : (
            // `listEntity` is non-null here by construction — the branches
            // above are the only views that are not a list — but it is read
            // through the guard rather than cast, because the cast is what made
            // `?tab=settings` render a list of nothing on the way in.
            listEntity && (
              <>
              {anyPicked && (
                <BulkBar
                  entity={listEntity}
                  picked={picked}
                  total={store.total}
                  filtered={isFiltered(view)}
                  onAll={() => setPicked({ all: true, ids: [] })}
                  onClear={() => setPicked(NO_PICK)}
                  tags={(tags.tags ?? []).length > 0}
                  onEdit={(what) => setBulkEdit({ on: bulkOn, what })}
                />
              )}
              {anyPicked && bulkEdit && (
                <BulkDialog
                  entity={listEntity}
                  what={bulkEdit}
                  picked={picked}
                  total={store.total}
                  query={bulkQuery}
                  filters={filterWords(
                    view,
                    filterFields(listEntity, [
                      ...leadSourceFilters(listEntity, valueGroups, view, filterDefs),
                      ...tagFilters(tags.on, tags.tags, view),
                      ...customFilters(columnLayout?.studio === true ? columnLayout.fields : barDefs, true),
                    ]),
                    { statuses: statusesFor(listEntity), owners },
                  )}
                  owners={owners}
                  onClose={(changed) => {
                    setBulkEdit(null);
                    if (changed) setPicked(NO_PICK);
                  }}
                  onChanged={reload}
                />
              )}
              {view.layout === "map" ? (
                // CRX 11d: the map of the same filtered list. The ticks and the bulk bar above
                // are the ones of the list, so "Select in view" uses the bulk edit of 6c.
                mapFlag === null ? (
                  <SkeletonRows className="p-4" />
                ) : (
                  <MapLayout
                    key={mapJump.key}
                    entity={listEntity}
                    filters={bulkQuery}
                    filtered={isFiltered(view)}
                    view={view.mapView ?? null}
                    onView={(next) => replaceView(viewHref({ ...view, mapView: next }))}
                    io={mapIo}
                    stage={mapStage}
                    reload={mapReload}
                    onClearFilters={() => go(clearFilters(view))}
                    onOpen={(id) => {
                      openFrom({ param: PARAM_FOR[listEntity], lane: null }, openRecord(view, PARAM_FOR[listEntity], id));
                    }}
                    onSelect={bulkFlag ? (ids) => setPicked({ all: false, ids }) : undefined}
                    selectedIds={bulkFlag && !picked.all ? picked.ids : undefined}
                    onLogCall={(id) => {
                      // The call-log job of the record page: its Timeline opens on Call (CRX 11d-b).
                      // A push, as "Open record" does, so Back returns to the map.
                      const next = selectRecordTab(openRecord(view, PARAM_FOR[listEntity], id), "timeline");
                      if (openFrom({ param: PARAM_FOR[listEntity], lane: null }, next))
                        setCallAsk((ask) => ({ n: (ask?.n ?? 0) + 1, id }));
                    }}
                    mobile={isMobile}
                    // CRX 11f: a region opens its list, with the filters of the map and its place.
                    onRegion={(filter) =>
                      go({ ...selectLayout(view, "list"), place: { ...(view.place?.none ? {} : view.place), ...filter } })
                    }
                  />
                )
              ) : (
              <RecordList
                pick={
                  bulkFlag
                    ? {
                        has: (id) => isPicked(picked, id),
                        onToggle: (id) => setPicked(togglePick(picked, id, store.rows.map((r) => String(r.id)))),
                        onAll: (on) => setPicked(pickScreen(on, store.rows.map((r) => String(r.id)))),
                      }
                    : undefined
                }
                entity={listEntity}
                leadPipelines={listEntity === "leads" && !leadPipelineId ? leadPipelines : null}
                fieldDefs={listFieldDefs}
                columnKeys={activeSaved ? viewActions.columns : undefined}
                onColumnsChange={onColumnsPicked}
                chooserOpen={choosingColumns}
                onChooserClose={() => setChoosingColumns(false)}
                rows={store.rows}
                total={store.total}
                rankedCap={store.rankedCap}
                loading={store.loading}
                statuses={statusesFor(listEntity)}
                onLoadMore={() => void store.loadMore()}
                loadingMore={store.loadingMore}
                hasMore={store.hasMore}
                // CRM-Q17b item 4 (and CRM-Q20-2 item 5): an empty list says
                // why. "Nothing matches this view." is for a filter only.
                emptyNote={emptyLineOf(listEntity)}
                help={pageHelp ?? undefined}
                filtered={isFiltered(view)}
                onClearFilters={() => go(clearFilters(view))}
                onNew={mayCreate ? () => setCreating(listEntity) : undefined}
                sort={view.sort}
                direction={view.dir}
                onSort={(key) => go(applySort(view, key))}
                selectedId={view.record?.id ?? null}
                otherCardOpen={Boolean(view.moduleRecord)}
                onOpen={(id) => {
                  // `j` and `k` walk the rows of this list (CRM-X4 item 5).
                  openFrom({ param: PARAM_FOR[listEntity], lane: null }, openRecord(view, PARAM_FOR[listEntity], id));
                }}
              />
              )}
              </>
            )
          )}
          </CrmBoundary>
        </main>

        {/* The record card (ORC-1, D181): one mount, here in the row. At the
            side stop it is a column beside `<main>`. At the full stop and on
            a phone it stands over the page, and it keeps its state. At the
            side stop it opens and closes with the one side-panel motion
            (task 7). */}
        <SidePanelMotion>
        {view.record && (
          <RecordSheet
            entity={view.record.entity}
            id={view.record.id}
            labels={labels}
            record={shownRecord}
            statuses={statusesFor(view.record.entity)}
            places={recordPlaces}
            pipelineName={
              view.record.entity === "leads" && shownRecord
                ? leadPipelineName(shownRecord, leadPipelines)
                : null
            }
            journey={journeyFlag}
            tags={
              tags.on ? (
                <RecordTags
                  key={`tags:${view.record.id}`}
                  entity={view.record.entity}
                  id={view.record.id}
                  all={tags.tags ?? []}
                  onChanged={() => TAG in view.custom && reload()}
                />
              ) : null
            }
            tasks={taskLinksFlag}
            quotes={quotesFlag}
            // CRX 11e: `null` (the mode read runs) draws no map yet.
            map={mapFlag === true}
            onNearby={() => setMapJump((was) => ({ ...was, pending: true }))}
            timeline={store.timeline}
            dealContacts={store.dealContacts}
            saving={store.saving}
            onClose={() => {
              // The convert and move dialogs open OVER the sheet, and each one
              // is its own `Modal`. Both hear one Escape, so the sheet keeps
              // still while a dialog above it is up: that key, or a click on
              // that dialog, closes the dialog and not the record.
              if (converting || pendingMove || deleting) return;
              // CRX 10g-2: unsaved lines of a quote ask first, and a no changes nothing here.
              const next = closeRecord(view);
              if (!mayLeaveQuote(viewHref(next))) return;
              setCameFrom(null);
              setCallAsk(null);
              go(next);
            }}
            tab={view.recordTab ?? "overview"}
            // A tab replaces the URL, so Back still closes the sheet.
            onTab={(tab) =>
              replaceView(viewHref(selectRecordTab(view, tab)))
            }
            // No step while a dialog is open over the sheet.
            order={converting || pendingMove || deleting ? null : recordOrder()}
            // The step replaces the URL too: Back closes the sheet, and does not
            // walk back through every record the keys passed.
            onStep={(id) =>
              replaceView(viewHref(openRecord(view, view.record!.param, id)))
            }
            onDelete={
              recycleFlag
                ? (title) => setDeleting({ entity: view.record!.entity, id: view.record!.id, title })
                : undefined
            }
            onPatch={(body) =>
              store.patchRecord(view.record!.entity, view.record!.id, body)
            }
            onMoveStatus={(statusId) => {
              const entity = view.record!.entity;
              const id = view.record!.id;
              const target = statusesFor(entity).find((s) => s.id === statusId);
              if (!target) return;
              if (entity !== "deals" && entity !== "leads") {
                store.patchRecord(entity, id, { status_id: statusId });
                return;
              }
              // One save with no blank between (CRM record race, task 6070).
              // `moveCard` reloads the record, which unmounts the sheet and
              // loses a half-typed note, so the record page asks first for a
              // lost reason or a required field, and then sends ONE `patchRecord`.
              const now = (shownRecord ?? {}) as Record<string, unknown>;
              const needsReason = needsLostReason(now as { lost_reason_id?: string | null }, target);
              // CRX 9d: the needs of the stage, on `CRM_STAGE_RULES_ORGS`.
              const needs = stageRulesFlag
                ? stageNeeds(now, target, entity === "deals" ? "deal" : "lead", ruleDefsOf(entity))
                : null;
              const missing = !needs && entity === "deals" ? missingRequiredFields(now as unknown as Deal, target) : [];
              if (needsReason || missing.length > 0 || (needs?.length ?? 0) > 0) {
                store.loadDirectories();
                setPendingMove({
                  entity,
                  move: {
                    dealId: id,
                    fromStatusId: (shownRecord?.status_id as string) ?? null,
                    toStatusId: statusId,
                  },
                  status: target,
                  needsReason,
                  missing,
                  fromRecord: true,
                  needs: needs ?? undefined,
                });
                return;
              }
              void saveStage(entity, id, { status_id: statusId });
            }}
            onLog={(body) =>
              store.logActivity(view.record!.entity, view.record!.id, body)
            }
            onToggleTask={(activityId, completed) =>
              store.toggleTask(
                activityId,
                completed,
                view.record!.entity,
                view.record!.id
              )
            }
            onConvert={() => {
              store.loadDirectories();
              setConverting(shownRecord as unknown as Lead);
            }}
            onSetPrimary={(contactId) =>
              store.setPrimaryContact(view.record!.id, contactId)
            }
            onDetach={(contactId) =>
              store.detachContact(view.record!.id, contactId)
            }
            onOpenContact={(contactId) => openAlone(openRecord(view, "contact", contactId))}
            related={store.related}
            // `log-call` asked for THIS record. Another record opens on Note.
            callRequest={callAsk && callAsk.id === view.record.id ? callAsk.n : 0}
            onRetryRelated={() => void store.loadRelated(view.record!.entity, view.record!.id)}
            onOpenRelated={(entity, id) => openAlone(openRecord(view, PARAM_FOR[entity], id))}
            // "View all" (CRM-UI-4): a new history entry, so Back reopens the record.
            onViewAll={openAlone}
          />
        )}
        </SidePanelMotion>

        <SidePanelMotion>
        {view.moduleRecord && (
          // A generic record (CRM-Q6b), on the same record page shell.
          <ModuleRecordSheet
            module={view.moduleRecord.module}
            id={view.moduleRecord.id}
            tab={view.recordTab ?? "overview"}
            // A tab replaces the URL, so Back still closes the sheet (#914 idiom).
            onTab={(tab) => replaceView(viewHref(selectRecordTab(view, tab)))}
            onClose={() => go(closeRecord(view))}
            onOpenLink={openLink}
            onSaved={() => setModuleReload((n) => n + 1)}
            own={isOwn(modules, view.moduleRecord.module)}
          />
        )}
        </SidePanelMotion>
      </div>

      <ShellJob
        id="new-lead"
        onOpen={() => {
          // Mirror mode: Zoho owns the leads, so the form cannot open.
          if (mayCreate) setCreating("leads");
          else toast.show({ key: "crm-new-lead", variant: "error", title: NEW_LEAD_MIRROR });
        }}
      />
      {/* The other three CRM jobs (CRM-X2, spec section 19.6). Each opens a
          form or a list, and none saves. */}
      <ShellJob
        id="new-deal"
        onOpen={() => {
          // Mirror mode: Zoho owns the deals, so the form cannot open.
          if (mayCreate) setCreating("deals");
          else toast.show({ key: "crm-new-deal", variant: "error", title: NEW_DEAL_MIRROR });
        }}
      />
      {/* A call is Metorite-only data, so `log-call` works in Mirror mode too. */}
      <ShellJob id="log-call" onOpen={() => runJob(logCallPlan(viewBeforeJob.current))} />
      <ShellJob id="find-record" onOpen={() => runJob(findRecordPlan(viewBeforeJob.current))} />

      {creating && (
        <QuickCreateModal
          entity={creating}
          saving={store.saving}
          refusal={store.refusal}
          leadPipelines={leadPipelines}
          leadPipelineId={leadPipelineId}
          onClose={() => setCreating(null)}
          onCreate={async (body) => {
            const entity = creating;
            // A new deal joins the pipeline on screen (CRM-M3). None: the default one.
            const id = await store.createRecord(
              entity,
              entity === "deals" && pipelineId ? { ...body, pipeline_id: pipelineId } : body,
            );
            // The 422 rule (CRM-C4b): a refused save keeps the form open, with
            // the typed values and the message beside its field.
            if (!id) return;
            setCreating(null);
            openAlone(openRecord(view, PARAM_FOR[entity], id));
          }}
        />
      )}

      {/* CRX-1b (task 2734): the modules that the company makes. */}
      {canMakeModule && (
        <NewModuleDialog
          open={makingModule}
          saving={moduleSaving}
          onClose={() => setMakingModule(false)}
          onCreate={async (body) => {
            setModuleSaving(true);
            try {
              const made = await api.createModule(body);
              setMakingModule(false);
              go(selectModule(view, made.api_name));
              return null;
            } catch (err) {
              const refusal =
                err instanceof api.CrmError
                  ? { message: err.message, field: err.field ?? null }
                  : { message: api.TRY_AGAIN, field: null };
              return refusal;
            } finally {
              setModuleSaving(false);
            }
          }}
        />
      )}
      {ownModule && view.module && (
        <NewModuleRecordDialog
          open={makingRecord}
          noun={moduleLabel(modules, view.module)}
          defs={ownDefs.data ?? null}
          loadFailed={ownDefs.error !== null && ownDefs.error !== undefined}
          onRetry={ownDefs.refresh}
          owners={owners}
          me={access.email}
          saving={moduleSaving}
          onClose={() => setMakingRecord(false)}
          onCreate={async (body) => {
            const target = view.module!;
            setModuleSaving(true);
            try {
              const made = await api.createModuleRecord(target, body);
              setMakingRecord(false);
              setModuleReload((n) => n + 1);
              openAlone(openModuleRecord(view, target, made.record.id));
              return null;
            } catch (err) {
              return err instanceof api.CrmError
                ? { message: err.message, field: err.field ?? null }
                : { message: api.TRY_AGAIN, field: null };
            } finally {
              setModuleSaving(false);
            }
          }}
        />
      )}

      {converting && (
        <ConvertModal
          dealPipeline={convertsTo.name}
          lead={converting}
          contacts={store.contacts}
          organizations={store.organizations}
          saving={store.saving}
          onClose={() => setConverting(null)}
          onConvert={convert}
        />
      )}

      {/* CRX 6d: the delete of the open record, with its Undo. */}
      <DeleteRecord
        ask={deleting}
        onCancel={() => setDeleting(null)}
        onDeleted={() => {
          // The deal is gone, so its unsaved quote cannot be saved any more.
          releaseQuote();
          setDeleting(null);
          setCameFrom(null);
          setCallAsk(null);
          go(closeRecord(view));
        }}
        onChanged={reload}
      />

      {pendingMove && (
        <MoveModal
          statusName={pendingMove.status.name}
          needsReason={pendingMove.needsReason}
          missing={pendingMove.missing}
          reasons={store.lostReasons}
          organizations={store.organizations}
          saving={store.saving}
          needs={pendingMove.needs}
          noun={pendingMove.entity === "leads" ? "lead" : "deal"}
          error={pendingMove.error ?? null}
          onCancel={() => setPendingMove(null)}
          onConfirm={async (payload) => {
            if (pendingMove.needs) {
              await confirmNeeds(pendingMove, payload);
              return;
            }
            const { move } = pendingMove;
            setPendingMove(null);
            // The reason and the required fields travel WITH the move — one
            // PATCH that either lands or does not, rather than two that can
            // half-apply, where the half that lands is the one that moved the
            // deal.
            if (pendingMove.fromRecord) {
              await saveStage(pendingMove.entity, move.dealId, { status_id: move.toStatusId, ...payload });
              return;
            }
            if (pendingMove.entity === "leads") await store.moveLead(move, payload);
            else await store.moveDeal(move, payload);
            if (view.record) void store.refreshRecord(view.record.entity, view.record.id);
          }}
        />
      )}
      {/* CRM-FORMS-UI: a rail click while the form editor holds edits that are not saved. */}
      <ConfirmDialog
        open={leaveTab !== null}
        title="Leave without saving?"
        body="You have changes that are not saved. If you leave now, you lose them."
        confirmLabel="Leave"
        cancelLabel="Keep editing"
        icon="LogOut"
        onConfirm={() => {
          const to = leaveTab;
          setLeaveTab(null);
          setFormsDirty(false);
          if (to) chooseView(to);
        }}
        onCancel={() => setLeaveTab(null)}
      />
    </div>
    </CrmModeContext.Provider>
  );
}

/**
 * The gate (WS-53 CRM-U5, CRM-Z7). It reads the mode and the connection,
 * shows the first-open cards when no mode exists, handles the return from
 * Zoho, and hands the pipeline its context. The pipeline loads nothing until
 * the gate says "ready".
 */
function CrmGate(): ReactNode {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const toast = useToast();
  const { access, loading: accessLoading } = useAccess();
  const isAdmin = hasCapability(access, ADMIN_CAPABILITY);

  const { phase, mode, connection, readFailed } = useCrmMode(isAdmin, accessLoading);
  const [watchToken, setWatchToken] = useState(0);
  const sync = useSyncStatus(connection !== null && mode === "mirror", watchToken);
  const [busy, setBusy] = useState<"native" | "zoho" | null>(null);
  const [syncing, setSyncing] = useState(false);
  // IN-9d: the result card of a good Zoho return. Null with the flag off.
  const [connectCard, setConnectCard] = useState<ResultCard | null>(null);

  // A mirror-guard refusal (409 mirrored_record) is a toast, not a banner.
  useEffect(() => {
    setRefusalSink((text) =>
      toast.show({ key: "crm-mirror-refusal", variant: "error", title: text }),
    );
    return () => setRefusalSink(null);
  }, [toast]);

  // The return from Zoho: say how it went, clear the parameter, re-read.
  const search = searchParams.toString();
  const handled = useRef("");
  useEffect(() => {
    const notice = returnNotice(search);
    if (!notice) {
      handled.current = "";
      return;
    }
    if (handled.current === search) return;
    handled.current = search;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setConnectCard(zohoResultCard(notice));
    if (notice.kind === "connected") {
      toast.show({ key: "crm-connect-return", variant: "success", title: "Zoho CRM connected" });
      // The effect follows the URL, an external system, and starts a watch.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setWatchToken((n) => n + 1);
    } else {
      toast.show({ key: "crm-connect-return", variant: "error", title: notice.message });
    }
    invalidateCrmMode();
    // CRM-X0: another Zoho account opens the setup hub (`returnTarget`).
    const rest = returnTarget(search);
    replaceView(rest ? `${pathname}?${rest}` : pathname);
  }, [search, pathname, toast]);

  async function connectZoho() {
    setBusy("zoho");
    try {
      const { url } = await api.startZohoConnect();
      window.location.assign(url);
    } catch (err) {
      const e = err instanceof CrmError ? err : null;
      toast.show({
        key: "crm-connect-return",
        variant: "error",
        title: startFailureMessage(e?.status ?? 0, e?.code),
      });
      setBusy(null);
    }
  }

  async function chooseNative() {
    setBusy("native");
    try {
      await api.chooseNativeMode();
    } catch (err) {
      // A 409 means the mode changed meanwhile. The re-read shows the truth.
      toast.show({
        key: "crm-mode",
        variant: "error",
        title: err instanceof CrmError ? err.message : "The CRM did not start. Try again.",
      });
    } finally {
      setBusy(null);
      invalidateCrmMode();
    }
  }

  async function syncNow() {
    setSyncing(true);
    try {
      await api.syncZohoNow();
      toast.show({ key: "crm-sync", variant: "success", title: "Sync started" });
      setWatchToken((n) => n + 1);
    } catch (err) {
      const e = err instanceof CrmError ? err : null;
      toast.show({
        key: "crm-sync",
        variant: "error",
        title: syncFailureMessage(e?.status ?? 0, e?.code),
      });
    } finally {
      setSyncing(false);
      invalidateCrmMode();
    }
  }

  async function disconnect() {
    try {
      await api.disconnectCrm();
      toast.show({ key: "crm-sync", variant: "success", title: "Zoho disconnected" });
    } catch (err) {
      toast.show({
        key: "crm-sync",
        variant: "error",
        title: err instanceof CrmError ? err.message : "Zoho did not disconnect. Try again.",
      });
    } finally {
      invalidateCrmMode();
    }
  }

  if (phase !== "ready") {
    // The CRM jobs land here too, and they must say why nothing opens.
    const refusal = refusalOf(phase);
    return (
      <>
        {refusal &&
          // Every CRM job lands here too, and each must say why nothing opens.
          CRM_JOB_IDS.map((id) => (
            <ShellJob
              key={id}
              id={id}
              onOpen={() => toast.show({ key: `crm-${id}`, variant: "error", title: refusal })}
            />
          ))}
        <FirstOpen
          phase={phase}
          busy={busy}
          onNative={chooseNative}
          onConnectZoho={connectZoho}
        />
      </>
    );
  }

  return (
    <CrmPageInner
      ctx={{
        mode,
        connection,
        sync,
        isAdmin,
        modeReadFailed: readFailed,
        connecting: busy === "zoho",
        syncing,
        onConnect: connectZoho,
        onSyncNow: syncNow,
        onDisconnect: disconnect,
        connectCard,
        onDismissConnectCard: () => setConnectCard(null),
      }}
    />
  );
}

export default function CrmPage() {
  return (
    <Suspense fallback={null}>
      <CrmGate />
    </Suspense>
  );
}
