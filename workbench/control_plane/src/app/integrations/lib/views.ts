import { productName } from "@/lib/brand";

// ── The rail of views (spec: integrations_console.md §7.2, IN-2) ───────────
//
// Connections is the console. API keys, Plugins and Skills are the old tabs,
// moved with no behaviour change: their fate is the owner's question Q2
// (IN-6). The Email tab is gone. A mailbox is a row in Connections, and the
// Email app connects and manages it.
//
// AI agents (WS-55 EA-4b, D-EA-9) is the one view every member sees. The app
// is ungated since 2026-10-14, so each view gates itself: the four org views
// need `feature:integrations`, and a member without it sees AI agents only
// (`external_agent_access.md` §5.4).

export type ViewId = "browse" | "connections" | "onprem" | "mcp" | "apis" | "keys" | "plugins" | "skills" | "agents";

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
  { id: "plugins", label: "Plugins", icon: "Puzzle", line: "Tool plugins for agents", org: true },
  { id: "skills", label: "Built-in skills", icon: "Sparkles", line: `Skills that ship with ${productName()}, and their token costs`, org: true },
  { id: "agents", label: "AI agents", icon: "Bot", line: "Outside AI agents that act as you", org: false },
];

/**
 * The rail of the catalog console (INT-UX, §3.10.1), while the gateway says
 * `integrations_catalog`. Browse is the home. Connections reads "Connected" and
 * API keys reads "Keys".
 */
export const CATALOG_VIEWS: RailView[] = [
  { id: "browse", label: "Browse", icon: "Search", line: "Find a tool to connect", org: true },
  { id: "connections", label: "Connected", icon: "Plug", line: "Every tool your company has connected", org: true },
  { id: "mcp", label: "MCP servers", icon: "Server", line: "Servers that give agents new tools", org: true },
  { id: "apis", label: "API connections", icon: "Link", line: "Systems that connect through their API", org: true },
  { id: "plugins", label: "Plugins", icon: "Puzzle", line: "Tool plugins for agents", org: true },
  { id: "keys", label: "Keys", icon: "KeyRound", line: "Service keys for your company", org: true },
  { id: "skills", label: "Built-in skills", icon: "Sparkles", line: `Skills that ship with ${productName()}, and their token costs`, org: true },
  { id: "agents", label: "AI agents", icon: "Bot", line: "Outside AI agents that act as you", org: false },
];

/**
 * CONN-10c (task 6331): the office computers of the org, and Connect for Tally
 * and Business Central. The page passes `onprem` only while the guide entries
 * show (`LINK_CONNECTOR_ORGS` and `CONNECT_GUIDE_ORGS`, `integrations:manage`).
 * It sits after Connections in each rail.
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
  if (!onprem) return base;
  const at = base.findIndex((v) => v.id === "connections") + 1;
  return [...base.slice(0, at), ONPREM_VIEW, ...base.slice(at)];
}

/** The views a member may open. Without `feature:integrations`, AI agents only. */
export function visibleViews(hasFeature: boolean, catalog: boolean = false, onprem: boolean = false): RailView[] {
  return rail(catalog, onprem).filter((v) => hasFeature || !v.org);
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
  return visibleViews(hasFeature, catalog, onprem).find((v) => v.id === value)?.id ?? homeView(hasFeature, catalog);
}

/**
 * The query key of `?view=keys` that names one service tile. The view opens the
 * panel of that tile. The gateway sends it with the link of a WhatsApp number
 * (`_SETUP_HREF` in `routes/integrations_connections.py`).
 */
export const SERVICE_PARAM = "service";

/** With the catalog on, Connections is not the home, so its address names it. */
export function viewHref(view: ViewId, extra: Record<string, string> = {}, catalog: boolean = false): string {
  const q = new URLSearchParams(extra);
  if (catalog || view !== "connections") q.set("view", view);
  const s = q.toString();
  return s ? `/integrations?${s}` : "/integrations";
}

export function viewLine(view: ViewId, catalog: boolean = false): string {
  return rail(catalog, true).find((v) => v.id === view)!.line;
}
