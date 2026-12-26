/**
 * Event triggers of a workflow, as the Trigger panel edits them.
 *
 * A workflow may hold SEVERAL event triggers. Each helper here works on one
 * event trigger by its place among the event triggers, and it never touches
 * the other triggers. The Studio source takes a filter of three keys. The
 * gateway refuses any other key (RECORD_FILTER_KEYS in
 * gateway/routes/workflows/triggers.py), so the panel writes only these.
 */

import { PackageReadError, STUDIO_OFF, StudioOff } from "@/lib/studio/realDoor";

import { ROW_KEY, type TriggerSpec } from "./types";

/** Sources the picker offers. A stored source that is not here shows as retired. */
export const EVENT_SOURCES: { value: string; label: string }[] = [
  { value: "zoho", label: "Zoho" },
  { value: "gmail", label: "Gmail" },
  { value: "custom", label: "Custom" },
  { value: "studio", label: "Studio records" },
];

/**
 * The `crm` source. The picker offers it while `GET /crm/mode` answers for the
 * org (an org with a CRM), so it is not in `EVENT_SOURCES`. A stored `crm` row
 * always shows, and never as retired (`eventSourceOptions`).
 *
 * CRM-FORMS S3b (task 5009): `crm.form.submitted`, the event of a CRM web
 * form. The type picker offers it only while `GET /crm/mode` answers
 * `forms: true`.
 *
 * CRX 4b (task 6060): five events of a lead or a deal. The gateway lists the
 * same five in `EVENT_TOPICS` (`routes/workflows/catalog.py`).
 */
export const CRM_SOURCE = "crm";
export const CRM_FORM_SUBMITTED = "crm.form.submitted";
export const CRM_LEAD_CREATED = "crm.lead.created";
export const CRM_DEAL_CREATED = "crm.deal.created";
export const CRM_DEAL_STAGE_CHANGED = "crm.deal.stage_changed";
export const CRM_DEAL_WON = "crm.deal.won";
export const CRM_DEAL_LOST = "crm.deal.lost";
export const CRM_EVENT_SOURCE = { value: CRM_SOURCE, label: "CRM" };
export const CRM_EVENT_TYPES: { value: string; label: string }[] = [
  { value: CRM_LEAD_CREATED, label: "Lead made" },
  { value: CRM_DEAL_CREATED, label: "Deal made" },
  { value: CRM_DEAL_STAGE_CHANGED, label: "Deal changed stage" },
  { value: CRM_DEAL_WON, label: "Deal won" },
  { value: CRM_DEAL_LOST, label: "Deal lost" },
  { value: CRM_FORM_SUBMITTED, label: "Form submitted" },
];

/**
 * The CRM types that one row offers. "Form submitted" shows when the org takes
 * forms, or when the row already holds it, so a stored row never draws blank.
 */
export function crmEventOptions(
  formsOn: boolean,
  current: string,
  recordEvents = true,
): { value: string; label: string }[] {
  return CRM_EVENT_TYPES.filter((t) => {
    const allowed = t.value === CRM_FORM_SUBMITTED ? formsOn : recordEvents;
    return allowed || current === t.value;
  });
}

/**
 * The rule of the picker: the five show only when the catalog serves them
 * (`CORE_EVENTS_ORGS`) and the org is not a Mirror org, which never emits them.
 */
export function crmRecordEventsOffered(catalogHas: boolean, mode: string | null | undefined): boolean {
  return catalogHas && mode !== "mirror";
}

/**
 * True when the catalog topics hold the five CRM record events. The gateway
 * serves them only to an org on `CORE_EVENTS_ORGS`, as it does for WhatsApp.
 */
export function catalogOffersCrmEvents(
  topics: { source: string; event_type: string }[] | undefined,
): boolean {
  return Boolean(
    topics?.some((t) => t.source === CRM_SOURCE && t.event_type === CRM_LEAD_CREATED),
  );
}

/** The plain help line of one CRM type, with the names that the run reads. */
export function crmEventHelp(type: string): { text: string; vars: string[] } {
  if (type === CRM_FORM_SUBMITTED) {
    return {
      text: "Starts the workflow when a visitor sends a CRM web form that makes or links a record.",
      vars: ["form_id", "record_id", "tag"],
    };
  }
  if (type === CRM_LEAD_CREATED || type === CRM_DEAL_CREATED) {
    const what = type === CRM_LEAD_CREATED ? "lead" : "deal";
    return {
      text: `Starts the workflow when a new ${what} is saved. A bulk import does not start it.`,
      vars: ["record_id", "pipeline_id", "stage_id"],
    };
  }
  const when: Record<string, string> = {
    [CRM_DEAL_STAGE_CHANGED]: "moves to a new stage",
    [CRM_DEAL_WON]: "moves into a Won stage",
    [CRM_DEAL_LOST]: "moves into a Lost stage",
  };
  const born =
    type === CRM_DEAL_STAGE_CHANGED
      ? ""
      : " A deal that is made in that stage, or made by a lead convert, starts only Deal made.";
  return {
    text: `Starts the workflow when a deal ${when[type] ?? "moves to a new stage"}.${born}`,
    vars: ["record_id", "pipeline_id", "from_stage_id", "to_stage_id"],
  };
}

/**
 * WB-46a follow-up (task 5515): the event `channel.message` of a WhatsApp
 * message. The gateway serves it in `event_topics` of the catalog only to an
 * org on `WHATSAPP_CHANNEL_EVENTS_ORGS`. The picker offers it only while the
 * catalog serves that topic, so it is not in `EVENT_SOURCES`. A stored
 * `whatsapp` row always shows, and never as retired.
 */
export const WHATSAPP_SOURCE = "whatsapp";
export const WHATSAPP_CHANNEL_MESSAGE = "channel.message";
export const WHATSAPP_EVENT_SOURCE = { value: WHATSAPP_SOURCE, label: "WhatsApp" };

export const KNOWN_EVENT_SOURCES = [
  ...EVENT_SOURCES.map((s) => s.value),
  CRM_SOURCE,
  WHATSAPP_SOURCE,
];

/** True when the catalog topics hold the WhatsApp channel message. */
export function catalogOffersWhatsapp(
  topics: { source: string; event_type: string }[] | undefined,
): boolean {
  return Boolean(
    topics?.some(
      (t) => t.source === WHATSAPP_SOURCE && t.event_type === WHATSAPP_CHANNEL_MESSAGE,
    ),
  );
}

export const STUDIO_SOURCE = "studio";

/**
 * The options of the source picker of one row. "CRM" shows when the org has a
 * CRM (`crmOffered`), or when the row already holds it. A stored source that no list
 * knows shows as retired, so the control never draws blank.
 */
export function eventSourceOptions(
  source: string,
  crmOffered: boolean,
  whatsapp = false,
): { value: string; label: string }[] {
  const out = [...EVENT_SOURCES];
  if (crmOffered || source === CRM_SOURCE) out.push(CRM_EVENT_SOURCE);
  if (whatsapp || source === WHATSAPP_SOURCE) out.push(WHATSAPP_EVENT_SOURCE);
  if (!KNOWN_EVENT_SOURCES.includes(source)) {
    out.push({ value: source, label: `(retired) ${source}` });
  }
  return out;
}

export function isWhatsapp(t: TriggerSpec): boolean {
  return sourceOf(t) === WHATSAPP_SOURCE;
}

export function isCrm(t: TriggerSpec): boolean {
  return sourceOf(t) === CRM_SOURCE;
}

/** The source that owns an event type by its prefix, or "" for a provider type. */
function typeOwner(type: string): string {
  if (type.startsWith("studio.")) return STUDIO_SOURCE;
  if (type.startsWith("crm.")) return CRM_SOURCE;
  if (type === WHATSAPP_CHANNEL_MESSAGE) return WHATSAPP_SOURCE;
  return "";
}

/** The source as an owner of typed events: Studio and CRM own theirs. */
function sourceOwner(source: string): string {
  return source === STUDIO_SOURCE || source === CRM_SOURCE || source === WHATSAPP_SOURCE
    ? source
    : "";
}

export const STUDIO_EVENT_TYPES: { value: string; label: string }[] = [
  { value: "studio.record.created", label: "Record created" },
  { value: "studio.record.updated", label: "Record updated" },
  { value: "studio.record.deleted", label: "Record deleted" },
];

/** The three values the gateway accepts for the `op` filter. */
export const STUDIO_OPS: { value: string; label: string }[] = [
  { value: "create", label: "Create" },
  { value: "update", label: "Update" },
  { value: "delete", label: "Delete" },
];

export const FILTER_KEYS = ["package_id", "object", "op"] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];

export function sourceOf(t: TriggerSpec): string {
  return String(t.config.source ?? "zoho");
}

export function isStudio(t: TriggerSpec): boolean {
  return sourceOf(t) === STUDIO_SOURCE;
}

/** The indexes (in the whole list) of the event triggers, in order. */
export function eventIndexes(triggers: TriggerSpec[]): number[] {
  const out: number[] = [];
  triggers.forEach((t, i) => {
    if (t.kind === "event") out.push(i);
  });
  return out;
}

let newRows = 0;

/** Add a new event trigger. It starts on the Zoho source, as the old checkbox did. */
export function addEvent(triggers: TriggerSpec[]): TriggerSpec[] {
  newRows += 1;
  return [
    ...triggers,
    { [ROW_KEY]: `new-${newRows}`, kind: "event", enabled: true, config: { source: "zoho" } },
  ];
}

/**
 * The React key of one event row. A new row has no id, and its place moves when
 * another trigger leaves. A key from the place then gave the controls of one
 * event the state of another one, so the form showed a value that it did not save.
 */
export const rowKey = (t: TriggerSpec, index: number): string => t.id ?? t[ROW_KEY] ?? `event-${index}`;

/** Replace the trigger at `index`, keeping every other trigger as it is. */
export function patchAt(
  triggers: TriggerSpec[],
  index: number,
  patch: Partial<TriggerSpec>,
): TriggerSpec[] {
  return triggers.map((t, i) => (i === index ? { ...t, ...patch } : t));
}

export function removeAt(triggers: TriggerSpec[], index: number): TriggerSpec[] {
  return triggers.filter((_, i) => i !== index);
}

/**
 * Change the source of one event trigger. A change away from Studio drops the
 * filter, because only Studio reads it. An event type that another source
 * owns leaves, so a Studio type never stays on a CRM row, and the reverse.
 * The CRM source takes a CRM type: `crmType`, which is `crm.form.submitted`
 * unless the caller says that the org takes no forms.
 */
export function setSource(
  triggers: TriggerSpec[],
  index: number,
  source: string,
  crmType: string = CRM_FORM_SUBMITTED,
): TriggerSpec[] {
  const t = triggers[index];
  if (!t) return triggers;
  const config: Record<string, unknown> = { ...t.config, source };
  const type = String(config.event_type ?? "");
  if (source !== STUDIO_SOURCE) delete config.filter;
  if (source !== WHATSAPP_SOURCE) delete config.idle_timeout_minutes;
  if (typeOwner(type) !== sourceOwner(source)) delete config.event_type;
  if (source === CRM_SOURCE) config.event_type = crmType;
  if (source === WHATSAPP_SOURCE) config.event_type = WHATSAPP_CHANNEL_MESSAGE;
  return patchAt(triggers, index, { config });
}

/**
 * WB-46b-1: how long a run waits for the next WhatsApp message, in minutes.
 * The gateway owns the limits (`conversation.py`: 1 to 1440, blank = 30), and
 * its save refuses any other value.
 */
export const IDLE_DEFAULT = 30;
export const IDLE_MAX = 1440;

/** The idle time as the field shows it. Blank means the default. */
export function idleTimeout(t: TriggerSpec): string {
  const v = t.config.idle_timeout_minutes;
  return typeof v === "number" ? String(v) : "";
}

/** Set the idle time. A blank text removes the key. */
export function setIdleTimeout(
  triggers: TriggerSpec[],
  index: number,
  value: string,
): TriggerSpec[] {
  const t = triggers[index];
  if (!t) return triggers;
  const config = { ...t.config };
  const n = Number(value);
  if (value.trim() === "" || !Number.isFinite(n)) delete config.idle_timeout_minutes;
  else config.idle_timeout_minutes = n;
  return patchAt(triggers, index, { config });
}

/** Set the event type. A blank Studio type is left out, so the trigger matches all three. */
export function setEventType(
  triggers: TriggerSpec[],
  index: number,
  eventType: string,
): TriggerSpec[] {
  const t = triggers[index];
  if (!t) return triggers;
  const config = { ...t.config };
  if (isStudio(t) && eventType === "") delete config.event_type;
  else config.event_type = eventType;
  return patchAt(triggers, index, { config });
}

/** Read the three filter values of an event trigger as plain strings. */
export function filterOf(t: TriggerSpec): Record<FilterKey, string> {
  const raw = (t.config.filter ?? {}) as Record<string, unknown>;
  return {
    package_id: String(raw.package_id ?? ""),
    object: String(raw.object ?? ""),
    op: String(raw.op ?? ""),
  };
}

/**
 * Set one filter key. A value that is empty after trim leaves the key out. When
 * no key is left, the whole `filter` leaves the config. A key that the panel
 * does not own stays as it was.
 */
export function setFilterKey(
  triggers: TriggerSpec[],
  index: number,
  key: FilterKey,
  value: string,
): TriggerSpec[] {
  const t = triggers[index];
  if (!t) return triggers;
  const filter: Record<string, unknown> = {
    ...((t.config.filter ?? {}) as Record<string, unknown>),
  };
  // The panel keeps what the member types, and `cleanFilter` trims on save.
  if (value.trim() === "") delete filter[key];
  else filter[key] = value;
  const config = { ...t.config };
  if (Object.keys(filter).length === 0) delete config.filter;
  else config.filter = filter;
  return patchAt(triggers, index, { config });
}

/**
 * Pick the app of a Studio trigger (BRAIN-5c). A kind of record belongs to one
 * app, so another app drops it. A pick of the same app changes nothing.
 */
export function setStudioApp(triggers: TriggerSpec[], index: number, packageId: string): TriggerSpec[] {
  const t = triggers[index];
  if (!t || filterOf(t).package_id === packageId) return triggers;
  return setFilterKey(setFilterKey(triggers, index, "package_id", packageId), index, "object", "");
}

/** What the panel says while a Studio trigger names an app and no kind of record. */
export const EVERY_KIND_NOTE =
  "No kind of record is chosen, so each kind in this app starts the workflow. Pick a kind to narrow it.";

/** What the member reads when a read of the app picker failed, and whether a retry can help. */
export interface PickerProblem {
  text: string;
  retry: boolean;
}

/**
 * One read of the picker. A 403 becomes the error of a 404, because
 * `useCachedResource` keeps only the message of an error, and no status.
 */
export async function pickerRead<T>(read: Promise<T>): Promise<T> {
  return read.catch((e: unknown) => {
    throw e instanceof PackageReadError && e.status === 403 ? new StudioOff() : e;
  });
}

/**
 * The words of a failed read, from its message. A 404 or a 403 is an answer,
 * so a retry never helps. Each other fault can pass.
 */
export function pickerProblem(what: "list" | "app", message: string): PickerProblem {
  if (message !== STUDIO_OFF) return { text: "Could not load your apps. Check the connection, then try again.", retry: true };
  return {
    text: what === "app"
      ? "This app is gone, or you cannot open it, so it starts nothing. Pick another app, or ask its owner to share it."
      : "You cannot open Studio apps. Ask an administrator of your organization for access.",
    retry: false,
  };
}

type PickOption = { value: string; label: string; hint?: string };

/** *options*, with a stored value that they do not hold, so the picker never hides it. */
function withStored(options: PickOption[], stored: string): PickOption[] {
  return stored && !options.some((o) => o.value === stored)
    ? [...options, { value: stored, label: `${stored} (not in your list)` }]
    : options;
}

/**
 * The options of the app picker of a Studio trigger. *storedLabel* names a
 * stored app that the list does not hold. The picker never shows an id.
 */
export function studioAppOptions(
  apps: readonly { id: string; name: string; mine?: boolean }[] | undefined,
  stored: string,
  storedLabel = "Your app",
): PickOption[] {
  const options: PickOption[] = [
    { value: "", label: "Any app" },
    ...(apps ?? []).map((a) => ({
      value: a.id, label: a.name || "App with no name", ...(a.mine === false ? { hint: "Installed" } : {}),
    })),
  ];
  return stored && !options.some((o) => o.value === stored)
    ? [...options, { value: stored, label: storedLabel }]
    : options;
}

/** The options of the picker of the kind of record: the objects of the app, by their labels. */
export function studioRecordOptions(
  objects: readonly { name: string; label?: string | null }[] | undefined,
  stored: string,
): PickOption[] {
  const any = { value: "", label: "Any kind of record" };
  if (!objects) return stored ? [any, { value: stored, label: stored }] : [any];
  return withStored([any, ...objects.map((o) => ({ value: o.name, label: o.label || o.name }))], stored);
}

/**
 * The list as the editor saves it. Each Studio filter value is trimmed, and an
 * empty value or an empty filter is left out. The gateway answers 422 for an
 * empty or untrimmed value, so the panel does not send one.
 */
export function cleanTriggers(triggers: TriggerSpec[]): TriggerSpec[] {
  return triggers.map((t) => {
    if (t.kind !== "event" || !t.config.filter) return t;
    const filter: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(t.config.filter as Record<string, unknown>)) {
      const s = typeof v === "string" ? v.trim() : v;
      if (s !== "" && s !== undefined && s !== null) filter[k] = s;
    }
    const config = { ...t.config };
    if (Object.keys(filter).length === 0) delete config.filter;
    else config.filter = filter;
    return { ...t, config };
  });
}

/**
 * The triggers that a save sends, or nothing. The gateway replaces them as a
 * whole, and it keeps the stored ones when the body has none. So an old tab, or
 * another member, that changed no trigger sends none, and a condition that
 * somebody set after this tab was opened stays.
 */
export const triggersToSave = (changed: boolean, triggers: TriggerSpec[]): { triggers?: TriggerSpec[] } =>
  changed ? { triggers: cleanTriggers(triggers) } : {};

/**
 * True when a save leaves no trigger change to save. A draft save sent no
 * triggers, and a trigger that changed while the save ran is still to save.
 * *now* is the newest list, or null when none changed since the page opened.
 */
export const triggersSaved = (sentThem: boolean, sent: TriggerSpec[], now: TriggerSpec[] | null): boolean =>
  sentThem && (now ?? sent) === sent;
