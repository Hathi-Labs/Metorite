/**
 * The client and the flow of the dialog "Who can use this app" (WS-STU SHARE-1g-2, task 6601).
 *
 *   GET /api/studio/packages/{id}/audience              who has the app, and through which install
 *   GET /api/studio/packages/{id}/install/roles?scope=  the roles of one install, and what each opens
 *   PUT /api/studio/packages/{id}/install/roles         the whole map, with `based_on` of the read
 *
 * The share with people (SHARE-3a-2a) is in `appShare.ts`. It uses `ask` of this file.
 *
 * It sends no identity and no org: the proxy and the gateway take both from the session. Only the
 * owner of the app gets an answer.
 *
 * `rolesState` is the one read of the owner bar. The answer stays for the page, so the button asks
 * once, also when the bar moves on a phone. A 404 with no code means that the flag is off.
 *
 * `createRolesFlow` holds the changes of one install. The rules of a save:
 *
 * - Each save sends the hash of the list on the screen, and then shows the list of the server.
 * - A 409 reads again. The change of the owner stays, and "Try again" sends it on the new list.
 * - A 422 marks the name that the server refused.
 * - A 5xx or a lost answer can hide a save that worked. So the flow reads again and compares the
 *   list with the one that it sent. An equal list is a save.
 * - The server can save and then fail to read the facts. The screen keeps the list and says so.
 *
 * Fence: `appAccess.test.ts`. The words are in `appAccessModel.ts`.
 */
import { read } from "@/lib/dataCache";

import {
  type Audience, type Labels, type RoleChange, type RolesAnswer,
  EDITOR, andList, mapToSend, offersRole, openChanges, parseAudience, parseRoles, readLabels, roleName, sameMap,
} from "./appAccessModel";
import { getVersionManifest } from "./publish";

const PACKAGE_ID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

/** The answer of one call. `lost` is no answer, a 5xx, or a 200 that does not read: a save can stand. */
export type Answer<T> =
  | { kind: "ok"; data: T }
  | { kind: "off" | "gone" | "refused" | "signedOut" | "lost" }
  /** A 409. `code` names the reason. A code app that waits for an approval has the version and the state of its review. */
  | { kind: "changed"; code: string; version: number | null; review: string | null }
  | { kind: "invalid"; code: string; place: { role: string; position: number } | null };

/** Send one call and read its answer. The one map from a status of the gateway to a kind. */
export async function ask<T>(call: () => Promise<Response>, parse: (raw: unknown) => T | null): Promise<Answer<T>> {
  let res: Response;
  try {
    res = await call();
  } catch {
    return { kind: "lost" };
  }
  const body: unknown = await res.json().catch(() => null);
  if (res.ok) {
    const data = parse(body);
    return data === null ? { kind: "lost" } : { kind: "ok", data };
  }
  const detail = (body as { detail?: unknown } | null)?.detail;
  const about = (detail && typeof detail === "object" ? detail : {}) as {
    code?: unknown; place?: { role?: unknown; position?: unknown } | null; version?: unknown; review_status?: unknown;
  };
  const code = typeof about.code === "string" ? about.code : "";
  if (res.status === 404) return { kind: code === "install_not_found" ? "gone" : "off" };
  if (res.status === 401) return { kind: "signedOut" };
  if (res.status === 403) return { kind: "refused" };
  if (res.status === 409) {
    return { kind: "changed", code, version: typeof about.version === "number" ? about.version : null, review: typeof about.review_status === "string" ? about.review_status : null };
  }
  if (res.status < 500) {
    const { role, position } = about.place ?? {};
    return { kind: "invalid", code, place: typeof role === "string" && typeof position === "number" ? { role, position } : null };
  }
  return { kind: "lost" };
}

export function readRoles(pkg: string, scope: string, fetchImpl: typeof fetch = fetch): Promise<Answer<RolesAnswer>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/install/roles?scope=${encodeURIComponent(scope)}`, { cache: "no-store" }), parseRoles);
}

export function saveRoles(
  pkg: string, scope: string, map: Record<string, string[]>, basedOn: string, fetchImpl: typeof fetch = fetch,
): Promise<Answer<RolesAnswer>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/install/roles`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scope, role_map: map, based_on: basedOn }),
  }), parseRoles);
}

/** The audience. `after` is `nextAfter` of the page before, and no `after` is the first page. */
export function readAudience(pkg: string, fetchImpl: typeof fetch = fetch, after: string | null = null): Promise<Answer<Audience>> {
  return ask(() => (after === null
    ? fetchImpl(`/api/studio/packages/${pkg}/audience`, { cache: "no-store" })
    : fetchImpl(`/api/studio/packages/${pkg}/audience?after=${encodeURIComponent(after)}`, { cache: "no-store" })), parseAudience);
}

/**
 * Does the owner bar show the button? True for an answer, for an app with no private install and for a 403: the dialog
 * then says whom to ask. False for the plain 404 of a flag that is off. A failed read throws, and the next page asks again.
 */
export function rolesState(pkg: string, fetchImpl: typeof fetch = fetch): Promise<boolean> {
  if (!PACKAGE_ID.test(pkg)) return Promise.resolve(false);
  return read(`studio:app-access:${pkg}`, async () => {
    const got = await readRoles(pkg, "private", fetchImpl);
    if (got.kind !== "ok" && got.kind !== "off" && got.kind !== "gone" && got.kind !== "refused") throw new Error("The roles did not load.");
    return got.kind !== "off";
  }, { ttl: Infinity });
}

// ── The flow of one install ────────────────────────────────────────────────

export const CHANGED_WORDS = "Somebody changed this list after you opened it. This is the list now. Your change is not saved yet, so try again.";
export const SAME_CHANGE_WORDS = "Somebody made the same change before you. This is the list now.";
export const NOT_SAVED_WORDS = "The save did not work. Your choice is still here, so try again.";
/** After the owner takes one change back, the others still wait. */
export const WAITS_WORDS = "Another change is not saved yet.";
export const UNSURE_WORDS = "The connection dropped, so we do not know if your change is saved. Read the list again to see.";
export const REFUSED_WORDS = "You cannot give roles in this app. Ask an admin of your company for the right to publish apps.";
/** The same refusal in the window that also shares the app (SHARE-3a-2a). */
export const REFUSED_SHARE_WORDS = "You cannot share this app or give roles. Ask an admin of your company for the right to publish apps.";
/** The owner took a share back in this window, so the list of the roles is a new one. Nobody else changed it. */
export const OWN_CHANGE_WORDS = "This list is new, because you changed who has the app. Your last change here is not saved yet, so try again.";
export const SIGNED_OUT_WORDS = "You are signed out. Sign in again, then open this window.";
export const GONE_WORDS = "The app is not shared in this way any more. Close this window and open it again.";
/** A change of a role that the app does not offer any more: a newer version dropped it, or the reserved role writes nothing now. */
export const roleGoneWords = (roles: readonly string[]): string => (roles.length === 1
  ? roles[0] === EDITOR ? `The role ${roleName(EDITOR)} does nothing in the app now, so this change is not saved.` : `The role ${roleName(roles[0])} is no longer in the app, so this change is not saved.`
  : `The app does not offer the roles ${andList(roles.map(roleName))} any more, so these changes are not saved.`);
/** After a lost answer the change is not in the list. The save failed, or somebody took the change out again. The words are true for both, and for a removal. */
export const notThereWords = (changes: readonly RoleChange[]): string => (changes.length > 1
  ? changes.some((c) => c.act === "remove") ? "The list does not show your changes now. Try again to save them." : "Your changes are not in the list now. Try again to save them."
  : changes[0]?.act === "remove" ? "This name is still in the list. Try again to remove it." : "This name is not in the list now. Try again to add it.");
export const LOAD_WORDS = "The roles did not load.";
export const SAVED_WORDS = "Saved.";
export const NO_DETAILS_WORDS = "Saved. The details did not load.";
export const MARKED_WORDS = "Your change is not saved. Remove the marked name.";
export const FULL_WORDS = "Your change is not saved. The list is full, so remove a name first.";
/** The most names in the roles of one install (`package_host.store.MAX_MAP_SUBJECTS`). */
const MAX_NAMES = 200;

/** Why the server refused one name, by the code of the 422. */
const REFUSED_NAME: Readonly<Record<string, string>> = {
  not_a_member: "This person is not in your company. Remove the name.",
  unknown_group: "This team does not exist any more. Remove it.",
};
const REFUSED_NAME_OTHER = "This name cannot have a role. Remove it.";

export interface RolesView {
  phase: "loading" | "ready" | "stopped" | "error";
  /** The words of `stopped` and `error`. */
  words: string | null;
  answer: RolesAnswer | null;
  labels: Labels;
  /** The changes that no save holds yet, in order. */
  changes: readonly RoleChange[];
  busy: boolean;
  /** Why the last change is not saved, and the one next step. */
  problem: { words: string; next: "retry" | "read" | null } | null;
  notice: string | null;
  /** The role of the last change. The result shows in its card, where the owner looks. */
  role: string | null;
  /** The save worked, and the server could not read its facts. */
  noDetails: boolean;
  /** The words under a name that the server refused, by {@link markKey}. */
  marks: Readonly<Record<string, string>>;
  /** Each name that the page read or the owner picked, so a name stays when the facts do not load. */
  names: Readonly<Record<string, string>>;
}

export const markKey = (role: string, subject: string): string => `${role} ${subject}`;

export const FIRST_VIEW: RolesView = {
  phase: "loading", words: null, answer: null, labels: new Map(), changes: [], busy: false,
  problem: null, notice: null, role: null, noDetails: false, marks: {}, names: {},
};

export interface RolesFlow {
  view: () => RolesView;
  load: () => Promise<void>;
  add: (role: string, subject: string, name: string) => Promise<void>;
  /** Take a name out. A name that is not saved yet only leaves the screen. */
  remove: (role: string, subject: string) => Promise<void>;
  /** Drop a change that is not saved, so that no later save sends it. */
  cancel: (role: string, subject: string) => void;
  /** Send the changes again, on the list of now. */
  retry: () => Promise<void>;
  /** Read the list again, after a lost answer or a save with no facts. */
  readAgain: () => Promise<void>;
  /** Read the list again after an act of the owner in the other tab. It says nothing about somebody else. */
  refresh: () => Promise<void>;
  dispose: () => void;
}

const same = (a: RoleChange, b: RoleChange) => a.role === b.role && a.subject === b.subject;

export function createRolesFlow(
  pkg: string, scope: string, opts: { onChange: (v: RolesView) => void; fetchImpl?: typeof fetch; share?: boolean },
): RolesFlow {
  const fetchImpl: typeof fetch = opts.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  let view = FIRST_VIEW;
  let alive = true;
  /** The map of a save with a lost answer, until a read says if it stands. */
  let sent: Record<string, string[]> | null = null;
  let labelsOf: number | null = null;
  /** The owner changed the audience after the read of the list, so the hash on the screen can be old. */
  let old = false;
  /** Counts the saves and the reads of `refresh`, so an old answer never covers a newer one. */
  let reads = 0;

  const set = (patch: Partial<RolesView>) => {
    if (!alive) return;
    view = { ...view, ...patch };
    opts.onChange(view);
  };

  /** Show the list of the server. The labels come from the version of the answer. */
  async function show(answer: RolesAnswer, patch: Partial<RolesView>): Promise<void> {
    let labels = view.labels;
    if (answer.version !== null && answer.version !== labelsOf) {
      const found = await getVersionManifest(pkg, answer.version, fetchImpl).then((v) => readLabels(v.manifest), () => null);
      // With no labels the screen says the names of the server in words. The next answer asks again.
      labelsOf = found ? answer.version : null;
      labels = found ?? new Map();
    }
    const named = Object.entries(answer.reach ?? {}).flatMap(([s, r]) => (r.name ? [[s, r.name]] : []));
    set({ phase: "ready", words: null, answer, labels, noDetails: answer.can === null, names: { ...view.names, ...Object.fromEntries(named) }, ...patch });
  }

  /** The words of an answer that ends the dialog of this install. */
  const stopWords = (kind: Answer<never>["kind"]): string | null => (kind === "signedOut" ? SIGNED_OUT_WORDS : kind === "refused" ? (opts.share ? REFUSED_SHARE_WORDS : REFUSED_WORDS) : kind === "off" || kind === "gone" ? GONE_WORDS : null);

  /** Read the list after a save that did not end well. `lost` is the map of a save with no answer. */
  async function settle(lost: Record<string, string[]> | null): Promise<void> {
    let mine = old;
    old = false;
    const got = await readRoles(pkg, scope, fetchImpl);
    // The other tab can change the audience while this read runs. Then the list can be old already.
    mine ||= old;
    if (got.kind !== "ok") {
      old = mine;
      const words = stopWords(got.kind);
      if (words) set({ phase: "stopped", words, busy: false });
      else {
        sent = lost;
        set({ busy: false, problem: { words: lost ? UNSURE_WORDS : LOAD_WORDS, next: "read" }, notice: null });
      }
      return;
    }
    sent = null;
    if (lost && sameMap(lost, got.data.map)) {
      await show(got.data, { busy: false, changes: [], problem: null, marks: {}, notice: SAVED_WORDS });
      return;
    }
    const changes = openChanges(got.data, view.changes);
    // A newer version can drop the role of a change. No save takes that change, so it goes, and the words say so.
    const dropped = [...new Set(view.changes.map((c) => c.role).filter((role) => !offersRole(got.data, role)))];
    const words = [...(dropped.length > 0 ? [roleGoneWords(dropped)] : []), ...(changes.length > 0 ? [lost ? notThereWords(changes) : mine ? OWN_CHANGE_WORDS : CHANGED_WORDS] : [])];
    const problem = words.length > 0 ? { words: words.join(" "), next: changes.length > 0 ? "retry" as const : null } : null;
    // After a lost answer, each change is in the list, so the save stands, also when somebody else changed another name.
    await show(got.data, { busy: false, changes, problem, notice: problem ? null : lost ? SAVED_WORDS : SAME_CHANGE_WORDS });
  }

  async function save(changes: readonly RoleChange[]): Promise<void> {
    if (!view.answer || view.busy) return;
    if (old) set({ busy: true, problem: null, notice: null });
    // Another act can end while this read runs, so the mark goes before each read and not after it.
    for (let turn = 0; old && turn < 3; turn += 1) {
      // The read after an act in the other tab did not end. Read first, so the save does not meet its own 409.
      old = false;
      const got = await readRoles(pkg, scope, fetchImpl);
      if (got.kind !== "ok") {
        old = true;
        break;
      } else {
        await show(got.data, {});
        const gone = [...new Set(changes.map((c) => c.role).filter((role) => !offersRole(got.data, role)))];
        changes = changes.filter((c) => offersRole(got.data, c.role));
        if (changes.length === 0) return set({ busy: false, changes: [], problem: { words: roleGoneWords(gone), next: null } });
      }
    }
    const answer = view.answer;
    reads += 1;
    const map = mapToSend(answer, changes);
    set({ busy: true, changes, problem: null, notice: null, marks: {}, role: changes.at(-1)?.role ?? view.role });
    const got = await saveRoles(pkg, scope, map, answer.hash, fetchImpl);
    if (got.kind === "ok") {
      await show(got.data, { busy: false, changes: [], notice: SAVED_WORDS });
      // The other tab changed the audience while this save ran, so its hash can be old.
      if (old) await refresh();
    } else if (got.kind === "changed" || got.kind === "lost") {
      await settle(got.kind === "lost" ? map : null);
    } else if (got.kind === "invalid") {
      const { code, place } = got;
      const subject = place ? map[place.role]?.[place.position - 1] : undefined;
      const full = Object.values(map).reduce((n, who) => n + who.length, 0) > MAX_NAMES;
      set({
        busy: false,
        marks: place && subject ? { [markKey(place.role, subject)]: Object.hasOwn(REFUSED_NAME, code) ? REFUSED_NAME[code] : REFUSED_NAME_OTHER } : {},
        problem: subject ? { words: MARKED_WORDS, next: null } : { words: full ? FULL_WORDS : NOT_SAVED_WORDS, next: full ? null : "retry" },
      });
    } else {
      set({ phase: "stopped", words: stopWords(got.kind), busy: false });
    }
  }

  /** Take a change that is not saved off the screen. The other changes still wait, so their next step stays. */
  function drop(role: string, subject: string): void {
    const changes = view.changes.filter((c) => c.role !== role || c.subject !== subject);
    const marks = Object.fromEntries(Object.entries(view.marks).filter(([k]) => k !== markKey(role, subject)));
    set({ changes, marks, notice: null, role, problem: changes.length > 0 ? { words: WAITS_WORDS, next: "retry" } : null });
  }

  async function refresh(): Promise<void> {
    old = true;
    // A save, or a list that is not there: the next step of that one reads the list.
    if (view.busy || sent || view.phase !== "ready") return;
    const mine = ++reads;
    const got = await readRoles(pkg, scope, fetchImpl);
    // A newer read or a save started after this one. A failed read leaves the mark, so the next save reads first.
    if (got.kind !== "ok" || mine !== reads || view.busy || sent) return;
    old = false;
    const changes = openChanges(got.data, view.changes);
    await show(got.data, { changes, ...(changes.length === 0 ? { problem: null } : {}) });
  }

  return {
    view: () => view,
    refresh,
    dispose: () => { alive = false; },
    async load() {
      set({ phase: "loading", words: null });
      const got = await readRoles(pkg, scope, fetchImpl);
      if (got.kind === "ok") {
        await show(got.data, {});
        if (old) await refresh();
        return;
      }
      const words = stopWords(got.kind);
      set(words ? { phase: "stopped", words } : { phase: "error", words: LOAD_WORDS });
    },
    async add(role, subject, name) {
      if (view.busy || sent) return;
      const change: RoleChange = { act: "add", role, subject };
      set({ names: { ...view.names, [subject]: name } });
      await save([...view.changes.filter((c) => !same(c, change)), change]);
    },
    async remove(role, subject) {
      if (view.busy || sent || !view.answer) return;
      const change: RoleChange = { act: "remove", role, subject };
      const changes = view.changes.filter((c) => !same(c, change));
      if ((view.answer.map[role] ?? []).includes(subject)) return save([...changes, change]);
      drop(role, subject);
    },
    cancel: (role, subject) => { if (!view.busy && !sent) drop(role, subject); },
    async retry() {
      if (!sent) await save(view.changes);
    },
    async readAgain() {
      if (view.busy) return;
      const lost = sent;
      set({ busy: true, notice: null });
      if (lost || view.changes.length > 0) return settle(lost);
      const got = await readRoles(pkg, scope, fetchImpl);
      if (got.kind === "ok") return show(got.data, { busy: false, problem: null });
      const words = stopWords(got.kind);
      set(words ? { phase: "stopped", words, busy: false } : { busy: false, noDetails: view.noDetails });
    },
  };
}
