// ── The URL is the view state ─────────────────────────────────────────────
//
// v1 has no saved-views table (specs/crm_app.md §1 non-goals): view state
// lives in the URL and canned views are code. The record sheet follows the
// same rule — `?deal=<id>` opens it OVER the list rather than navigating to
// `/crm/deals/<id>`, so Back closes the sheet instead of leaving the app and
// a link to a record carries the list the reader was looking at.
//
// All of it is parse/serialize over URLSearchParams, so it is pure and the
// deep-link behaviour is testable without a browser.

import { STRETCH_START, parseStretch, writeStretch, type StretchView } from "../../company-map/lib/stretchUrl";
import { hasPlaceFilter, parsePlaceFilter, placeQuery, type PlaceFilter } from "./places";
import { parseExplore, writeExplore, type ExploreChoice } from "./exploreUrl";
import { isSettingsSection, type SettingsSectionId } from "./settingsSections";
import { ENTITIES, type EntitySlug } from "./types";

/**
 * A provider module API name (WS-53 CRM-Q6b), for `?module=` and `?mrec=`.
 * The gateway checks the name against the profile too. It lives here, and not
 * in `modules.ts`, because `modules.ts` imports `filters.ts`, which imports
 * this file. An import back would close a cycle (fence: `crmQ6b.test.ts`).
 */
export const MODULE_NAME = /^[A-Za-z][A-Za-z0-9_]{0,99}$/;

export function isModuleName(value: string | null | undefined): value is string {
  return typeof value === "string" && MODULE_NAME.test(value);
}

/** The four sheet parameters, in the order a conflict resolves. */
export const SHEET_PARAMS = ["deal", "lead", "contact", "organization"] as const;
export type SheetParam = (typeof SHEET_PARAMS)[number];

/** `?deal=` → the `deals` collection its record belongs to. */
export const SHEET_ENTITY: Record<SheetParam, EntitySlug> = {
  deal: "deals",
  lead: "leads",
  contact: "contacts",
  organization: "organizations",
};

export type OpenRecord = { param: SheetParam; entity: EntitySlug; id: string };

/**
 * The four tabs of the record page (WS-53 CRM-X4, `crm_platform.md` section
 * 19.8). `?rtab=` holds the tab, so a link opens a record on its Timeline.
 */
export const RECORD_TABS = ["overview", "timeline", "related", "fields"] as const;
export type RecordTab = (typeof RECORD_TABS)[number];

/** `?rtab=`. An unknown value opens Overview. */
export function parseRecordTab(value: string | null): RecordTab {
  return (RECORD_TABS as readonly string[]).includes(value ?? "") ? (value as RecordTab) : "overview";
}

/** The tabs a record has. A lead has no Related tab. */
export function recordTabsFor(entity: EntitySlug): RecordTab[] {
  return entity === "leads" ? RECORD_TABS.filter((tab) => tab !== "related") : [...RECORD_TABS];
}

/** The tab the page draws: the one asked for, or Overview when the record has no such tab. */
export function shownRecordTab(entity: EntitySlug, tab: RecordTab): RecordTab {
  return recordTabsFor(entity).includes(tab) ? tab : "overview";
}

/**
 * The two tabs that are not a collection.
 *
 * `settings` is CRM settings (WS-26f f2, CRM-Q3) and `reports` is the forecast
 * and funnel surface (WS-26g). Both are deliberately part of the SAME grammar
 * rather than routes of their own: each is one more thing this page can be
 * showing, and giving them routes would mean the record sheet (which is URL
 * state) could not stay open across them. `?tab=reports&deal=<id>` is a
 * legitimate link.
 *
 * `module` is the list of one generic Zoho module (WS-53 CRM-Q6b). `?module=`
 * names it, and a `module` tab with no valid name opens Deals.
 *
 * `forms` is the lead capture forms (CRM-FORMS-UI, task 4934). `?form=` names
 * one form (`new` makes one), and `?ftab=` picks its tab. The tab shows only
 * for a Native org with `CRM_FORMS_ORGS` on, and `lib/forms/formsFlag.ts` owns
 * that rule.
 *
 * `products` is the prices of the catalog products (CRX 10f-1, task 6199). The tab
 * shows while `prices` of `GET /crm/mode` is true (`usePricesFlag`).
 *
 * `sales-map` is the Sales stretch of the Company map (MAP-10, task 7112). The
 * tab shows while `company_map` of `GET /crm/mode` is true. `?split=`, `?mine=`,
 * `?stage=` and `?leak=` hold what it shows (`company-map/lib/stretchUrl.ts`).
 *
 * The old `board` tab is gone (CRM-Q3, spec section 18.4). The board is the
 * `board` LAYOUT of the Deals view, and `LEGACY_TABS` keeps the old links alive.
 *
 * ⚠️ Adding one here is not the whole job: `page.tsx`'s branch chain and the
 * load effect both have to learn it, or the tab parses, the row highlights
 * and the screen keeps showing whatever was there.
 */
export const NON_ENTITY_TABS = ["settings", "reports", "module", "forms", "products", "sales-map"] as const;
export type NonEntityTab = (typeof NON_ENTITY_TABS)[number];

/**
 * The tabs inside the editor of one form (`?ftab=`). `embed` is the Share tab: the key stays, so old links work.
 * `answers` is the Answers step of WF-3a. With `CRM_FORM_STUDIO_ORGS` off, the editor draws it as Edit. With it on,
 * Edit is Design and `embed` is Publish.
 */
export const FORM_TABS = ["edit", "answers", "embed", "results"] as const;
export type FormTab = (typeof FORM_TABS)[number];

/** `?ftab=`. An unknown value opens Edit. */
export function parseFormTab(value: string | null): FormTab {
  return (FORM_TABS as readonly string[]).includes(value ?? "") ? (value as FormTab) : "edit";
}

/** The range of dates of the Results tab (`?fdays=`, task 6103). Only a range that is not "all" is in the link. */
export const FORM_RANGES = ["all", "7", "30", "90"] as const;
export type FormRange = (typeof FORM_RANGES)[number];

/** A form that is not saved has no Share and no Results, so `?ftab=embed` and `?ftab=results` open Edit on it. */
function parseNewTab(form: string | null, value: string | null): FormTab {
  const tab = parseFormTab(value);
  return form === "new" && (tab === "results" || tab === "embed") ? "edit" : tab;
}

/** The id that `?form=` uses for a form that is not saved yet. */
export const NEW_FORM = "new";

/**
 * How a view draws its records. Leads and Deals have a board. The four lists of records have a
 * map (CRX 11d, `crm_complete.md` §18.1 rule 1), for an org on `CRM_MAP_ORGS`.
 */
export type CrmLayout = "list" | "board" | "map";

/** The view of the map in the address: `?mv=12.9716,77.5946,9.5` (CRX 11d). Rounded as `MapView` echoes. */
export const MAP_VIEW_PARAM = "mv";
/** The deepest zoom of the map part (`MapView`). */
export const MAP_MAX_ZOOM = 18;
export type MapViewValue = { lat: number; lng: number; zoom: number };

/** `lat,lng,zoom`, or null for a value that is not a view on the earth. */
export function parseMapView(raw: string | null): MapViewValue | null {
  if (!raw) return null;
  const parts = raw.split(",").map((p) => (p.trim() === "" ? Number.NaN : Number(p)));
  if (parts.length !== 3 || !parts.every(Number.isFinite)) return null;
  const [lat, lng, zoom] = parts;
  if (Math.abs(lat) > 90 || Math.abs(lng) > 180 || zoom < 0 || zoom > 22) return null;
  // The map part stops at MAP_MAX_ZOOM, so a link past it opens at its last zoom.
  return { lat, lng, zoom: Math.min(zoom, MAP_MAX_ZOOM) };
}

/** The view as the address writes it: 4 decimals of a degree and 2 of a zoom. */
export function formatMapView(view: MapViewValue): string {
  const round = (n: number, d: number) => String(Math.round(n * 10 ** d) / 10 ** d);
  return `${round(view.lat, 4)},${round(view.lng, 4)},${round(view.zoom, 2)}`;
}

/** The views that have a board. Leads columns are the Lead Status values. */
export const BOARD_TABS = ["deals", "leads"] as const;

/** What a tab draws when the URL does not say. Deals opens as a board. */
export function defaultLayout(tab: CrmView["tab"]): CrmLayout {
  return tab === "deals" ? "board" : "list";
}

/** Old `?tab=` values and where they now open (CRM-Q3). */
const LEGACY_TABS: Record<string, { tab: CrmView["tab"]; layout?: CrmLayout }> = {
  board: { tab: "deals", layout: "board" },
  pipeline: { tab: "deals", layout: "board" },
};

/** The date-range filters, by the name they have in the URL and on the wire. */
export const RANGE_KEYS = [
  "created_from",
  "created_to",
  "updated_from",
  "updated_to",
  "close_from",
  "close_to",
] as const;
export type RangeKey = (typeof RANGE_KEYS)[number];

/** URL prefix of a custom picklist filter: `cf.Region=North,East`. */
export const CUSTOM_PARAM = "cf.";

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * The relation filters of a list (CRM-UI-4): "the records of this company" and
 * "the records of this contact". The URL name is the wire name. `?contact=`
 * is another parameter: it opens a record.
 *
 * The gateway decides which list takes which (`core.related_filters`), and it
 * refuses the rest with a 422. So a value is sent as it is. A value dropped
 * here would show the whole list under a link that named one record.
 */
export const LINKED_PARAMS = ["company_id", "contact_id"] as const;
export type LinkedParam = (typeof LINKED_PARAMS)[number];
export type Linked = Partial<Record<LinkedParam, string>>;

/**
 * The deal filters of a CRM Home link (AH-5, `navigation_shell.md` §4.6.9a).
 * "Closing this month" opens the deal list with `?state=open`, and "Won this
 * month" with `?state=won` and a `closed_*` range. The gateway applies each
 * one (`core.deal_state_filter`, `core.extra_filters`), so the count of the
 * list equals its tile.
 *
 * They are not `RANGE_KEYS`. A saved view refuses them (`views.FILTER_KEYS`),
 * and the "+ Filter" panel offers no editor. Each one shows as a fixed chip
 * that the member can only remove. A list with one draws no board, and it
 * covers every pipeline, as the tile counts every pipeline.
 */
export const DEAL_STATES = ["open", "won"] as const;
export type DealState = (typeof DEAL_STATES)[number];
export const CLOSED_KEYS = ["closed_from", "closed_to"] as const;
export type ClosedKey = (typeof CLOSED_KEYS)[number];
export type ClosedRange = Partial<Record<ClosedKey, string>>;

export type CrmView = {
  /** Which view is behind the sheet. `deals` is the landing tab. */
  tab: NonEntityTab | EntitySlug;
  /** List or board. Only Deals and Leads have a board; the rest are lists. */
  layout: CrmLayout;
  /**
   * The centre and zoom of the Map layout (`?mv=`, CRX 11d). Null with no view in the address:
   * the map fits its records. Optional, so a view built before the slice still type-checks.
   */
  mapView?: MapViewValue | null;
  /**
   * On Deals, the deal pipeline in view, or null for the remembered or default
   * one. On Leads, a lead pipeline or `none` (CRM-M4b), or null for all leads.
   */
  pipelineId: string | null;
  /** The record the sheet is showing, or null when it is closed. */
  record: OpenRecord | null;
  /**
   * The tab of the record page (`?rtab=`). Overview when no record is open.
   * Optional, so a view built before CRM-X4 still type-checks: absent reads
   * as Overview.
   */
  recordTab?: RecordTab;
  /** Free-text search on the list. */
  q: string;
  /** The status lane a list is filtered to (leads and deals only). */
  statusId: string | null;
  /** Leads only: show the ones that already became deals. */
  includeConverted: boolean;
  /** Restrict to one owner's records. `owner_email` is assignment, not an
   *  ACL (D-CRM-3), so this is a filter and never a permission. */
  owner: string | null;
  /**
   * The column a list is ordered by, or null for the entity's default.
   *
   * In the URL with everything else, not in component state: a sorted list is
   * exactly the thing somebody links to ("the deals closing soonest"), and
   * holding it locally is how a header click changes the arrow and nothing
   * else — the load effect keys on the view, so a filter the view does not
   * carry cannot re-fetch.
   */
  sort: string | null;
  dir: "asc" | "desc";
  /** The source filter (CRM-Q8). */
  source: string | null;
  /** The date ranges (CRM-Q8). Only a valid ISO date is kept. */
  ranges: Partial<Record<RangeKey, string>>;
  /** Custom picklist filters (CRM-Q8): field key to the chosen options. */
  custom: Record<string, string[]>;
  /**
   * The place filter (CRX 11a): `place.country`, `place.state`, `place.city`
   * or `place=none`, the gateway's own names. Optional, so a view built before
   * the slice still type-checks: absent reads as no filter.
   */
  place?: PlaceFilter;
  /** What the Sales map shows (MAP-10), on its tab only. */
  stretch?: StretchView;
  /** The saved view in effect (`?view=`), or null. */
  viewId: string | null;
  /**
   * The relation filters of a list (CRM-UI-4). A list only: a board reads none.
   * A saved view never holds one. Optional, so an older view still
   * type-checks: absent reads as none.
   */
  linked?: Linked;
  /**
   * The deal state of a CRM Home link (`?state=`, AH-5). Deals only. Optional,
   * so an older view still type-checks: absent reads as none.
   */
  state?: DealState | null;
  /** The `closed_at` range of a CRM Home link (`?closed_from=`, AH-5). Deals only. */
  closed?: ClosedRange;
  /**
   * The generic module of a `module` tab (`?module=`, WS-53 CRM-Q6b). Optional,
   * so a view built before CRM-Q6b still type-checks: absent reads as none.
   */
  module?: string | null;
  /**
   * The generic record open over the view (`?mrec=<Module>:<id>`). It never
   * shares the screen with `record`: opening one closes the other.
   */
  moduleRecord?: OpenModuleRecord | null;
  /**
   * The section of the settings tab (`?section=`, WS-53 CRM-C1). Optional, so
   * a view built before CRM-C1 still type-checks: absent reads as none, and
   * the page opens the default section.
   */
  section?: SettingsSectionId | null;
  /**
   * The form open on the forms tab (`?form=<id>`, or `new`). Optional, so a view
   * built before CRM-FORMS-UI still type-checks: absent reads as the list.
   */
  form?: string | null;
  /** The tab inside the editor (`?ftab=`). Edit unless the URL says embed. */
  formTab?: FormTab;
  /** The range of the Results tab (`?fdays=`). All time unless the URL names one. */
  formRange?: FormRange;
  /** The saved funnel open on the Reports tab (`?funnel=<id>`, CRX 5e). Absent reads as none. */
  funnelId?: string | null;
  /**
   * The Explore report open on the Reports tab (`?x=`, `xm`, `xf`, `xg`, `xgf`, `xb`, CRX 9a). Its
   * filters are the filters of this view. Absent reads as no Explore.
   */
  explore?: ExploreChoice | null;
  /** `?answers=failed` of the Results tab: the failed answers only (task 5568). The bell opens it. */
  failedAnswers?: boolean;
};

export type OpenModuleRecord = { module: string; id: string };

export const DEFAULT_VIEW: CrmView = {
  tab: "deals",
  layout: "board",
  pipelineId: null,
  record: null,
  recordTab: "overview",
  q: "",
  statusId: null,
  includeConverted: false,
  owner: null,
  sort: null,
  dir: "desc",
  source: null,
  ranges: {},
  custom: {},
  viewId: null,
  linked: {},
  state: null,
  closed: {},
  module: null,
  moduleRecord: null,
  section: null,
  form: null,
  formTab: "edit",
  formRange: "all",
  failedAnswers: false,
  funnelId: null,
  explore: null,
};

export function isEntity(value: string | null): value is EntitySlug {
  return !!value && (ENTITIES as readonly string[]).includes(value);
}

/**
 * Is this a tab at all?
 *
 * Written as its own predicate rather than folded into `parseView`'s ternary
 * because `settings` is the first tab that is neither the board nor a
 * collection — and the old `isEntity(tab) ? tab : "board"` SWALLOWED it,
 * silently landing a `?tab=settings` deep link on the kanban.
 */
export function isTab(value: string | null): value is CrmView["tab"] {
  return (
    isEntity(value) ||
    (!!value && (NON_ENTITY_TABS as readonly string[]).includes(value))
  );
}

/**
 * Read the view out of a query string.
 *
 * Tolerant on the way in and strict about what it produces: an unknown tab
 * falls back to Deals rather than rendering an empty list for a
 * collection that does not exist, because the URL is a shared artefact and
 * somebody will hand-edit it.
 */
export function parseView(search: string | URLSearchParams): CrmView {
  const params =
    typeof search === "string" ? new URLSearchParams(search) : search;
  const raw = params.get("tab");
  const legacy = raw ? LEGACY_TABS[raw] : undefined;
  const moduleName = params.get("module");
  const parsedTab: CrmView["tab"] = legacy ? legacy.tab : isTab(raw) ? raw : "deals";
  // A module tab names its module, or it is not a tab.
  const tab: CrmView["tab"] =
    parsedTab === "module" && !isModuleName(moduleName) ? "deals" : parsedTab;
  const moduleRecord = parseModuleRecord(params.get("mrec"));
  // A known record wins a hand-edited URL that names both.
  const record = parseRecord(params);
  return {
    tab,
    layout: parseLayout(tab, legacy?.layout, params.get("layout"), params),
    ...(isEntity(tab) && params.get("layout") === "map" ? { mapView: parseMapView(params.get(MAP_VIEW_PARAM)) } : {}),
    pipelineId: params.get("pipeline") || null,
    record,
    // A tab of no record means nothing, so it reads as the default. A generic
    // record (CRM-Q6b) keeps its tab too.
    recordTab: record || moduleRecord ? parseRecordTab(params.get("rtab")) : "overview",
    q: params.get("q") ?? "",
    statusId: params.get("status") || null,
    includeConverted: params.get("converted") === "1",
    owner: params.get("owner") || null,
    sort: params.get("sort") || null,
    // Anything that is not "asc" is descending: the gateway allows exactly
    // two directions and 422s a third, so a hand-edited `dir=sideways` should
    // render a list rather than an error.
    dir: params.get("dir") === "asc" ? "asc" : "desc",
    source: params.get("source") || null,
    ranges: parseRanges(params),
    custom: parseCustom(params),
    // CRX 11a: only a list of the four entities takes a place filter. The key
    // is absent with none, so a view of before reads the same.
    ...placeEntry(isEntity(tab) ? parsePlaceFilter(params) : {}),
    viewId: params.get("view") || null,
    linked: isEntity(tab) ? parseLinked(params) : {},
    // AH-5: the deal filters of a Home link. Only the deal list takes them.
    state: tab === "deals" ? parseDealState(params.get("state")) : null,
    closed: tab === "deals" ? parseClosed(params) : {},
    module: tab === "module" ? moduleName : null,
    moduleRecord: record ? null : moduleRecord,
    // Only the settings tab has a section, as only a module tab has a module.
    // An unknown value parses as null, and the page opens the default.
    section: tab === "settings" ? parseSection(params.get("section")) : null,
    // Only the forms tab has a form, and only an open form has a tab.
    form: tab === "forms" ? params.get("form") || null : null,
    // A new form has no Embed tab, so it always opens on Edit.
    formTab: tab === "forms" && params.get("form") ? parseNewTab(params.get("form"), params.get("ftab")) : "edit",
    formRange: tab === "forms" && params.get("form") ? (FORM_RANGES.find((r) => r === params.get("fdays")) ?? "all") : "all",
    funnelId: tab === "reports" ? params.get("funnel") || null : null,
    explore: tab === "reports" ? parseExplore(params) : null,
    ...(tab === "sales-map" ? { stretch: parseStretch(params) } : {}),
    // Only the Results tab of an open form has answers.
    failedAnswers: tab === "forms" && !!params.get("form") && params.get("ftab") === "results" && params.get("answers") === "failed",
  };
}

/** `?section=`, or null for a value that is not a section. */
function parseSection(value: string | null): SettingsSectionId | null {
  return isSettingsSection(value) ? value : null;
}

/** `?mrec=Products:<id>`, or null for a value that is not one. */
export function parseModuleRecord(value: string | null): OpenModuleRecord | null {
  if (!value) return null;
  const at = value.indexOf(":");
  if (at < 0) return null;
  const name = value.slice(0, at);
  // The gateway returns a UUID in lower case, so the sheet compares the same form.
  const id = value.slice(at + 1).toLowerCase();
  return isModuleName(name) && id ? { module: name, id } : null;
}

function parseLinked(params: URLSearchParams): Linked {
  const out: Linked = {};
  for (const key of LINKED_PARAMS) {
    const value = params.get(key);
    if (value) out[key] = value;
  }
  return out;
}

/** Is the list narrowed to the records of one company or contact? */
export function hasLinked(view: Pick<CrmView, "linked">): boolean {
  return LINKED_PARAMS.some((key) => Boolean(view.linked?.[key]));
}

/** `?state=`, or null for a value that is not a deal state (AH-5). */
function parseDealState(value: string | null): DealState | null {
  return (DEAL_STATES as readonly string[]).includes(value ?? "") ? (value as DealState) : null;
}

function parseClosed(params: URLSearchParams): ClosedRange {
  const out: ClosedRange = {};
  for (const key of CLOSED_KEYS) {
    const value = params.get(key);
    // A hand-edited date would be a 422 that empties the list.
    if (value && ISO_DATE.test(value)) out[key] = value;
  }
  return out;
}

/** Does the view carry a deal filter of a CRM Home link (AH-5)? */
export function hasHomeFilter(view: Pick<CrmView, "state" | "closed">): boolean {
  return Boolean(view.state) || CLOSED_KEYS.some((key) => Boolean(view.closed?.[key]));
}

/**
 * A list that no board can draw, and that covers every pipeline: a relation
 * filter (CRM-UI-4) or a deal filter of a Home link (AH-5). The board would
 * drop the filter without a word, and the remembered pipeline would narrow
 * the list below the count of its link.
 */
export function listOnly(view: Pick<CrmView, "linked" | "state" | "closed">): boolean {
  return hasLinked(view) || hasHomeFilter(view);
}

function parseRanges(params: URLSearchParams): Partial<Record<RangeKey, string>> {
  const out: Partial<Record<RangeKey, string>> = {};
  for (const key of RANGE_KEYS) {
    const value = params.get(key);
    // A hand-edited date would be a 422 that empties the list.
    if (value && ISO_DATE.test(value)) out[key] = value;
  }
  return out;
}

/** `{ place }` for a place filter, or nothing, so a view of before keeps its keys. */
function placeEntry(filter: PlaceFilter): { place?: PlaceFilter } {
  return hasPlaceFilter(filter) ? { place: filter } : {};
}

function parseCustom(params: URLSearchParams): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  params.forEach((value, name) => {
    if (!name.startsWith(CUSTOM_PARAM) || name === CUSTOM_PARAM) return;
    const items = value.split(",").map((v) => v.trim()).filter(Boolean);
    if (items.length > 0) out[name.slice(CUSTOM_PARAM.length)] = items;
  });
  return out;
}

/** A tab with no board is a list, whatever the URL says. */
function parseLayout(
  tab: CrmView["tab"],
  legacy: CrmLayout | undefined,
  raw: string | null,
  params: URLSearchParams,
): CrmLayout {
  // CRX 11d: the map takes each filter of the list, so a relation or a Home filter keeps it.
  if (raw === "map" && isEntity(tab)) return "map";
  if (!hasBoard(tab)) return "list";
  // A board cannot filter by a relation (CRM-UI-4), whatever the URL says.
  if (LINKED_PARAMS.some((key) => params.get(key))) return "list";
  // Nor by a deal filter of a Home link (AH-5): the link names a list.
  if (tab === "deals" && hasHomeFilter({ state: parseDealState(params.get("state")), closed: parseClosed(params) })) {
    return "list";
  }
  if (raw === "board" || raw === "list") return raw;
  if (legacy) return legacy;
  // An old list link such as `?tab=deals&status=X` carries a filter. The board
  // would drop it without a word, so a link with one opens the list.
  if (["status", "sort", "q"].some((key) => params.get(key))) return "list";
  return defaultLayout(tab);
}

export function hasBoard(tab: CrmView["tab"]): tab is "deals" | "leads" {
  return (BOARD_TABS as readonly string[]).includes(tab);
}

/** Is this view drawing a board? */
export function isBoardView(view: CrmView): boolean {
  return hasBoard(view.tab) && view.layout === "board";
}

/**
 * Which record the sheet shows.
 *
 * SHEET_PARAMS order is the tiebreak, and it exists because a hand-edited URL
 * can name two: showing the first in a stated order beats showing whichever
 * one URLSearchParams happened to iterate first, and beats showing none (a
 * link that opens nothing looks broken to the person who sent it).
 */
export function parseRecord(params: URLSearchParams): OpenRecord | null {
  for (const param of SHEET_PARAMS) {
    const id = params.get(param);
    if (id) return { param, entity: SHEET_ENTITY[param], id };
  }
  return null;
}

/**
 * The view as a query string — omitting every default.
 *
 * A URL that spells out its defaults is one nobody can read, and it makes two
 * identical views produce two different history entries.
 */
export function serializeView(view: CrmView): string {
  const params = new URLSearchParams();
  if (view.tab !== "deals") params.set("tab", view.tab);
  if (view.tab === "module" && view.module) params.set("module", view.module);
  if (view.tab === "settings" && view.section) params.set("section", view.section);
  if (view.tab === "reports" && view.funnelId) params.set("funnel", view.funnelId);
  if (view.tab === "reports" && view.explore) writeExplore(params, view.explore);
  if (view.tab === "sales-map" && view.stretch) writeStretch(params, view.stretch);
  if (view.tab === "forms" && view.form) {
    params.set("form", view.form);
    if (view.formTab && view.formTab !== "edit" && (view.form !== NEW_FORM || view.formTab === "answers")) params.set("ftab", view.formTab);
    if (view.formRange && view.formRange !== "all" && view.form !== NEW_FORM) params.set("fdays", view.formRange);
    if (view.formTab === "results" && view.failedAnswers) params.set("answers", "failed");
  }
  // A board that carries a filter says so, or the link would reopen as a list
  // (parseLayout): the filter is what the reader sent.
  const filtered = Boolean(view.q.trim() || view.statusId || view.sort);
  if (
    (hasBoard(view.tab) || (isEntity(view.tab) && view.layout === "map")) &&
    (view.layout !== defaultLayout(view.tab) || (filtered && view.layout === "board"))
  ) {
    params.set("layout", view.layout);
  }
  if (isEntity(view.tab) && view.layout === "map" && view.mapView) {
    params.set(MAP_VIEW_PARAM, formatMapView(view.mapView));
  }
  // A deal pipeline on Deals, a lead pipeline on Leads (CRM-M4b), and the
  // pipeline of the Reports tab (CRM-M3f).
  if (view.pipelineId && (view.tab === "deals" || view.tab === "leads" || view.tab === "reports")) {
    params.set("pipeline", view.pipelineId);
  }
  if (view.q.trim()) params.set("q", view.q.trim());
  if (view.statusId) params.set("status", view.statusId);
  if (view.includeConverted) params.set("converted", "1");
  if (view.owner) params.set("owner", view.owner);
  if (view.sort) {
    params.set("sort", view.sort);
    // `dir` only travels with a stated `sort`: on its own it means nothing,
    // and writing it would put a parameter in every URL that changes nothing.
    if (view.dir === "asc") params.set("dir", "asc");
  }
  if (view.source) params.set("source", view.source);
  for (const key of RANGE_KEYS) {
    const value = view.ranges[key];
    if (value) params.set(key, value);
  }
  for (const [key, items] of Object.entries(view.custom)) {
    if (items.length > 0) params.set(`${CUSTOM_PARAM}${key}`, items.join(","));
  }
  if (isEntity(view.tab)) {
    for (const [key, value] of Object.entries(placeQuery(view.place))) params.set(key, value);
  }
  if (isEntity(view.tab)) {
    for (const key of LINKED_PARAMS) {
      const value = view.linked?.[key];
      if (value) params.set(key, value);
    }
  }
  if (view.tab === "deals") {
    if (view.state) params.set("state", view.state);
    for (const key of CLOSED_KEYS) {
      const value = view.closed?.[key];
      if (value) params.set(key, value);
    }
  }
  if (view.viewId) params.set("view", view.viewId);
  if (view.record) {
    params.set(view.record.param, view.record.id);
    if (view.recordTab && view.recordTab !== "overview") params.set("rtab", view.recordTab);
  } else if (view.moduleRecord) {
    params.set("mrec", `${view.moduleRecord.module}:${view.moduleRecord.id}`);
    if (view.recordTab && view.recordTab !== "overview") params.set("rtab", view.recordTab);
  }
  return params.toString();
}

/** `/crm?tab=leads&lead=…` — what the address bar shows. */
export function viewHref(view: CrmView, base = "/crm"): string {
  const qs = serializeView(view);
  return qs ? `${base}?${qs}` : base;
}

/** Open a record over whatever list is showing. The list state is kept, which
 *  is the whole reason the sheet is URL state and not a route. The record tab
 *  is kept too, so `j` and `k` step through the records on one tab. A closed
 *  sheet has Overview, so a record opened from the list starts there. */
export function openRecord(
  view: CrmView,
  param: SheetParam,
  id: string
): CrmView {
  return { ...view, record: { param, entity: SHEET_ENTITY[param], id }, moduleRecord: null };
}

export function closeRecord(view: CrmView): CrmView {
  return { ...view, record: null, moduleRecord: null, recordTab: "overview" };
}

/**
 * Open a generic record over the view (WS-53 CRM-Q6b). It closes a known
 * record, so the two sheets never stack, and it starts on Overview.
 */
export function openModuleRecord(view: CrmView, module: string, id: string): CrmView {
  return { ...view, record: null, moduleRecord: { module, id }, recordTab: "overview" };
}

/** The list of one generic module. It closes the sheet, as `selectTab` does. */
export function selectModule(view: CrmView, module: string): CrmView {
  if (view.tab === "module" && view.module === module) return view;
  // From one module to another is a change of view too, so it resets the
  // filters through `selectTab`, which skips a move to the same tab.
  return { ...selectTab({ ...view, tab: "deals" }, "module"), module, q: "" };
}

/** A tab of the record page. */
export function selectRecordTab(view: CrmView, recordTab: RecordTab): CrmView {
  return { ...view, recordTab };
}

/**
 * Switching tabs closes the sheet and drops the filters that do not travel: a
 * status lane from the deal pipeline means nothing on the leads list.
 *
 * ⚠️ `sort` is one of them, and for a harder reason than the others: each
 * entity's sort keys are a server-side ALLOWLIST and an unknown key is a 422,
 * never a silent fall back. Carrying `amount` from the deals list onto leads
 * would not merely sort oddly — it would empty the list with a refusal.
 */
export function selectTab(view: CrmView, tab: CrmView["tab"]): CrmView {
  if (tab === view.tab) return view;
  return {
    ...view,
    tab,
    layout: defaultLayout(tab),
    // The view of the map belongs to one list: a view with none keeps its shape.
    ...(view.mapView ? { mapView: null } : {}),
    record: null,
    recordTab: "overview",
    statusId: null,
    includeConverted: false,
    sort: null,
    dir: "desc",
    // CRM-M4b: a deal pipeline names no lead pipeline, and the other way round.
    // The Reports tab starts on "All pipelines" and leaves no choice behind
    // (CRM-M3f). The Deals board keeps its own remembered pipeline.
    pipelineId: [tab, view.tab].some((t) => t === "leads" || t === "reports") ? null : view.pipelineId,
    // The new filters name fields of one entity, so none travels. `owner` does.
    source: null,
    ranges: {},
    custom: {},
    place: undefined,
    viewId: null,
    linked: {},
    state: null,
    closed: {},
    module: null,
    moduleRecord: null,
    section: null,
    form: null,
    formTab: "edit",
    formRange: "all",
    failedAnswers: false,
    funnelId: null,
    explore: null,
    ...(view.stretch || tab === "sales-map" ? { stretch: tab === "sales-map" ? STRETCH_START : undefined } : {}),
  };
}

/** Open one form on the forms tab (`new` for a form that is not saved). It starts on Edit. */
export function openForm(view: CrmView, id: string, formTab: FormTab = "edit"): CrmView {
  return { ...selectTab(view, "forms"), form: id, formTab, formRange: "all", failedAnswers: false };
}

/** Back to the list of forms. */
export function closeForm(view: CrmView): CrmView {
  return { ...view, form: null, formTab: "edit", formRange: "all", failedAnswers: false };
}

/** A tab inside the editor of one form. */
export function selectFormTab(view: CrmView, formTab: FormTab): CrmView {
  return { ...view, formTab, failedAnswers: false };
}

/** The range of dates of the Results tab. The link keeps it. */
export function selectFormRange(view: CrmView, formRange: FormRange): CrmView {
  return { ...view, formRange };
}

/**
 * A section of the settings tab (WS-53 CRM-C1). It opens the settings tab
 * when another tab is on screen, and it keeps an open record, as a change of
 * record tab does.
 */
export function selectSection(view: CrmView, section: SettingsSectionId): CrmView {
  // The section on screen: the same view, so a click adds no history entry.
  if (view.tab === "settings" && view.section === section) return view;
  return { ...selectTab(view, "settings"), section };
}

/**
 * A header click: the same column flips direction, a new column starts
 * descending.
 *
 * Descending first because every default this app has is "newest / biggest /
 * most recently touched" — ascending on the first click would open the list
 * on the oldest and smallest rows.
 */
export function applySort(view: CrmView, key: string): CrmView {
  // The empty key is the default order of the phone choice (CRM-UX-2).
  if (!key) return { ...view, sort: null, dir: "desc" };
  if (view.sort === key) {
    return { ...view, dir: view.dir === "asc" ? "desc" : "asc" };
  }
  return { ...view, sort: key, dir: "desc" };
}

/** The list or board switch. A tab with no board stays a list. */
export function selectLayout(view: CrmView, layout: CrmLayout): CrmView {
  if (layout === view.layout) return view;
  // CRX 11d: the map of a list of records. It keeps every filter and the sheet.
  if (layout === "map") return isEntity(view.tab) ? { ...view, layout } : view;
  if (!hasBoard(view.tab)) return layout === "list" && view.layout === "map" ? { ...view, layout } : view;
  // The board would drop the relation filter without a word (CRM-UI-4), and
  // the deal filter of a Home link too (AH-5).
  if (layout === "board" && listOnly(view)) return view;
  // A status lane is a list filter and a board column at once. Keep it off the
  // board, where the columns already are the statuses.
  return { ...view, layout, record: view.record, statusId: layout === "board" ? null : view.statusId };
}

/** The pipeline picker. It changes the lanes, so it closes no record. */
export function selectPipeline(view: CrmView, pipelineId: string | null): CrmView {
  return { ...view, pipelineId, statusId: null };
}

/**
 * The Map layout is for an org on `CRM_MAP_ORGS` (`map` of `GET /crm/mode`). Off the flag a
 * `?layout=map` link opens the list, as `withPlaces` drops a place filter. `null` is "not known
 * yet": the view stays, and the page waits for the answer.
 */
export function withMap<V extends { layout: CrmLayout; mapView?: MapViewValue | null }>(view: V, on: boolean | null): V {
  if (on !== false || view.layout !== "map") return view;
  const { mapView: _dropped, ...rest } = view;
  return { ...rest, layout: "list" } as V;
}
