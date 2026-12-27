
// ── The rail of views (spec: integrations_console.md §3.12, INT-SHAPE) ─────
//
// The rail holds one entry for one job. How a tool connects (an MCP server, an
// API, an app, an office computer) is a filter of Browse, never a view. The
// Plugins view retired (D-API-6), and "What the assistant can do" has an
// address and no rail entry, because it holds no act. Studio links to it.
//
// AI agents (WS-55 EA-4b, D-EA-9) is the one view every member sees. The app
// is ungated since 2026-10-14, so each view gates itself: the org views need
// `feature:integrations`, and a member without it sees AI agents only
// (`external_agent_access.md` §5.4).

export type ViewId = "browse" | "connections" | "onprem" | "keys" | "skills" | "agents";

export interface RailView {
  id: ViewId;
  label: string;
  icon: string;
  /** The scope line beside the name. */
  line: string;
  /** True when the view needs `feature:integrations`. */
  org: boolean;
}

export const INTEGRATION_VIEWS: RailView[] = [
  { id: "connections", label: "Connections", icon: "Plug", line: "Every tool your company has connected", org: true },
  { id: "keys", label: "API keys", icon: "KeyRound", line: "Service keys for your company", org: true },
  { id: "agents", label: "AI agents", icon: "Bot", line: "Outside AI agents that act as you", org: false },
];

/**
 * The rail of the catalog console (INT-UX, §3.10.1), while the gateway says
 * `integrations_catalog`. Browse is the home, and Connections reads "Connected".
 * Keys has no entry (rung 2): the key panel opens over Browse and Connected.
 */
export const CATALOG_VIEWS: RailView[] = [
  { id: "browse", label: "Browse", icon: "Search", line: "Find a tool to connect", org: true },
  { id: "connections", label: "Connected", icon: "Plug", line: "Every tool your company has connected", org: true },
  { id: "agents", label: "AI agents", icon: "Bot", line: "Outside AI agents that act as you", org: false },
];

/** An address with no rail entry. "Your skills" in Studio links to it. */
export const ASSISTANT_VIEW: RailView = {
  id: "skills",
  label: "What the assistant can do",
  icon: "Sparkles",
  line: "It picks the right tools by itself",
  org: false,
};

/**
 * CONN-10c (task 6331): the office computers of the org, and Connect for Tally
 * and Business Central. The page passes `onprem` only while the guide entries
 * show (`LINK_CONNECTOR_ORGS` and `CONNECT_GUIDE_ORGS`, `integrations:manage`).
 * It is the last entry of each rail.
 */
export const ONPREM_VIEW: RailView = {
  id: "onprem",
  label: "On-prem",
  icon: "Monitor",
  line: "Office computers that connect Tally and Business Central",
  org: true,
};

function rail(catalog: boolean, onprem: boolean = false): RailView[] {
  const base = catalog ? CATALOG_VIEWS : INTEGRATION_VIEWS;
  // Last, because its gate answers late: nothing moves when it arrives (INT-SHAPE).
  return onprem ? [...base, ONPREM_VIEW] : [...base];
}

/** The views a member may open. Without `feature:integrations`, AI agents only. */
export function visibleViews(hasFeature: boolean, catalog: boolean = false, onprem: boolean = false): RailView[] {
  return rail(catalog, onprem).filter((v) => hasFeature || !v.org);
}

/** The entry of a view, also of the one with no rail entry. */
export function viewEntry(view: ViewId, catalog: boolean = false): RailView {
  return [...rail(catalog, true), ASSISTANT_VIEW].find((v) => v.id === view)!;
}

/** The view a member opens on when `?view=` names none, or one they lack. */
export function homeView(hasFeature: boolean, catalog: boolean = false): ViewId {
  if (!hasFeature) return "agents";
  return catalog ? "browse" : "connections";
}

/**
 * The queries that carry an ask or the return of a provider sign-in. With the
 * catalog on, such an address opens Connected, where the outcome shows (§3.10.1).
 */
export const RETURN_KEYS = [
  "mcp_connected",
  "mcp_connect_error",
  "api_pick",
  "api_connected",
  "api_connect_error",
  "add",
] as const;

/** True for an address that carries an ask or a return. */
export function isReturnAddress(search: { get(name: string): string | null }): boolean {
  return RETURN_KEYS.some((k) => search.get(k) !== null) || search.get("do") === "add-mcp";
}

/**
 * `?view=` to a view the member may open. An unknown value, or a view the
 * member lacks, opens their home view. `hasFeature` defaults to true, so a
 * caller that does not know the access yet keeps the old answer.
 */
export function parseView(
  value: string | null | undefined,
  hasFeature: boolean = true,
  catalog: boolean = false,
  onprem: boolean = false,
): ViewId {
  // General help with no company data, so each member may open it.
  if (value === ASSISTANT_VIEW.id) return ASSISTANT_VIEW.id;
  return visibleViews(hasFeature, catalog, onprem).find((v) => v.id === value)?.id ?? homeView(hasFeature, catalog);
}

/** The filters of Browse, in the order of their pills. */
export const KINDS = ["apps", "mcp", "apis", "onprem"] as const;
export type CardKind = (typeof KINDS)[number];
export type KindFilter = "all" | CardKind;

/** The query key of the Browse filter. */
export const KIND_PARAM = "kind";

/**
 * The filter that an address asks for. `?view=mcp` and `?view=apis` were views
 * of their own until INT-SHAPE, so they still open Browse on that filter.
 */
export function parseKind(search: { get(name: string): string | null }): KindFilter {
  const view = search.get("view");
  if (view === "mcp" || view === "apis") return view;
  // Keys was a view until rung 2. An address that names a service opens its panel over every tool.
  if (view === "keys") return search.get(SERVICE_PARAM) ? "all" : "apis";
  return KINDS.find((k) => k === search.get(KIND_PARAM)) ?? "all";
}

/** The address of Browse on one filter. */
export function kindHref(kind: KindFilter): string {
  return viewHref("browse", kind === "all" ? {} : { [KIND_PARAM]: kind }, true);
}

/**
 * The query key that names one service. The key panel of that service opens
 * over Browse or Connected (`KeyDrawer`). With the catalog off, `?view=keys`
 * opens the panel of its tile. The gateway sends it with the link of a WhatsApp number
 * (`_SETUP_HREF` in `routes/integrations_connections.py`).
 */
export const SERVICE_PARAM = "service";

/** The same address with the key panel of `service` open, or closed for null. */
export function serviceHref(search: { toString(): string }, view: ViewId, service: string | null): string {
  const q = new URLSearchParams(search.toString());
  q.set("view", view);
  if (service === null) q.delete(SERVICE_PARAM);
  else q.set(SERVICE_PARAM, service);
  return `/integrations?${q.toString()}`;
}

/** With the catalog on, Connections is not the home, so its address names it. */
export function viewHref(view: ViewId, extra: Record<string, string> = {}, catalog: boolean = false): string {
  const q = new URLSearchParams(extra);
  if (catalog || view !== "connections") q.set("view", view);
  const s = q.toString();
  return s ? `/integrations?${s}` : "/integrations";
}

export function viewLine(view: ViewId, catalog: boolean = false): string {
  return viewEntry(view, catalog).line;
}
