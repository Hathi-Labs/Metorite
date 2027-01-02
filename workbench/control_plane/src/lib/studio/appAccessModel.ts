/**
 * The words of the dialog "Who can use this app" (WS-STU SHARE-1g-2, task 6601,
 * `ai_studio_rows/SHARE-1g-2.md`). Pure, with no I/O.
 *
 * The server says each fact: `can` is what a role opens, `reach` is who gets it, and `hidden_reason`
 * is why an install does not count. This file turns a fact into a sentence. It decides no right and
 * no reach. A reason that it does not know gives a plain sentence, and never the raw word.
 *
 * The reader runs a business and knows no software. So a sentence names a label and never a key.
 *
 * A name comes from another person, and a label from the text of an app. So each one goes through
 * `visibleText`, which shows a hidden character as a mark. The page draws the result as text.
 *
 * Fence: `appAccessModel.test.ts`.
 */
import type { SearchHit } from "@/components/ui/SearchPicker";
import type { DirectoryEntry } from "@/lib/rooms";

import { visibleText } from "./mcpToolsModel";
import { type MemberCan, type ObjectCan, mayRead } from "./memberCan";

/** The reserved role that writes each object with no roles of its own (`acb_common.studio_access.EDITOR`). */
export const EDITOR = "+editor";
/** The subject for each person of the company. */
export const EVERYONE = "org";

export type RoleMap = Readonly<Record<string, readonly string[]>>;

/** What one role opens on one object: `can` of the server, with the person field of the row rule. */
export interface RoleObject extends ObjectCan {
  unread: readonly string[];
  where: string | null;
  /** The object whose save writes these records too, as its lines. Absent when no save of the role does (SHARE-1c-3b). */
  inside?: { object: string; verbs: readonly string[] };
}

/** If one subject gets its role, and why not. A person has `studio`. A team and `org` have the counts. */
export interface Reach {
  name: string | null;
  opens: boolean;
  reason: string | null;
  studio: boolean | null;
  gets: number | null;
  people: number | null;
}

/** The answer of the roles route. The four facts are null when the server saved and could not read them. */
export interface RolesAnswer {
  scope: string;
  version: number | null;
  roles: readonly string[];
  map: RoleMap;
  hash: string;
  gone: readonly string[];
  can: Readonly<Record<string, Readonly<Record<string, RoleObject>>>> | null;
  core: boolean | null;
  changed: readonly string[] | null;
  reach: Readonly<Record<string, Reach>> | null;
}

/** One way that the app reaches people: a row of `installs` of the audience route. */
export interface Install {
  kind: "org" | "group" | "private";
  scope: string;
  name: string | null;
  version: number | null;
  older: boolean;
  hidden: string | null;
  /** The end date, or null for an install that stays. */
  endsAt: string | null;
}

/** One person of a share, on the page that the server sent. */
export interface SharedPerson {
  id: string;
  email: string;
  name: string | null;
  /** The share is from the reader. False for the share of somebody else, which only that person takes back. */
  mine: boolean;
  canUse: boolean;
  /** `org`, `group`, `copy`, or null for the share itself. */
  through: string | null;
  team: string | null;
  hidden: string | null;
}

export interface Audience {
  liveVersion: number | null;
  words: readonly string[];
  installs: readonly Install[];
  installsMore: number;
  paused: boolean;
  people: readonly SharedPerson[];
  /** The people after this page, and the cursor that reads them. */
  peopleMore: number;
  nextAfter: string | null;
  /** The people who use the app only through a private copy, and the people of a share whose account is not active. */
  copies: number;
  noAccess: number;
}

/** The label of each object and field of one version, and if the object has roles of its own. */
export type Labels = ReadonlyMap<string, { label: string; restricted: boolean; fields: ReadonlyMap<string, string> }>;

// ── Reading an answer ──────────────────────────────────────────────────────

const HASH = /^[0-9a-f]{64}$/;
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const texts = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
const text = (v: unknown): string | null => (typeof v === "string" ? v : null);
const count = (v: unknown): number | null => (typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : null);

function each<T>(raw: Record<string, unknown>, one: (v: Record<string, unknown>) => T): Record<string, T> {
  return Object.fromEntries(Object.entries(raw).map(([k, v]) => [k, one(isObject(v) ? v : {})]));
}

const readObject = (o: Record<string, unknown>): RoleObject => ({
  verbs: texts(o.verbs), closed: texts(o.closed), unread: texts(o.unread), noNew: texts(o.no_new), where: text(o.where),
  ...(o.changed === null || o.changed === "read" || o.changed === "write" ? { changed: o.changed } : {}),
  ...(isObject(o.inside) && typeof o.inside.object === "string" ? { inside: { object: o.inside.object, verbs: texts(o.inside.verbs) } } : {}),
});

const readReach = (o: Record<string, unknown>): Reach => ({
  name: text(o.name), opens: o.opens === true, reason: text(o.reason),
  studio: typeof o.studio === "boolean" ? o.studio : null, gets: count(o.gets), people: count(o.people),
});

/** Read the answer of the roles route. Null for a body that does not read. */
export function parseRoles(raw: unknown): RolesAnswer | null {
  if (!isObject(raw) || !isObject(raw.role_map) || typeof raw.map_hash !== "string" || !HASH.test(raw.map_hash)) return null;
  // One rule for the four: a save that could not read its facts gives null for each.
  const whole = isObject(raw.can) && isObject(raw.reach) && Array.isArray(raw.changed) && typeof raw.core === "boolean";
  return {
    scope: String(raw.scope ?? ""), version: count(raw.version), roles: texts(raw.roles),
    map: Object.fromEntries(Object.entries(raw.role_map).map(([role, who]) => [role, texts(who)])),
    hash: raw.map_hash, gone: texts(raw.gone),
    can: whole ? each(raw.can as Record<string, unknown>, (role) => each(role, readObject)) : null,
    core: whole ? (raw.core as boolean) : null,
    changed: whole ? texts(raw.changed) : null,
    reach: whole ? each(raw.reach as Record<string, unknown>, readReach) : null,
  };
}

/** Read the answer of the audience route. The installs that count now come first. Null for a body that does not read. */
export function parseAudience(raw: unknown): Audience | null {
  if (!isObject(raw) || !Array.isArray(raw.installs)) return null;
  const installs = raw.installs.filter(isObject).flatMap((i): Install[] => {
    const kind = i.scope_kind;
    if ((kind !== "org" && kind !== "group" && kind !== "private") || typeof i.scope !== "string") return [];
    return [{
      kind, scope: i.scope, name: text(i.name), version: count(i.version), older: i.older_version === true,
      hidden: i.shows_now === true ? null : text(i.hidden_reason) ?? "not_live", endsAt: text(i.ends_at),
    }];
  });
  return {
    liveVersion: count(raw.live_version), words: texts(raw.words).map(shown),
    installs: [...installs.filter((i) => !i.hidden), ...installs.filter((i) => i.hidden)],
    installsMore: count(raw.installs_more) ?? 0,
    paused: raw.paused === true,
    people: (Array.isArray(raw.people) ? raw.people.filter(isObject) : []).flatMap((p): SharedPerson[] => (
      typeof p.user_id !== "string" || typeof p.email !== "string" ? [] : [{
        id: p.user_id, email: p.email, name: text(p.name), mine: p.shared_by_you === true, canUse: p.can_use === true,
        through: text(p.through), team: text(p.through_team), hidden: text(p.hidden_reason),
      }])),
    peopleMore: count(raw.people_more) ?? 0, nextAfter: text(raw.next_after), copies: count(raw.private_copies) ?? 0, noAccess: count(raw.people_without_access) ?? 0,
  };
}

/** The labels of the manifest of one version. An object with `access` gives its records to roles only. */
export function readLabels(manifest: unknown): Labels {
  const objects = isObject(manifest) && Array.isArray(manifest.objects) ? manifest.objects.filter(isObject) : [];
  return new Map(objects.filter((o) => typeof o.name === "string").map((o) => {
    const fields = Array.isArray(o.fields) ? o.fields.filter(isObject).filter((f) => typeof f.key === "string") : [];
    return [String(o.name), {
      label: labelOf(o.label, String(o.name)), restricted: o.access !== undefined && o.access !== null,
      fields: new Map(fields.map((f) => [String(f.key), labelOf(f.label, String(f.key))])),
    }];
  }));
}

// ── Names ──────────────────────────────────────────────────────────────────

/** Text of another person, with a mark for each character that a reader cannot see. */
export const shown = (raw: string): string => visibleText(raw).text;

/** A key in words: `site_lead` gives "Site lead". */
function inWords(key: string): string {
  const words = shown(key).replace(/_/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

const labelOf = (label: unknown, key: string): string =>
  (typeof label === "string" && label.trim() ? shown(label.trim()) : inWords(key));

/** The name of a role. The reserved role has the name that the share card of the chat gives it. */
export const roleName = (role: string): string => (role === EDITOR ? "App editor" : inWords(role));

export type SubjectKind = "everyone" | "team" | "person";
export const kindOf = (subject: string): SubjectKind =>
  (subject === EVERYONE ? "everyone" : subject.startsWith("group:") ? "team" : "person");

/** Everyone, as a place that the app goes to. */
export const EVERYONE_PLACE = "Everyone in the company";
export const EVERYONE_LABEL = "Everyone who has this app";

/** The name of a subject, and the line beside it: the address of a person, or the short name of a team. */
export function subjectName(subject: string, name: string | null | undefined): { name: string; detail: string | null } {
  const kind = kindOf(subject);
  if (kind === "everyone") return { name: EVERYONE_LABEL, detail: null };
  // The directory gives the address as the name of a person who has none.
  const own = name?.trim() && name.trim().toLowerCase() !== subject ? shown(name.trim()) : null;
  if (kind === "person") return own ? { name: own, detail: shown(subject) } : { name: shown(subject), detail: null };
  const slug = shown(subject.slice("group:".length));
  return { name: own ?? inWords(slug), detail: `Team: ${slug}` };
}

// ── What a role opens ──────────────────────────────────────────────────────

/** "a", "a and b", "a, b and c". */
export const andList = (parts: readonly string[]): string =>
  (parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`);

const VERB_WORDS: readonly (readonly [string, string])[] = [["create", "add"], ["update", "change"], ["delete", "delete"]];

/**
 * What the role `can` do with one object: the acts, then the limits in one sentence. Null when it opens nothing.
 * ⚠️ A person with two roles can do more than each role alone. So each limit speaks of this role alone, in the words of
 * the card of the chat (`studio_tools.py::_rol_opens`). A change goes in both.
 * With `core`, no role changes a record, and {@link CORE_LINE} says so once. "This role alone cannot" then hints at another role that can.
 */
function objectWords(name: string, one: RoleObject, labels: Labels, core: boolean): string | null {
  const fields = labels.get(name)?.fields ?? new Map<string, string>();
  const who: { owner: false; can: MemberCan } = { owner: false, can: { [name]: one } };
  const words = (verbs: readonly string[]) => VERB_WORDS.filter(([verb]) => verbs.includes(verb)).map(([, word]) => word);
  const acts = words(one.verbs);
  const reads = mayRead(who, name, [...fields.keys()]);
  // A line object can have no act of its own, and a save of the record that holds it still writes it.
  const within = one.inside && one.inside.verbs.some((v) => !one.verbs.includes(v)) ? one.inside : null;
  if (!reads && acts.length === 0 && !within) return null;
  // No act is open because the version moved, and not because of the role. So no role helps.
  const stopped = acts.length === 0 && !within && one.changed === "write";
  const own = [...(reads ? ["see"] : []), ...acts];
  const said = [
    ...(own.length > 0 ? [`Can ${andList(own)}.`] : []),
    ...(within ? [`Can ${andList(words(within.verbs))} these records inside ${labels.get(within.object)?.label ?? inWords(within.object)}.`] : []),
    ...(stopped ? ["A newer version of the app stops the changes now."] : []),
  ];
  const label = (key: string) => fields.get(key) ?? inWords(key);
  const limits = [
    ...(acts.length === 0 && !within && !stopped && !core ? ["cannot change records"] : []),
    ...(reads && one.unread.length > 0 ? [`does not show ${andList(one.unread.map(label))}`] : []),
    ...(one.where ? [`opens only the records where ${label(one.where)} is the person with the role`] : []),
  ];
  return [...said, ...(limits.length > 0 ? [`This role alone ${[limits.slice(0, -1).join(", "), limits[limits.length - 1]].filter(Boolean).join(", and ")}.`] : [])].join(" ");
}

export interface RoleWords {
  /** One row for each object that the role opens. */
  rows: { object: string; label: string; words: string }[];
  /** A sentence under the rows, or in their place. */
  note: string | null;
}

/** What `role` opens, from `can` of the server. Null while the facts are not there. */
export function roleWords(role: string, answer: RolesAnswer, labels: Labels): RoleWords | null {
  const can = answer.can?.[role];
  if (!answer.can) return null;
  const rows: RoleWords["rows"] = [];
  const shut: string[] = [];
  for (const [object, one] of Object.entries(can ?? {})) {
    const about = labels.get(object);
    const label = about?.label ?? inWords(object);
    // The section says that these stop, so no role says "does not open" for them.
    if (answer.changed?.includes(object)) continue;
    // Each role adds something to its own kind of object only. The section says who sees the open ones.
    if (about && about.restricted === (role === EDITOR)) continue;
    const words = objectWords(object, one, labels, answer.core === true);
    if (words) rows.push({ object, label, words });
    else shut.push(label);
  }
  if (rows.length === 0) return { rows, note: "This role does nothing in the app now." };
  return { rows, note: shut.length > 0 ? `This role alone does not open ${andList(shut)}.` : null };
}

const writes = (one: RoleObject): boolean => VERB_WORDS.some(([verb]) => one.verbs.includes(verb));

/**
 * The roles that the dialog shows, in the order of the server. The reserved role shows only when the server says that
 * it writes something, or when somebody holds it. So the owner never gives a role that changes nothing.
 */
export function shownRoles(answer: RolesAnswer): string[] {
  return answer.roles.filter((role) => role !== EDITOR || (answer.map[role]?.length ?? 0) > 0
    || !answer.can || Object.values(answer.can[role] ?? {}).some(writes));
}

/** The reason holds for CRM records, tasks, another app and a connected service (`viewer.copy_rule`). The server does not say which one. */
export const CORE_LINE = "Nobody but you can change records in this app, because it reads, or has read, records from outside the app.";

export const PUBLISH_FIRST = "Publish the app first. Then you can give people a role.";
export const NOT_SHARED = "The app is not shared with anybody now, so there is no role to give.";

/** SHARE-3a-2a. The names of the two tabs. The words of one tab send the reader to the other one by its name. */
export const OPEN_TAB = "Who can open it";
export const ROLES_TAB = "What they can do";
/** The next step of a role that waits for a share, in the window that has the share. */
export const SHARE_THERE = `Share it under "${OPEN_TAB}".`;
export const PUBLISH_THEN_SHARE = "Publish the app first. Then you can share it.";

/** The sentences over the roles of one install: who sees records with no role, a CRM app, and the rules that stopped. */
export function sectionWords(answer: RolesAnswer, labels: Labels, share = false): string[] {
  if (!answer.can) return [];
  if (answer.version === null) return [share ? PUBLISH_THEN_SHARE : PUBLISH_FIRST];
  // An object in `changed` opens for no member, so the sentence of the change is the only true one.
  const known = [...labels].filter(([name]) => !answer.changed?.includes(name)).map(([, o]) => o);
  const closed = known.filter((o) => o.restricted).map((o) => o.label);
  const open = known.filter((o) => !o.restricted).map((o) => o.label);
  const stopped = (answer.changed ?? []).map((o) => labels.get(o)?.label ?? inWords(o));
  // The server says if the reserved role writes something in this version.
  const edits = Object.values(answer.can[EDITOR] ?? {}).some(writes);
  const out: string[] = [];
  if (answer.core) out.push(CORE_LINE);
  if (closed.length > 0) {
    out.push(`People with no role here do not see these records: ${closed.join(", ")}.${answer.core ? " A role still decides what a person sees." : ""}`);
  }
  if (open.length > 0) {
    out.push(`Everyone who has the app sees ${closed.length + stopped.length > 0 ? `these records: ${open.join(", ")}` : "its records"}.`
      + (edits ? ` To add or change them, a person needs the role ${roleName(EDITOR)}.` : ""));
  }
  if (stopped.length > 0) {
    out.push(`Nobody but you can open these records now: ${stopped.join(", ")}. A newer version of the app has other rules `
      + "for them, and the people here do not have that version yet.");
  }
  return out;
}

// ── Who gets a role ────────────────────────────────────────────────────────

/** Why an install does not count now, from `hidden_reason` of the server. */
const HIDDEN: Readonly<Record<string, string>> = {
  another_install_in_front: "The roles here do not count now. These people get the app in another way that comes first, and the roles there count.",
  app_paused: "The app is paused, so nobody can use it now. The roles here count again after the pause.",
  install_paused: "The app is paused here, so the roles here do not count now.",
  ended: "The end date here passed, so the roles here do not count now.",
  team_gone: "This team does not exist any more, so the roles here do nothing.",
  not_published: "The app is not published yet, so nobody else can use it.",
};
export const HIDDEN_OTHER = "The roles here do not count now.";
export const installHiddenWords = (reason: string): string => (Object.hasOwn(HIDDEN, reason) ? HIDDEN[reason] : HIDDEN_OTHER);

/**
 * Why a role does nothing: the words for one person, for a team or a company with more than one person, and for a team of
 * one. ⚠️ `another_install_in_front` can win at exactly half (`audience.role_reach`), so it says "at least half". The
 * other two win only over half.
 */
const WHY: Readonly<Record<string, readonly [person: string, crowd: string, one?: string]>> = {
  no_share: ["You have not shared the app with this person, so the role does nothing now. It starts when you share it.",
    "You have not shared the app with most of them. The role starts for a person when you share it with that person.",
    "You have not shared the app with that person. The role starts when you share it."],
  not_in_team: ["Is not in the team that has the app here, so the role does nothing.", "Most of them are not in the team that has the app here.",
    "That person is not in the team that has the app here."],
  another_install_in_front: ["Gets the app in another way that comes first, so the roles there count and not this one.",
    "At least half of them get the app in another way that comes first, and the roles there count.",
    "That person gets the app in another way that comes first, and the roles there count."],
  no_studio: ["Has no AI Studio, so this person cannot open the app.", "The ones who have the app here have no AI Studio, so they cannot open it.",
    "That person has no AI Studio, so cannot open the app."],
  not_active: ["This account is not active, so the role does nothing.", "These accounts are not active."],
  owner: ["This is you. You own the app, so you can do everything in it and need no role.", ""],
  no_people: ["", "Nobody else in this team has an active account."],
  team_gone: ["This team does not exist any more.", "This team does not exist any more."],
  app_paused: ["The app is paused now.", "The app is paused now."],
  install_paused: ["The app is paused here now.", "The app is paused here now."],
  ended: ["The end date here passed.", "The end date here passed."],
  not_live: ["The app does not run here now.", "The app does not run here now."],
};
const WHY_OTHER = "The role does nothing now.";
const whyOf = ([person, many, one]: readonly [string, string, string?], crowd: boolean, people: number | null): string =>
  (!crowd ? person : people === 1 && one ? one : many);

/** What the owner reads under one name. `good` is a role that counts. Null when there is nothing to say. With `share`, a missing share names its tab. */
export function reachWords(subject: string, reach: Reach | undefined, share = false): { words: string; good: boolean } | null {
  const said = reachSaid(subject, reach);
  return said && share && reach?.reason === "no_share" ? { ...said, words: `${said.words} ${SHARE_THERE}` } : said;
}

function reachSaid(subject: string, reach: Reach | undefined): { words: string; good: boolean } | null {
  if (!reach) return null;
  const crowd = kindOf(subject) !== "person";
  const why = reach.reason !== null && Object.hasOwn(WHY, reach.reason) ? whyOf(WHY[reach.reason], crowd, reach.people) || WHY_OTHER : WHY_OTHER;
  if (!crowd) {
    if (reach.opens) return null;
    const studio = reach.studio === false && reach.reason !== "no_studio" ? " This person also has no AI Studio, and needs it to open the app." : "";
    return { words: `${why}${studio}`, good: false };
  }
  // The reason of the team says it all: there is nobody to count.
  if (reach.reason === "team_gone" || (reach.reason === "no_people" && subject !== EVERYONE)) return { words: why, good: false };
  if (reach.reason === "no_people") return { words: "Nobody else in the company has an active account.", good: false };
  const { gets, people } = reach;
  const counted = gets === null || people === null ? "" : `${gets} of ${people} ${people === 1 ? "person" : "people"} ${people === 1 || gets === 1 ? "gets" : "get"} this role.`;
  const rest = gets !== null && people !== null && gets < people ? " It does nothing for the others now." : "";
  return reach.opens ? (counted ? { words: `${counted}${rest}`, good: true } : null) : { words: `${counted} ${why}`.trim(), good: false };
}

// ── The search of people and teams ─────────────────────────────────────────

/** The hits of one search: "Everyone who has this app" first, then the directory, without the ones who have the role. */
export function roleHits(entries: readonly DirectoryEntry[], query: string, current: readonly string[]): SearchHit[] {
  const out: SearchHit[] = [];
  if (!current.includes(EVERYONE) && EVERYONE_LABEL.toLowerCase().includes(query.trim().toLowerCase())) {
    out.push({ id: EVERYONE, name: EVERYONE_LABEL, hint: "Each person who has the app now or gets it later" });
  }
  return [...out, ...directoryHits(entries, current)];
}

/** The people of the directory, without `current`. A team and everyone have a field of their own ({@link placeHits}). */
export const personHits = (entries: readonly DirectoryEntry[], current: readonly string[]): SearchHit[] =>
  directoryHits(entries.filter((e) => e.kind === "person"), current);

/** Everyone in the company and the teams, without the ones of `current` (SHARE-3a-2b). */
export function placeHits(entries: readonly DirectoryEntry[], query: string, current: readonly string[]): SearchHit[] {
  const all = !current.includes(EVERYONE) && EVERYONE_PLACE.toLowerCase().includes(query.trim().toLowerCase())
    ? [{ id: EVERYONE, name: EVERYONE_PLACE, hint: "Each person of the company, also the ones who join later" }] : [];
  return [...all, ...directoryHits(entries.filter((e) => e.kind === "group"), current)];
}

function directoryHits(entries: readonly DirectoryEntry[], current: readonly string[]): SearchHit[] {
  const seen = new Set(current);
  const out: SearchHit[] = [];
  for (const e of entries) {
    const id = (e.subject ?? "").trim().toLowerCase();
    if (!id || id === EVERYONE || seen.has(id) || (e.kind === "group") !== id.startsWith("group:")) continue;
    seen.add(id);
    const { name, detail } = subjectName(id, e.displayName);
    const size = e.kind === "group" && typeof e.memberCount === "number" ? `, ${e.memberCount} ${e.memberCount === 1 ? "person" : "people"}` : "";
    out.push({ id, name, ...(detail ? { hint: `${detail}${size}` } : {}) });
  }
  return out;
}

// ── A change of the list ───────────────────────────────────────────────────

/** One change that the owner made: a subject gets the role, or loses it. */
export interface RoleChange {
  act: "add" | "remove";
  role: string;
  subject: string;
}

/** `map` in the form of the server: lower case, sorted, each subject once, and no role with an empty list. */
export function serverForm(map: RoleMap): Record<string, string[]> {
  return Object.fromEntries(Object.keys(map).sort()
    .map((role): [string, string[]] => [role, [...new Set(map[role].map((s) => s.trim().toLowerCase()))].sort()])
    .filter(([, who]) => who.length > 0));
}

export const sameMap = (a: RoleMap, b: RoleMap): boolean => JSON.stringify(serverForm(a)) === JSON.stringify(serverForm(b));

/** Can the owner give or take `role` here? The app has it, and its card shows. The reserved role loses its card when it writes nothing. */
export const offersRole = (answer: RolesAnswer, role: string): boolean => shownRoles(answer).includes(role);

/** The map that a save sends: the list of the server with the changes, and without the roles that are gone. A change of a role that the app does not have stays out too. */
export function mapToSend(answer: RolesAnswer, changes: readonly RoleChange[]): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const [role, who] of Object.entries(answer.map)) if (!answer.gone.includes(role)) out[role] = [...who];
  for (const { act, role, subject } of changes) {
    if (!offersRole(answer, role)) continue;
    const who = (out[role] ?? []).filter((s) => s !== subject);
    out[role] = act === "add" ? [...who, subject] : who;
  }
  return Object.fromEntries(Object.entries(out).filter(([, who]) => who.length > 0));
}

/** The changes that `answer` does not hold yet. A change of a role that the app does not have any more is none, because no save takes it. */
export const openChanges = (answer: RolesAnswer, changes: readonly RoleChange[]): RoleChange[] =>
  changes.filter((c) => offersRole(answer, c.role) && (answer.map[c.role] ?? []).includes(c.subject) === (c.act === "remove"));

/** One name under a role. `change` is a change of it that is not saved. */
export interface RoleEntry {
  subject: string;
  change: RoleChange["act"] | null;
}

/** The names under `role`: the list of the server, then each name that waits for a save. */
export function entriesOf(role: string, answer: RolesAnswer, changes: readonly RoleChange[]): RoleEntry[] {
  const mine = openChanges(answer, changes).filter((c) => c.role === role);
  return [
    ...(answer.map[role] ?? []).map((subject) => ({ subject, change: mine.some((c) => c.subject === subject) ? "remove" as const : null })),
    ...mine.filter((c) => c.act === "add").map((c) => ({ subject: c.subject, change: "add" as const })),
  ];
}
