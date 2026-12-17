/**
 * The structured plan card of a Studio build (STU-CF-R2, task 5548).
 *
 * `studio_plan` sends its card text for the model, and that text holds « » marks, ids and counts
 * ("Actions (6): «estimate_aggregate»"). The card event ALSO carries `plan`: the sections of the
 * card in words (`acb_skills/studio_plan_card.py`, the Python twin that BUILDS it). This module
 * READS it, with no trust: a value of the wrong shape is dropped, a text loses its marks, and a
 * list is capped, so a card that cannot be read falls back to the card of before.
 *
 * Pure of React. Fence: `planCard.test.ts` and `StudioPlanBody.test.tsx`.
 */

export interface PlanScreen { name: string; line: string }
export interface PlanData { name: string; fields: string[]; more: number }
export interface PlanCustom { kind: string; need: string; gap: string }
export interface PlanFile { path: string; lines: number }
/** The head of the Files section: the count, the lines and the short hash of the files that the member approves. */
export interface PlanFilesSummary { count: number; lines: number; hash: string }

export interface PlanCard {
  name: string;
  icon: string | null;
  purpose: string;
  screens: PlanScreen[];
  screensMore: number;
  data: PlanData[];
  dataMore: number;
  actions: string[];
  actionsMore: number;
  connections: string[];
  connectionsMore: number;
  /** STU-LAND (task 5554): each section of the card text has its twin, so the card hides nothing that Approve publishes. */
  workflows: string[];
  workflowsMore: number;
  views: string[];
  viewsMore: number;
  skill: string;
  nav: string;
  parts: number;
  tables: string;
  filesSummary: PlanFilesSummary | null;
  audience: string;
  custom: PlanCustom[];
  /** STU-LAND review P2.3: the custom pieces past the cap of the server, so the card hides none. */
  customMore: number;
  readyMade: string[];
  files: PlanFile[];
  notes: string[];
  runtime: string;
  cost: string;
  approve: string;
  held: boolean;
  /** STU-PLAN-CARD (task 5554): the org is on `STUDIO_CODE_FIRST_ORGS`, so Approve starts the build and the card reads in five seconds. Without it the card is the card of before. */
  first: boolean;
}

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** A text with no « » mark and no break, cut at `max`. */
function text(v: unknown, max = 400): string {
  if (typeof v !== "string") return "";
  const one = v.replace(/[«»]/g, "").replace(/\s+/g, " ").trim();
  return one.length > max ? `${one.slice(0, max - 1)}…` : one;
}

function list<T>(v: unknown, cap: number, pick: (x: unknown) => T | null): T[] {
  if (!Array.isArray(v)) return [];
  const out: T[] = [];
  for (const x of v) {
    const got = pick(x);
    if (got !== null) out.push(got);
    if (out.length >= cap) break;
  }
  return out;
}

const count = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) && v > 0 ? Math.min(Math.floor(v), 9999) : 0);
const word = (x: unknown): string | null => text(x, 120) || null;

/** The head of the Files section, or null. The hash is hexadecimal digits only, so no text reaches it. */
function filesSummary(v: unknown): PlanFilesSummary | null {
  if (!isObject(v) || typeof v.hash !== "string" || !/^[0-9a-f]{1,64}$/.test(v.hash)) return null;
  return { count: count(v.count), lines: count(v.lines), hash: v.hash };
}

/** The plan of a `confirmation_requested` event, or undefined when it holds none that a card can draw. */
export function planFromEvent(raw: unknown): PlanCard | undefined {
  if (!isObject(raw)) return undefined;
  const name = text(raw.name, 120);
  if (!name) return undefined;
  return {
    name,
    icon: typeof raw.icon === "string" && /^[A-Za-z0-9]{1,40}$/.test(raw.icon) ? raw.icon : null,
    purpose: text(raw.purpose, 300),
    screens: list(raw.screens, 20, (x) => (isObject(x) && text(x.name, 120) ? { name: text(x.name, 120), line: text(x.line, 200) } : null)),
    screensMore: count(raw.screens_more),
    data: list(raw.data, 20, (x) => (isObject(x) && text(x.name, 120)
      ? { name: text(x.name, 120), fields: list(x.fields, 30, word), more: count(x.more) } : null)),
    dataMore: count(raw.data_more),
    actions: list(raw.actions, 30, word),
    actionsMore: count(raw.actions_more),
    connections: list(raw.connections, 20, word),
    connectionsMore: count(raw.connections_more),
    workflows: list(raw.workflows, 20, word),
    workflowsMore: count(raw.workflows_more),
    views: list(raw.views, 30, word),
    viewsMore: count(raw.views_more),
    skill: text(raw.skill, 200),
    nav: text(raw.nav, 200),
    parts: count(raw.parts),
    tables: text(raw.tables, 200),
    filesSummary: filesSummary(raw.files_summary),
    audience: text(raw.audience, 200),
    custom: list(raw.custom, 20, (x) => (isObject(x) && (text(x.need) || text(x.gap))
      ? { kind: text(x.kind, 20) || "screen", need: text(x.need, 300), gap: text(x.gap, 400) } : null)),
    customMore: count(raw.custom_more),
    readyMade: list(raw.ready_made, 20, (x) => text(x, 300) || null),
    files: list(raw.files, 30, (x) => (isObject(x) && text(x.path, 160) ? { path: text(x.path, 160), lines: count(x.lines) } : null)),
    notes: list(raw.notes, 10, (x) => text(x, 300) || null),
    runtime: text(raw.runtime, 200),
    cost: text(raw.cost, 200),
    approve: text(raw.approve, 500),
    held: raw.held === true,
    first: raw.first === true,
  };
}
