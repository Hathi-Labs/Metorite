/**
 * "Connect your work" (`onboarding.md` §12.4, OB-15a), as pure functions.
 * `ConnectWorkPanel.tsx` draws what these decide. Fence:
 * `connectWorkModel.test.ts`.
 *
 * The server says which rows the member sees, who connects each one and its
 * state (`gateway.connect_surfaces`, over the one connection registry). This
 * file holds the words and the rank. It holds no path: a row opens the page
 * that the server names, which is the app's own connect flow.
 */
import type { BadgeTone } from "@/components/ui/Badge";

import type { PresetId } from "./presets";

export type SurfaceId = "mail" | "calendar" | "crm" | "documents" | "import";
/** `null`: the row is no connection, so it has no state (the import). */
export type SurfaceState = "connected" | "attention" | "not_connected" | "unknown" | null;

export interface SurfaceRow {
  id: SurfaceId;
  who: "you" | "admin";
  state: SurfaceState;
  /** The page of the act. `null`: this member cannot do it. */
  href: string | null;
}

export interface SurfaceCopy {
  title: string;
  /** What it unlocks, in one line. */
  unlocks: string;
  icon: string;
}

export const SURFACE_COPY: Readonly<Record<SurfaceId, SurfaceCopy>> = {
  mail: { title: "Email", unlocks: "Your assistant finds what needs a reply.", icon: "Mail" },
  calendar: { title: "Calendar", unlocks: "Your day shows your meetings beside your tasks.", icon: "Calendar" },
  crm: { title: "Zoho CRM", unlocks: "Your deals and contacts show here.", icon: "Handshake" },
  documents: { title: "Google Drive", unlocks: "Your assistant answers from your documents.", icon: "FileText" },
  import: { title: "Import from ClickUp", unlocks: "Bring your old projects and tasks. It is under Import, in the settings of Projects.", icon: "Upload" },
};

/**
 * The order for each answer to the welcome question. Every list names every
 * surface, so no surface is hidden by a rank. The import is always last: it is
 * a choice, and never a step that the member must do.
 */
export const SURFACE_RANK: Readonly<Record<PresetId, readonly SurfaceId[]>> = {
  founder: ["mail", "calendar", "crm", "documents", "import"],
  "sales-manager": ["mail", "crm", "calendar", "documents", "import"],
  "marketing-lead": ["mail", "documents", "calendar", "crm", "import"],
  "finance-manager": ["mail", "documents", "calendar", "crm", "import"],
  "operations-manager": ["calendar", "mail", "documents", "crm", "import"],
  engineer: ["calendar", "documents", "mail", "crm", "import"],
  "accounts-assistant": ["mail", "documents", "calendar", "crm", "import"],
  "new-hire": ["mail", "calendar", "documents", "crm", "import"],
};

const STATES: readonly unknown[] = ["connected", "attention", "not_connected", "unknown", null];

/** Only a path of this site may open: one slash, and no backslash. */
const isPath = (v: unknown): v is string => typeof v === "string" && /^\/(?![/\\])[^\\]*$/.test(v);

/** The rows of `GET /api/shell/connect`. `null` for a wrong shape. A row that this file does not know drops. */
export function parseSurfaces(raw: unknown): SurfaceRow[] | null {
  const rows = raw && typeof raw === "object" ? (raw as { surfaces?: unknown }).surfaces : null;
  if (!Array.isArray(rows)) return null;
  const out: SurfaceRow[] = [];
  for (const row of rows) {
    if (!row || typeof row !== "object") continue;
    const r = row as Record<string, unknown>;
    if (typeof r.id !== "string" || !Object.hasOwn(SURFACE_COPY, r.id)) continue;
    if ((r.who !== "you" && r.who !== "admin") || !STATES.includes(r.state)) continue;
    out.push({
      id: r.id as SurfaceId,
      who: r.who,
      state: r.state as SurfaceState,
      href: r.who === "you" && isPath(r.href) ? r.href : null,
    });
  }
  return out;
}

/**
 * The rows with a page in this build. The server reads its own import flag, and the
 * Import section of Projects needs `NEXT_PUBLIC_PROJECTS_IMPORT` too. With only the
 * first one on, the row would open settings with no Import section.
 */
export function offeredRows(rows: SurfaceRow[] | null, importOn: boolean): SurfaceRow[] | null {
  return rows && !importOn ? rows.filter((r) => r.id !== "import") : rows;
}

/** The rows in the order of the member's preset. */
export function rankSurfaces(rows: readonly SurfaceRow[], preset: PresetId): SurfaceRow[] {
  const order = SURFACE_RANK[preset];
  return [...rows].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
}

/** The badge of a state, or `null` when the button already says it. */
export function stateBadge(row: SurfaceRow): { label: string; tone: BadgeTone } | null {
  if (row.state === "connected") return { label: "Connected", tone: "success" };
  if (row.state === "attention") return { label: "Needs a fix", tone: "warning" };
  if (row.state === "unknown") return { label: "State not known", tone: "neutral" };
  if (row.state === "not_connected" && !row.href) return { label: "Not connected", tone: "neutral" };
  return null;
}

/** The label of the one button, or `null` for a row with nothing for this member to do. */
export function rowAct(row: SurfaceRow): string | null {
  if (!row.href || row.state === "connected") return null;
  if (row.state === null) return "Open";
  if (row.state === "attention") return "Fix";
  return row.state === "unknown" ? "Open" : "Connect";
}

/** Who connects a row, in the member's words. */
export function whoLine(row: SurfaceRow): string {
  return row.who === "you" ? "You connect this." : "Your admin connects this.";
}
