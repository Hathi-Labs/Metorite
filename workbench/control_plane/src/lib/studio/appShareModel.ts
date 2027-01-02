/**
 * The words of the tab "Who can open it" (WS-STU SHARE-3a-2a, task 6861). Pure, with no I/O.
 *
 * The server says each fact. `POST .../share/check` gives the card of one share or of one removal, and this file turns
 * each fact into one sentence. It decides no right and no reach. The chat says the same facts on the card of
 * `studio_app_people` (`studio_tools.py`), so a new fact goes in both.
 *
 * The reader runs a business and knows no software. So a sentence names a person, a team or a role, and never a key.
 *
 * A null fact means "not known". The app is paused then. No sentence reads a null as "no".
 *
 * A name comes from another person, so each one goes through `shown`. The page draws the result as text.
 *
 * Fence: `appShareModel.test.ts`.
 */
import { productName } from "@/lib/brand";

import type { SearchHit } from "@/components/ui/SearchPicker";
import { type Access, hasCapability } from "@/lib/access";
import type { DirectoryEntry } from "@/lib/rooms";

import { type Audience, type SharedPerson, PUBLISH_THEN_SHARE, ROLES_TAB, andList, personHits, roleName, shown } from "./appAccessModel";
import { dayText } from "./packageLifetime";

export type Act = "share" | "unshare";

/** How a person gets the app: with everyone, through a team, by the share, or in a way that the reader did not give. */
export interface Way {
  through: "org" | "group" | "share" | "other";
  team: string | null;
  version: number | null;
}

/** One person of a card, as the check answers. A null list and a null boolean are "not known". */
export interface CardPerson {
  email: string;
  name: string | null;
  hasStudio: boolean;
  guest: boolean;
  roles: readonly string[] | null;
  canSave: boolean | null;
  canDelete: boolean | null;
  /** No role changes a record for this person, because the app reads CRM records, tasks, another app or a connected service. */
  core: boolean;
  /** A share: the share is there already, the way of now, and the way after. */
  shared: boolean;
  opens: Way | null;
  gets: Way | null;
  /** A removal: the id for the path, if the account is active, the way that stays, and the roles that go. */
  id: string | null;
  active: boolean;
  keeps: Way | null;
  namedRole: boolean;
  lost: readonly string[] | null;
  back: readonly string[] | null;
}

/** The answer of the check for one person. `person` is null when nobody matches. */
export interface Card {
  act: Act;
  version: number | null;
  paused: boolean;
  hash: string | null;
  /** The app reads records of another app. False also for a gateway that does not say it. */
  readsApps: boolean;
  person: CardPerson | null;
}

// ── Reading an answer ──────────────────────────────────────────────────────

const HASH = /^[0-9a-f]{64}$/;
const WAYS = ["org", "group", "share", "other"];
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const text = (v: unknown): string | null => (typeof v === "string" ? v : null);
const whole = (v: unknown): number | null => (typeof v === "number" && Number.isInteger(v) ? v : null);
const names = (v: unknown): string[] | null => (Array.isArray(v) && v.every((x) => typeof x === "string") ? v : null);

/** A way of the server, null for no way, or undefined for a shape that does not read. */
function readWay(v: unknown): Way | null | undefined {
  if (v === null) return null;
  if (!isObject(v) || !WAYS.includes(String(v.through))) return undefined;
  return { through: v.through as Way["through"], team: text(v.team), version: whole(v.version) };
}

/** One person, or null when a fact is missing. A paused app knows no role and no right, so each one is null there. */
function readPerson(p: unknown, act: Act, paused: boolean): CardPerson | null {
  if (!isObject(p) || typeof p.email !== "string" || !p.email || typeof p.has_studio !== "boolean" || typeof p.guest !== "boolean") return null;
  const roles = names(p.roles);
  const lost = names(p.roles_lost);
  const back = names(p.roles_back);
  const rights = [p.can_save, p.can_delete];
  if (paused ? [p.roles, ...rights].some((v) => v !== null) : !roles || rights.some((v) => typeof v !== "boolean")) return null;
  const [opens, gets, keeps] = act === "share" ? [readWay(p.opens), readWay(p.gets), null] : [null, null, readWay(p.keeps)];
  if (opens === undefined || gets === undefined || keeps === undefined) return null;
  if (act === "share" ? typeof p.shared !== "boolean" || (!paused && gets === null)
    : typeof p.active !== "boolean" || typeof p.named_role !== "boolean" || !("user_id" in p) || (!paused && (!lost || !back))) return null;
  return {
    email: p.email, name: text(p.name), hasStudio: p.has_studio, guest: p.guest,
    roles: paused ? null : roles, canSave: paused ? null : p.can_save === true, canDelete: paused ? null : p.can_delete === true, core: p.core === true,
    shared: p.shared === true, opens, gets, id: text(p.user_id), active: act === "share" || p.active === true, keeps, namedRole: p.named_role === true,
    lost: paused ? null : lost, back: paused ? null : back,
  };
}

/** Read the answer of the check of ONE address. Null for a body that does not read, so no card shows a wrong fact. */
export function parseCheck(raw: unknown, act: Act): Card | null {
  if (!isObject(raw) || raw.act !== act || typeof raw.paused !== "boolean" || !Array.isArray(raw.asked) || raw.asked.length !== 1) return null;
  const [row] = raw.asked as unknown[];
  if (!isObject(row) || !Array.isArray(row.people)) return null;
  const base = { act, version: whole(raw.version), paused: raw.paused, readsApps: raw.reads_apps === true };
  if (row.result === "none") return { ...base, hash: null, person: null };
  const person = row.result === "one" && row.people.length === 1 ? readPerson(row.people[0], act, raw.paused) : null;
  if (!person || typeof raw.share_hash !== "string" || !HASH.test(raw.share_hash)) return null;
  return { ...base, hash: raw.share_hash, person };
}

// ── The names ──────────────────────────────────────────────────────────────

/** The name of a person, or the address of a person with no name. */
export const personName = (p: { name: string | null; email: string }): string => shown(p.name?.trim() || p.email);

/** The title of the card. */
export const cardTitle = (act: Act, name: string): string => (act === "share" ? `Share the app with ${name}?` : `Remove your share with ${name}?`);

/**
 * SHARE-3a-2e. `core` of a person is a fact about that person alone: with an older version of another app, one person cannot
 * change a record while the next one can. So the card of a person speaks of that person only. The chat says the same
 * (`studio_tools.py::_ppl_rights`), so a change goes in both.
 */
export const CORE_PERSON_LINE = "This person cannot add, change or delete records in this app, because it reads, or has read, records from outside the app.";
/** For a team or for everyone. `core` of the roles is the same for all people, so this sentence may speak of all. */
export const CORE_CARD_LINE = "Nobody but you can change records in this app, because it reads, or has read, records from outside the app.";
/** The app reads another app, and a role here opens nothing there. */
export const READS_APPS_LINE = "This app also shows records of another app. A person sees those screens only with access to that app too.";

export const teamName = (team: string | null): string => (team?.trim() ? (team === GONE_TEAM ? "a team that is gone" : `the team ${shown(team)}`) : "a team with no name");
/** The name that `audience._install_name` of the server gives for a team that is gone. It is no name, so "the team" does not go before it. */
const GONE_TEAM = "A team that is gone";

/** How a person gets the app, as the end of a sentence. */
function wayWords(way: Way, live: number | null): string {
  const how = way.through === "org" ? "with everyone in the company"
    : way.through === "group" ? `through ${teamName(way.team)}`
    : way.through === "share" ? "from you" : "in another way, which you did not give";
  return way.version !== null && live !== null && way.version !== live ? `${how}, at version ${way.version}. The newest version is ${live}.` : `${how}.`;
}

const rolesWords = (roles: readonly string[]): string => `the role${roles.length === 1 ? "" : "s"} ${andList(roles.map(roleName))}`;

// ── The facts of a card ────────────────────────────────────────────────────

/** One sentence of a card. `warn` is a fact that can surprise the reader. */
export interface Fact {
  words: string;
  warn?: boolean;
}

/**
 * What the person may do with the records. `on` says if the roles are on: null is not known, and then a card says nothing.
 * A person with no AI Studio can do nothing yet, so each right names that condition first.
 */
function rightsWords(p: CardPerson, on: boolean | null): Fact[] {
  if (p.roles === null || on === null) return [];
  if (!on) return [{ words: `${p.hasStudio ? "This person" : "With AI Studio, this person"} can look at the app. Only you can add, change or delete its records.` }];
  if (p.core) return [{ words: CORE_PERSON_LINE }, ...(p.roles.length > 0 ? [] : [{ words: `This person has no role, so some records can stay hidden. You give a role under "${ROLES_TAB}".` }])];
  if (p.roles.length === 0) {
    return [{ words: `This person has no role, so cannot add, change or delete records. Some records can stay hidden too. You give a role under "${ROLES_TAB}".` }];
  }
  const can = p.canSave && p.canDelete ? "can add, change and delete some records"
    : p.canSave ? "can add or change some records, but cannot delete any"
    : p.canDelete ? "can delete some records, but cannot add or change any" : "cannot add, change or delete records";
  return [{ words: `With ${p.hasStudio ? "" : "AI Studio and "}${rolesWords(p.roles)}, this person ${can}.` }];
}

/** Is there nothing to share, because the person has the share already? */
export const sharedAlready = (card: Card): boolean => card.act === "share" && card.person?.shared === true;

function shareFacts(p: CardPerson, card: Card, on: boolean | null): Fact[] {
  const out: Fact[] = [];
  if (!p.hasStudio) out.push({ words: "This person has no AI Studio, so cannot open the app yet. An admin of your company can give it.", warn: true });
  if (p.guest) out.push({ words: "This person is a guest in your company.", warn: true });
  if (card.paused) out.push({ words: "The app is paused, so nobody can use it now. What this person can do after the pause is not known yet.", warn: true });
  if (p.shared) return [...out, { words: "You share the app with this person already, so nothing changes." }];
  if (card.paused || !p.gets) return out;
  if (!p.opens) out.push({ words: p.hasStudio ? "This person does not have the app now. Your share gives it." : "Your share waits. It opens the app when this person has AI Studio." });
  else {
    // With no AI Studio the way is there, but it opens nothing yet. So no word says that the person has the app.
    out.push({ words: `${p.hasStudio ? "This person has the app already," : "When this person has AI Studio, the app opens"} ${wayWords(p.opens, card.version)}` });
    out.push(p.gets.through === "share" ? { words: p.hasStudio ? "After this, the person has the app from you." : "After this, it opens from your share." }
      : { words: "Your share changes nothing now, because that way comes first.", warn: true });
  }
  return [...out, ...rightsWords(p, on)];
}

const NO_STUDIO_NOW = "This person has no AI Studio, so cannot open the app now.";

function removeFacts(p: CardPerson, card: Card, on: boolean | null): Fact[] {
  const out: Fact[] = [];
  const lost = (p.lost ?? []).filter((r) => !p.back?.includes(r));
  const shut = p.active && !card.paused && !p.hasStudio;
  if (!p.active) out.push({ words: "This account is not active now. Your share goes." });
  else if (card.paused) out.push({ words: "The app is paused, so nobody can use it now. If this person keeps it after the pause is not known yet.", warn: true });
  else if (p.keeps) out.push({ words: `This person keeps the app ${wayWords(p.keeps, card.version)}` });
  else if (shut) out.push({ words: NO_STUDIO_NOW, warn: true }, { words: "Your share goes." });
  else out.push({ words: "This person cannot open the app any more." });
  if (shut && p.keeps) out.push({ words: NO_STUDIO_NOW, warn: true });
  // With the roles off, the card says no word about them. A person with a role to lose proves that they are on.
  if (on === false || (on === null && !p.lost?.length)) return out;
  if (p.active && !card.paused && p.lost?.length) out.push({ words: `This person loses ${rolesWords(p.lost)}.` });
  if (p.active && !card.paused && p.back?.length) out.push({ words: `If you share the app again, this person gets ${rolesWords(p.back)} back.` });
  // The entry by name always goes. When each lost role also comes from a team or from everyone, a new share brings the role
  // back, so a word about the entry would say the opposite.
  const allBack = p.active && !card.paused && !!p.lost?.length && lost.length === 0;
  if (p.namedRole && !allBack) {
    out.push({ words: lost.length > 0 && p.active && !card.paused ? `A new share does not bring back ${rolesWords(lost)}.`
      : "You gave this person a role by name. It goes too, and a new share does not bring it back." });
  }
  return out;
}

/** The sentences of a card, the most important one first. `on` says if the roles are on, or null when that is not known. */
export function cardFacts(card: Card, on: boolean | null): Fact[] {
  if (!card.person) return [];
  return card.act === "share" ? shareFacts(card.person, card, on) : removeFacts(card.person, card, on);
}

/** What is true of each share, under the facts of the person. */
export function cardNotes(card: Card): string[] {
  const quiet = `${productName()} sends no message about this.`;
  if (card.act === "unshare") return [quiet];
  if (sharedAlready(card)) return [];
  // For a paused app the way after the pause is not known, so no note promises a version.
  const front = card.person?.gets?.through !== "share";
  const who = card.person?.hasStudio === false ? "With AI Studio, this person" : "This person";
  return [
    ...(front ? [] : [`${who} gets each new version when you publish it. If a new version holds program code, somebody must approve it first. The app may not run for this person until then.`]),
    ...(card.readsApps ? [READS_APPS_LINE] : []),
    `${who} sees real records only, and not your sample rows.`,
    `${quiet} Tell this person yourself.`,
  ];
}

// ── The window ─────────────────────────────────────────────────────────────

/** The roles of the app: on, off, still loading, or a read that failed. */
export type RolesState = "loading" | "on" | "off" | "failed";

/** Are the roles on? Null while that is not known. */
export const rolesKnown = (roles: RolesState): boolean | null => (roles === "on" ? true : roles === "off" ? false : null);

/**
 * May the reader share? An admin role holds the right as a pattern, so `hasCapability` decides, and not the raw list. Before
 * the session answers it is true, so no word says that a right is missing. The server checks each act.
 */
export const mayShareApp = (access: Access): boolean => !access.authenticated || hasCapability(access, "studio:publish");

/** Does the window show the tab of the roles? With no right, the first tab says it once, and the other tab would say the same. */
export const showsRolesTab = (mayShare: boolean, roles: RolesState, data: Audience | null): boolean => mayShare && roles === "on" && data !== null;

/** Does the bar show the button? With the sharing on, always. Else when the roles are on. `on` is null while that is not known. */
export const buttonShows = (share: boolean, on: boolean | null): boolean => share || on === true;

/** The people that the field offers: not the reader, and not a person that the reader shares with already. */
export const shareHits = (entries: readonly DirectoryEntry[], data: Audience | null, me: string): SearchHit[] =>
  personHits(entries, [...(data?.people ?? []).filter((p) => p.mine).map((p) => p.email), me.trim().toLowerCase()]);

// ── The list of people ─────────────────────────────────────────────────────

/** The line under one name in the list. Null for a person who has the app from the share of the reader. */
export function personWords(p: SharedPerson): string | null {
  const other = p.mine ? "" : "Somebody else shared the app with this person, so you cannot take it back. ";
  const said = p.hidden === "no_studio" ? "Has no AI Studio, so cannot open the app."
    : !p.canUse ? "Cannot open the app now."
    : p.through === "org" ? "Has the app with everyone in the company too."
    : p.through === "group" ? `Has the app through ${teamName(p.team)} too.`
    : p.through === "copy" ? "Uses a private copy of the app." : "";
  return `${other}${said}`.trim() || null;
}

// ── The words of a step ────────────────────────────────────────────────────

export const MOVED_WORDS = "Something changed after you opened this, so nothing is done yet. Read it again.";
export const NOT_SHARED_YET_WORDS = "The connection dropped, and the app is not shared yet. Press Share to try again.";
export const NOT_REMOVED_YET_WORDS = "The connection dropped, and your share is still there. Press Remove to try again.";
export const NOTHING_SENT_WORDS = "The connection dropped, and nothing changed. Try again.";
export const UNSURE_SHARE_WORDS = "The connection dropped, so we do not know if the app is shared. Check it again.";
export const UNSURE_REMOVE_WORDS = "The connection dropped, so we do not know if your share is gone. Check it again.";
export const CHECK_FAILED_WORDS = "We could not read what this changes. Nothing changed. Try again.";
export const NOBODY_WORDS = "This person has no active account in your company, so you cannot share the app with them.";
export const NO_ACCOUNT_WORDS = "This account is not in your company any more, so your share opens nothing.";
export const YOURSELF_WORDS = "This is you, and you own the app. You need no share.";
export const OTHER_SHARER_WORDS = "Somebody else shared this app with this person already, so you cannot add your share.";
export const NO_COPY_WORDS = "Your own copy of this app is gone, so you cannot share it. Publish the app again. Then you can share it.";
export const PAUSED_FOR_YOU_WORDS = "Your own copy of this app is paused, so you cannot share it now.";
export const NOT_THERE_WORDS = "This app is not there any more, or it is not yours now. Close this window.";
export const LIST_OLD_WORDS = "The list below did not load again, so it can be old.";
export const LIST_FAILED_WORDS = "We could not load who can use this app.";
export const KEEP_FAILED_WORDS = "The end date is still there. Try again.";
export const RESTORE_FAILED_WORDS = "The restore did not work. Try again.";
/** Keep or Restore gave no answer, and no read says what stands. The button reads "Try again" beside it. */
export const UNSURE_FIX_WORDS = "The connection dropped, so we do not know if this worked. Try again.";
export const ASK_FAILED_WORDS = "We could not ask for the approval. Try again.";
export const CANNOT_ASK_WORDS = "Nobody can approve this version here. Ask the assistant in AI Studio what to change.";
export const KEPT_WORDS = "The end date is gone.";
export const RESTORED_WORDS = "The restore worked.";
export const LIFE_FAILED_WORDS = "We could not read if your own copy of this app is archived. Try again.";

/**
 * Does somebody else have the app in a way that is not the copy of the reader? Then the end date, the archive and the pause
 * of that copy say nothing about the app, so the words speak of "your own copy".
 */
export const hasOtherWays = (a: Pick<Audience, "installs" | "installsMore" | "copies">): boolean =>
  a.installs.some((i) => i.kind !== "private") || a.installsMore > 0 || a.copies > 0;

const copyName = (own: boolean): string => (own ? "Your own copy of this app" : "This app");

/** The copy of the reader ends on a date, so a share comes after "Keep". `own` is `hasOtherWays`. */
export function endsWords(endsAt: string | null, own = false, ended = false): string {
  const day = dayText(endsAt);
  return `${copyName(own)} ${day ? `${ended ? "ended" : "ends"} on ${day}.` : "has an end date."} Keep it first. Then you can share it.`;
}

/** The copy of the reader is archived, so a share comes after "Restore". */
export function archivedWords(until: string | null, own = false): string {
  const day = dayText(until);
  return `${copyName(own)} is archived, so ${own ? "you cannot share it" : "nobody can open it"}.${day ? ` You can restore it until ${day}.` : ""}`;
}

/** A version with code that nobody approved. `review` is the state of its review. */
export function approvalWords(version: number | null, review: string | null): string {
  const it = version === null ? "This version" : `Version ${version}`;
  if (review === "pending") return `${it} holds program code and waits for an approval. Another person with the right to publish apps must approve it. Then you can share the app.`;
  if (review === "rejected") return `${it} holds program code, and somebody refused it. Change the app and publish it again. Then ask for an approval.`;
  return `${it} holds program code, so another person with the right to publish apps must approve it first. Then you can share the app.`;
}
export const askedWords = (version: number | null): string =>
  `We asked for the approval of ${version === null ? "this version" : `version ${version}`}. Share the app when it is approved.`;

/** After a share. The card is the one that the reader agreed to. */
export function sharedWords(p: CardPerson): string {
  return `${personName(p)} has your share now. ${productName()} sent no message.${p.hasStudio ? "" : " An admin of your company must still give this person AI Studio."}`;
}

/** After a removal, and for a share that was gone already. */
export function removedWords(p: { name: string | null; email: string; keeps?: Way | null; hasStudio?: boolean }): string {
  return `Your share with ${personName(p)} is gone.${!p.keeps ? "" : ` This person still has the app in another way${p.hasStudio === false ? ", but has no AI Studio, so cannot open it now" : ""}.`}`;
}

/** What stands in the place of the field, from the audience. Null when the reader can share now. */
export interface Block {
  words: string;
  /** `read` reads the audience again. */
  offer: "keep" | "restore" | "read" | null;
}

/**
 * What stands in front of the next share, from the audience: a version, the own copy of the reader, and its end date.
 * `until` is there for an archived copy: the last day of a restore, or null with no date. "unknown" is a read that failed.
 */
export function blockOf(a: Pick<Audience, "liveVersion" | "installs" | "installsMore" | "copies">, archived: { until: string | null } | "unknown" | null): Block | null {
  if (a.liveVersion === null) return { words: PUBLISH_THEN_SHARE, offer: null };
  const own = a.installs.find((i) => i.kind === "private");
  if (!own && archived === "unknown") return { words: LIFE_FAILED_WORDS, offer: "read" };
  if (!own) return archived && archived !== "unknown" ? { words: archivedWords(archived.until, hasOtherWays(a)), offer: "restore" } : { words: NO_COPY_WORDS, offer: null };
  return own.endsAt === null ? null : { words: endsWords(own.endsAt, hasOtherWays(a), own.hidden === "ended"), offer: "keep" };
}
