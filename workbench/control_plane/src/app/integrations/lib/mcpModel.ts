/**
 * SEM-16a (task 3746): the model panel of an MCP server. The draft of the
 * model as a diff, Accept and Reject per item, Approve and "Read it again".
 *
 * Spec: `project-docs/specs/semantic_model.md` §10.14. Four gateway routes
 * feed it, and each needs `integrations:manage`:
 *
 * - `GET /integrations/mcp/{name}/model`: the draft as a diff against the
 *   approved version, and the two join lists of §10.12. `state: off` with
 *   the flag off, and the panel then draws nothing.
 * - `POST .../model/{version}/part`: ids only (`section`, `key`, `item_id`,
 *   `verdict`). The panel never sends the words of an item. The gateway
 *   builds the change from the stored draft.
 * - `POST .../model/{version}/approve` and `POST .../model/read-again`.
 *
 * The read hides each figure (`fill`, the sample size), so no word here
 * names one. Fence: `McpModelSection.test.tsx`.
 *
 * SEM-18b-2 (task 6385, `semantic_model.md` §10.15): the same panel shows
 * the model of an API connection. A `ModelTarget` names the connection, and
 * `modelBase` gives the one proxy path of each kind. An API row goes under
 * `/api/integrations/api-model/{id}/model`, with the uuid of the registry
 * row. The folder is not `api/[id]`, because `api/zoho_books` and
 * `api/salesforce` are static folders there.
 */
import { productName } from "@/lib/brand";

import type { Connection } from "./connections";

export type ModelSection = "code" | "ai" | "admin";
export type ModelChange = "new" | "same";
export type ModelVerdict = "accept" | "reject";

export interface ModelItem {
  id: string;
  item: Record<string, unknown>;
  change: ModelChange;
}

export interface ModelPart {
  key: string;
  items: ModelItem[];
  removed: { id: string; item: Record<string, unknown> }[];
}

export interface ModelJoin {
  id: string;
  module: string;
  field: string;
  target: string;
  targetField: string;
}

export interface McpModel {
  state: "none" | "draft" | "approved";
  draft: { version: number; madeBy: string; untrusted: boolean } | null;
  approved: { version: number; role: string; untrusted: boolean } | null;
  sections: { section: ModelSection; parts: ModelPart[] }[];
  links: ModelJoin[];
  questions: ModelJoin[];
}

/** The ids of one verdict. The panel sends these and nothing else. */
export interface VerdictBody {
  section: ModelSection;
  key: string;
  item_id: string;
  verdict: ModelVerdict;
}

/** SEM-18b-2: the connection of the panel. An MCP server by its name, an API row by its uuid. */
export type ModelTarget = { kind: "mcp"; name: string } | { kind: "api"; id: string };

/** The proxy path of the model of *target*. Each segment is encoded. */
export function modelBase(target: ModelTarget): string {
  return target.kind === "mcp"
    ? `/api/integrations/mcp/${encodeURIComponent(target.name)}/model`
    : `/api/integrations/api-model/${encodeURIComponent(target.id)}/model`;
}

/** The cache key of the read of *target*. */
export const modelKey = (target: ModelTarget) =>
  target.kind === "mcp" ? `integrations:mcp:${target.name}:model` : `integrations:api:${target.id}:model`;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
/** The statuses of an API row that the gateway serves (`profiler_api.SERVED_STATUSES`). */
const SERVED: ReadonlySet<string> = new Set(["connected", "needs_reconnect"]);

/**
 * SEM-18b-2: the target of an API row, or `null`. The row is an `api:` org
 * row of a served status, as the gateway rule `profiler_api.api_row_of`
 * takes it. Its id is `api:<template>:<uuid>`, and the target holds the uuid.
 */
export function apiModelTarget(
  row: Pick<Connection, "id" | "kind" | "provider" | "scope" | "status">,
): ModelTarget | null {
  if (row.kind === "mcp" || !row.provider.startsWith("api:")) return null;
  if (row.scope !== "org" || !SERVED.has(row.status)) return null;
  const prefix = `${row.provider}:`;
  const id = row.id.startsWith(prefix) ? row.id.slice(prefix.length) : "";
  return UUID.test(id) ? { kind: "api", id } : null;
}

export const MODEL_HEADING = "Data model";
export const MODEL_FAILED = "The data model did not load.";
export const MODEL_NONE = `${productName()} has not read this system yet. Press Read it again to start.`;
export const MODEL_NO_DRAFT = "No draft waits for you.";
export const MODEL_NO_BASE = "No version is approved yet, so each item is new.";
export const MODEL_UNTRUSTED =
  "The approved model came from a source that is not trusted. The chat does not read it.";
export const MODEL_DRAFT_UNTRUSTED =
  "This draft came from a source that is not trusted. If you approve it, the chat does not read it.";
export const LINKS_HEADING = "Links the sample shows";
export const QUESTIONS_HEADING = "Questions";
export const YES_LINK = "Yes, they link";
export const NO_LINK = "No";

export const SECTION_LABEL: Record<ModelSection, string> = {
  code: "From the data",
  ai: "From the AI",
  admin: "From an admin",
};

export const PART_LABEL: Record<string, string> = {
  entities: "Records",
  fields: "Fields",
  joins: "Links",
  measures: "Measures",
  tax_marks: "Tax marks",
  synonyms: "Other words",
  samples: "Sample questions",
  queries: "Saved questions",
  instructions: "Rules",
};

export const CHANGE_LABEL: Record<ModelChange, string> = { new: "New", same: "No change" };

/** The answer to the admin after each act. */
export const ACT_MESSAGES = {
  accepted: "Saved. The item stays in the draft.",
  rejected: "Saved. The item left the draft.",
  approved: "Approved. The chat reads this version now.",
  approved_untrusted: "Approved.",
  queued: `${productName()} reads this system again now. When the read ends, any new draft shows here.`,
  live: `${productName()} already reads this system. When the read ends, any new draft shows here.`,
  off: "The read cannot start now. Try again later.",
  stale: "The draft changed. The panel shows the new draft now.",
  refused: "This change was not saved.",
  failed: "The request did not go through. Try again.",
} as const;
export type ActMessage = keyof typeof ACT_MESSAGES;

const SECTIONS: readonly ModelSection[] = ["code", "ai", "admin"];
const ID = /^[0-9a-f]{16}$/;

const rec = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const int = (v: unknown): number | null => (typeof v === "number" && Number.isInteger(v) && v > 0 ? v : null);

function parseJoin(raw: unknown): ModelJoin | null {
  const r = rec(raw);
  if (!r || !ID.test(str(r.id))) return null;
  return {
    id: str(r.id),
    module: str(r.module),
    field: str(r.field),
    target: str(r.target),
    targetField: str(r.target_field),
  };
}

function parsePart(raw: unknown): ModelPart | null {
  const r = rec(raw);
  if (!r || !str(r.key)) return null;
  const items = (Array.isArray(r.items) ? r.items : []).flatMap((i) => {
    const one = rec(i);
    const item = rec(one?.item);
    if (!one || !item || !ID.test(str(one.id))) return [];
    return [{ id: str(one.id), item, change: one.change === "same" ? "same" : "new" } as ModelItem];
  });
  const removed = (Array.isArray(r.removed) ? r.removed : []).flatMap((i) => {
    const one = rec(i);
    const item = rec(one?.item);
    return one && item && ID.test(str(one.id)) ? [{ id: str(one.id), item }] : [];
  });
  return { key: str(r.key), items, removed };
}

/** The model of the gateway, or `null` with the flag off or for a body that is not one. */
export function parseMcpModel(raw: unknown): McpModel | null {
  const r = rec(raw);
  if (!r || (r.state !== "none" && r.state !== "draft" && r.state !== "approved")) return null;
  const draft = rec(r.draft);
  const approved = rec(r.approved);
  const draftVersion = int(draft?.version);
  const approvedVersion = int(approved?.version);
  const sections = (Array.isArray(r.sections) ? r.sections : []).flatMap((s) => {
    const one = rec(s);
    const section = SECTIONS.find((n) => n === one?.section);
    if (!one || !section) return [];
    const parts = (Array.isArray(one.parts) ? one.parts : []).flatMap((p) => parsePart(p) ?? []);
    return [{ section, parts }];
  });
  const joins = (v: unknown) => (Array.isArray(v) ? v : []).flatMap((j) => parseJoin(j) ?? []);
  return {
    state: r.state,
    draft: draftVersion
      ? { version: draftVersion, madeBy: str(draft?.made_by), untrusted: draft?.untrusted_origin === true }
      : null,
    approved: approvedVersion
      ? { version: approvedVersion, role: str(approved?.approved_role), untrusted: approved?.untrusted_origin === true }
      : null,
    sections,
    links: joins(r.links),
    questions: joins(r.questions),
  };
}

/** One line of words for an item, from its keys. Never a figure: the read holds none. */
export function itemLine(section: ModelSection, part: string, item: Record<string, unknown>): string {
  const s = (k: string) => str(item[k]);
  const named = (key: string, label: string) => (label && label !== key ? `${label} (${key})` : key || label);
  switch (part) {
    case "entities":
      return section === "ai" ? `${s("key")}: ${s("text")}` : named(s("key"), s("label"));
    case "fields": {
      const head = `${s("entity")}.${s("key")}`;
      if (section === "ai") return `${head}: ${s("text")}`;
      const words = [s("label"), s("type")].filter(Boolean).join(", ");
      return words ? `${head}: ${words}` : head;
    }
    case "joins":
      return `${s("module")}.${s("field")} to ${s("target")}${s("target_field") ? `.${s("target_field")}` : ""}`;
    case "tax_marks":
      return `${s("entity")}.${s("field")}: ${s("tax")}`;
    case "synonyms":
      return `${s("word")} means ${s("target")}`;
    case "samples":
      return s("question");
    case "instructions":
      return s("text");
    case "measures":
    case "queries":
      return named(s("key"), s("label") || s("question"));
    default:
      return s("key") || s("label") || s("text");
  }
}

/** The words of one join row of the two lists. */
export function joinLine(j: ModelJoin): string {
  return `${j.module}.${j.field} to ${j.target}${j.targetField ? `.${j.targetField}` : ""}`;
}

/** The body of a verdict on a code join from the two lists: "Yes, they link" or "No". */
export function joinVerdict(j: ModelJoin, yes: boolean): VerdictBody {
  return { section: "code", key: "joins", item_id: j.id, verdict: yes ? "accept" : "reject" };
}

/** The message of a write, from its status and the gateway's short code. */
export function actMessage(status: number, detail: unknown, ok: ActMessage): ActMessage {
  if (status >= 200 && status < 300) return ok;
  if (status === 409 && detail === "stale") return "stale";
  if (status === 409 && detail === "off") return "off";
  if (status === 409 || status === 422 || status === 404) return "refused";
  return "failed";
}

/** The words of the confirm step before "Read it again", when a draft waits. */
export function readAgainConfirmCopy(label: string, version: number): { title: string; body: string; note: string } {
  return {
    title: `Read ${label} again?`,
    body: `A new draft can replace draft ${version}. Code items that you rejected on draft ${version} come back.`,
    note: "Items from an admin do not carry over to a new draft.",
  };
}

/** The message after an approve. The chat does not read an untrusted version, so it says less. */
export function approvedMessage(model: McpModel | null, msg: ActMessage): ActMessage {
  return msg === "approved" && model?.draft?.untrusted ? "approved_untrusted" : msg;
}

const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** The words of the confirm step before an approve: the counts, the archive, the origin. */
export function approveConfirmCopy(model: McpModel): { title: string; body: string; note: string | null } {
  const parts = model.sections.flatMap((s) => s.parts);
  const fresh = parts.reduce((n, p) => n + p.items.filter((i) => i.change === "new").length, 0);
  const gone = parts.reduce((n, p) => n + p.removed.length, 0);
  const version = model.draft?.version ?? "";
  const notes = [
    model.approved ? `Approved version ${model.approved.version} moves to the archive.` : null,
    model.draft?.untrusted ? "This draft came from a source that is not trusted, so the chat does not read it." : null,
  ].filter(Boolean);
  return {
    title: `Approve draft version ${version}?`,
    body: `The draft has ${plural(fresh, "new item")} and ${plural(gone, "removed item")}.`,
    note: notes.length ? notes.join(" ") : null,
  };
}
