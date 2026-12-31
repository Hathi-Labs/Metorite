/**
 * The words of a share with a team or with everyone in the company (WS-STU SHARE-3a-2b, task 6862). Pure, with no I/O.
 *
 * The reader runs a business and knows no software. So a sentence names a team or a role, and never an install.
 * The server says each fact: the audience has the ways and why one does not count, and the roles route has the roles.
 * This file gives no count of the people who lose a role, because no route gives one.
 *
 * Fence: `appPlaceModel.test.ts`.
 */
import { productName } from "@/lib/brand";

import { type Audience, type Install, type RolesAnswer, EVERYONE, ROLES_TAB, andList, roleName } from "./appAccessModel";
import { type Fact, CORE_CARD_LINE, READS_APPS_LINE, teamName } from "./appShareModel";
import type { ConsentAnswer } from "./installConsent";

export type PlaceAct = "add" | "update" | "remove";

/** Where the app goes: `org` for everyone, or `group:<slug>` for a team. */
export interface Place {
  scope: string;
  name: string | null;
}

/** One way that the app reaches people, with the roles that somebody has there. */
export interface RoleWay {
  scope: string;
  roles: readonly string[];
  name: string | null;
}

const isAll = (p: Pick<Place, "scope">): boolean => p.scope === EVERYONE;

/** The place inside a sentence. */
export const placeName = (p: Place): string => (isAll(p) ? "everyone in the company" : teamName(p.name));
/** The same at the start of a sentence, and as the name of a row. */
export const placeLabel = (p: Place): string => placeName(p).replace(/^./, (c) => c.toUpperCase());

export function placeTitle(act: PlaceAct, p: Place): string {
  if (act === "add") return `Share the app with ${placeName(p)}?`;
  if (act === "update") return `Update the app for ${placeName(p)}?`;
  return isAll(p) ? "Stop the share with everyone in the company?" : `Remove the app from ${placeName(p)}?`;
}

export const PLACE_BUTTON: Readonly<Record<PlaceAct, string>> = { add: "Share", update: "Update", remove: "Remove" };

const FRONT = "another_install_in_front";
/** The ways of the list: everyone, then each team. */
export const placesOf = (a: Pick<Audience, "installs">): Install[] => a.installs.filter((i) => i.kind !== "private").sort((x, y) => Number(y.kind === "org") - Number(x.kind === "org"));
const orgOf = (a: Pick<Audience, "installs">): Install | undefined => a.installs.find((i) => i.kind === "org");
/**
 * A pause of the app hides each other reason but `team_gone`, so in a paused app the server does not say which way is in
 * front. The order is then the one of after the pause. An end date that passed still counts, and only the date tells it.
 */
const waitsForPause = (i: Install): boolean => i.hidden === "app_paused" && !(i.endsAt !== null && Date.parse(i.endsAt) <= Date.now());
/** Does everyone have the app, now or after the pause, so that a team changes nothing? */
const allFirst = (a: Pick<Audience, "installs">): boolean => {
  const org = orgOf(a);
  return org !== undefined && (org.hidden === null || waitsForPause(org));
};
/** Does this way count again when everyone has the app no more? */
const isBehind = (i: Install): boolean => i.hidden === FRONT || waitsForPause(i);

/**
 * The ways whose roles the card must name, before the flow reads them. Everyone comes before each team and each share. A
 * team comes before the shares. An update moves no person, so it needs none.
 */
export function waysToRead(act: PlaceAct, p: Place, a: Pick<Audience, "installs">): Install[] {
  if (act === "update") return [];
  const own = a.installs.filter((i) => i.scope === p.scope);
  const others = a.installs.filter((i) => i.scope !== p.scope);
  // A team that is gone holds no person, so its roles stop for nobody.
  if (act === "add") return isAll(p) ? others.filter((i) => i.hidden !== "team_gone") : others.filter((i) => i.kind === "private");
  return [...own, ...(isAll(p) ? others.filter(isBehind) : [])];
}

/** The roles that somebody has in one way. */
export const heldRoles = (r: RolesAnswer): string[] => r.roles.filter((role) => (r.map[role]?.length ?? 0) > 0);

const rolesText = (roles: readonly string[]): string => `the role${roles.length === 1 ? "" : "s"} ${andList(roles.map(roleName))}`;
const whoHas = (w: RoleWay): string => (w.scope === "private" ? "The people you share with" : placeLabel(w));

export const stopWords = (p: Place): string =>
  `These roles stop for people who get the app through ${isAll(p) ? "Everyone" : placeName(p)}. Give the roles again.`;

export interface PlaceFacts {
  /** The roles are on. Null while that is not known, and then no sentence speaks of a role. */
  rolesOn: boolean | null;
  ways: readonly RoleWay[];
  /** Nobody but the owner changes records in this app. The server says it for all people at once (`copy_rule(...).closed`), and not for one person. */
  core: boolean;
  /** The terms, for an add and an update. */
  answer: ConsentAnswer | null;
}

/** Does the place hold the newest version already? Then there is nothing to press. */
export const placeDone = (answer: ConsentAnswer | null): boolean => answer !== null && answer.installed_version === answer.version;

function addFacts(p: Place, a: Audience, f: PlaceFacts): Fact[] {
  const out: Fact[] = [];
  if (a.paused) out.push({ words: isAll(p) ? "The app is paused, so nobody can use it now, and you cannot share it with everyone until it starts again." : "The app is paused, so nobody can use it now.", warn: true });
  if (!isAll(p) && allFirst(a)) {
    return [...out, { words: "Everyone in the company has the app already, and that way comes first. So this changes nothing for the team now.", warn: true }];
  }
  out.push({ words: isAll(p) ? "Each person of the company who has AI Studio gets the app, also a person who joins later." : "Each person of this team who has AI Studio gets the app, also a person who joins the team later." });
  if (f.rolesOn !== true) return out;
  const held = f.ways.filter((w) => w.roles.length > 0);
  out.push(...held.map((w) => ({ words: `${whoHas(w)} ${w.scope === "private" ? "have" : "has"} ${rolesText(w.roles)}.` })));
  if (held.length > 0) out.push({ words: stopWords(p), warn: true });
  if (f.core) return [...out, { words: CORE_CARD_LINE }];
  out.push({ words: `${isAll(p) ? "Everyone starts" : "A new team starts"} with no roles, so ${isAll(p) ? "nobody but you" : "the team"} ${isAll(p) ? "can" : "cannot"} add, change or delete records yet. You give a role under "${ROLES_TAB}".` });
  return out;
}

function removeFacts(p: Place, a: Audience, f: PlaceFacts): Fact[] {
  const out: Fact[] = [];
  const own = a.installs.find((i) => i.scope === p.scope);
  if (own?.hidden === "team_gone") out.push({ words: "This team does not exist any more, so nobody loses the app." });
  else if (!isAll(p) && allFirst(a)) out.push({ words: "Everyone in the company has the app, so the people of this team keep it." });
  else out.push({ words: `${isAll(p) ? "People" : "People of this team"} who have the app in no other way cannot open it any more.`, warn: true });
  if (isAll(p)) {
    const again = a.paused ? "again after the pause" : "again";
    const teams = a.installs.filter((x) => x.kind === "group" && isBehind(x));
    for (const i of teams) {
      const roles = f.ways.find((w) => w.scope === i.scope)?.roles ?? [];
      const at = i.older && i.version !== null ? `, at version ${i.version}` : "";
      out.push({ words: `${placeLabel(i)} has the app in its own way ${again}${at}${f.rolesOn !== true ? "" : roles.length > 0 ? `, with ${rolesText(roles)}` : ", with no roles"}.` });
    }
    const share = f.ways.find((w) => w.scope === "private");
    if (a.people.length + a.peopleMore > 0 && a.installs.some((x) => x.kind === "private" && isBehind(x))) {
      const as = f.rolesOn === true && share && share.roles.length > 0 ? `, with ${rolesText(share.roles)}` : "";
      // A team comes before a share, so a person of a team gets the app, and the roles, from the team.
      out.push({ words: teams.length === 0 ? `The people you share with keep the app from your share${as}.`
        : `The people you share with who are in no team with the app keep it from your share${as}. The others get the app through their team${f.rolesOn === true ? ", with the roles of the team only" : ""}.` });
    }
  }
  const mine = f.ways.find((w) => w.scope === p.scope)?.roles ?? [];
  if (f.rolesOn === true && mine.length > 0) out.push({ words: `The list of ${rolesText(mine)} here goes too. A new share does not bring it back.`, warn: true });
  out.push({ words: "The records of the app stay." });
  return out;
}

/** The sentences of a card, the most important one first. */
export function placeFacts(act: PlaceAct, p: Place, a: Audience, f: PlaceFacts): Fact[] {
  if (act === "remove") return removeFacts(p, a, f);
  if (placeDone(f.answer)) return [{ words: `${placeLabel(p)} has version ${f.answer?.version} already, which is the newest one. Nothing changes.` }];
  if (act === "add") return addFacts(p, a, f);
  const from = f.answer?.installed_version;
  return [
    ...(a.paused ? [{ words: "The app is paused, so nobody can use it now.", warn: true }] : []),
    { words: `${placeLabel(p)} goes${typeof from === "number" ? ` from version ${from}` : ""} to version ${f.answer?.version}.` },
    ...(f.answer?.widens?.length === 0 ? [{ words: "The new version asks for nothing more." }] : []),
  ];
}

/**
 * SHARE-3a-2e. When a team or the company gets a new version. A plain publish moves no such install. A publish that also
 * moves the data moves each one that has another version (`packages.py::_move_installs`), and so does a restore that makes an
 * old version live again. The chat says the same two sentences (`studio_tools.py::_PPL_DATA_MOVE`), so a change goes in both.
 */
export const laterWords = (p: Place, version: number | null | undefined): string =>
  `When you publish a new version, ${placeName(p)} stays on version ${version} until you press Update here. `
  + `But a publish that also moves the data of the app gives ${placeName(p)} the new version at once. A restore of a backup from an older version does this too.`;

/** What is true of each act, under the facts. */
export function placeNotes(act: PlaceAct, p: Place, answer: ConsentAnswer | null): string[] {
  const quiet = `${productName()} sends no message about this.`;
  if (act !== "add") return placeDone(answer) ? [] : [quiet];
  if (placeDone(answer)) return [];
  const reads = answer?.consent.app_reads;
  return [
    laterWords(p, answer?.version),
    ...(Array.isArray(reads) && reads.length > 0 ? [READS_APPS_LINE] : []),
    quiet,
  ];
}

// ── The list ───────────────────────────────────────────────────────────────

/** Why a way does not count now, from `hidden_reason` of the server. */
const HIDDEN: Readonly<Record<string, string>> = {
  [FRONT]: "Everyone in the company has the app, so this way does not count now.",
  app_paused: "The app is paused, so nobody can use it now.",
  install_paused: "The app is paused here now.",
  ended: "The end date here passed.",
  team_gone: "This team does not exist any more.",
  not_published: "The app is not published yet.",
};

/** The line under one place in the list, or null. */
export function placeRowWords(i: Install, live: number | null): string | null {
  const why = i.hidden === null ? "" : Object.hasOwn(HIDDEN, i.hidden) ? HIDDEN[i.hidden] : "Does not count now.";
  const old = i.older && i.version !== null && live !== null ? `Has version ${i.version}. The newest version is ${live}.` : "";
  return `${why} ${old}`.trim() || null;
}

/** Can the place take the newest version? A team that is gone can only go. */
export const mayUpdate = (i: Install): boolean => i.older && i.hidden !== "team_gone";

// ── The words of a step ────────────────────────────────────────────────────

export const TEAM_GONE_WORDS = "This team does not exist any more, so you cannot share the app with it.";
export const PLACE_LOST_WORDS: Readonly<Record<PlaceAct, string>> = {
  add: "The connection dropped, and the app is not shared yet. Press Share to try again.",
  update: "The connection dropped, and the version is still the old one. Press Update to try again.",
  remove: "The connection dropped, and the app is still shared here. Press Remove to try again.",
};
export const PLACE_UNSURE_WORDS = "The connection dropped, so we do not know if this worked. Check it again.";

/** A share that waits for a review. An approval installs nothing by itself, so the words name the next step. */
export const pendingWords = (act: PlaceAct, p: Place, version: number | null): string =>
  `Nothing changed yet. ${version === null ? "This version" : `Version ${version}`} waits for a review, and another person with the right to publish apps must approve it. After that, come back here and ${act === "update" ? "press Update again" : `share the app with ${placeName(p)} again`}.`;

/** After an act that worked. */
export function placeDoneWords(act: PlaceAct, p: Place, version: number | null): string {
  if (act === "add") return `${placeLabel(p)} has the app now. ${productName()} sent no message.`;
  if (act === "update") return `${placeLabel(p)} has ${version === null ? "the newest version" : `version ${version}`} now.`;
  return isAll(p) ? "The share with everyone in the company is gone." : `The share with ${placeName(p)} is gone.`;
}
