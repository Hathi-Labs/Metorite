/**
 * The client and the flow of the tab "Who can open it" (WS-STU SHARE-3a-2a, task 6861).
 *
 *   GET    /api/studio/packages/{id}/audience?after=          who has the app, 50 people on a page
 *   POST   /api/studio/packages/{id}/share/check              what one share or one removal does
 *   POST   /api/studio/packages/{id}/share                    the share, with the version and the hash of the check
 *   DELETE /api/studio/packages/{id}/share/{user_id}          the removal, with no address in the path
 *   POST   /api/studio/packages/{id}/versions/{n}/approval    ask for the approval of a version with code
 *
 * It sends no identity and no org: the proxy and the gateway take both from the session.
 *
 * The rules of an act:
 *
 * - Each act has two presses. The first one shows the card of the check. The second one sends the act.
 * - A share sends the version and the hash of the card on the screen. A 409 gives a NEW card, and nothing goes out
 *   again without a press.
 * - A removal has no hash in the DELETE. So the flow checks again first, and a card that changed shows again.
 * - A lost answer can hide an act that worked. The flow checks again and says what stands. It never sends again alone.
 * - One act runs at a time, so a second press sends nothing.
 * - After each act the flow reads the audience again, and `acts` goes up, so the other tab reads the roles again.
 *
 * A share with a team or with everyone is a step of this flow too, so one act runs at a time. `appPlace.ts` holds it.
 *
 * Fence: `appShare.test.ts`. The words are in `appShareModel.ts`.
 */
import { type Answer, REFUSED_SHARE_WORDS, SIGNED_OUT_WORDS, ask, readAudience } from "./appAccess";
import { type Audience, PUBLISH_THEN_SHARE } from "./appAccessModel";
import { type PlaceStep, createPlaceFlow } from "./appPlace";
import type { Place, PlaceAct } from "./appPlaceModel";
import {
  type Act, type Card, type CardPerson,
  ASK_FAILED_WORDS, CANNOT_ASK_WORDS, CHECK_FAILED_WORDS, KEEP_FAILED_WORDS, KEPT_WORDS, MOVED_WORDS, NOBODY_WORDS, NOTHING_SENT_WORDS,
  NOT_REMOVED_YET_WORDS, NOT_SHARED_YET_WORDS, NOT_THERE_WORDS, NO_ACCOUNT_WORDS, NO_COPY_WORDS, OTHER_SHARER_WORDS, PAUSED_FOR_YOU_WORDS, RESTORED_WORDS,
  RESTORE_FAILED_WORDS, UNSURE_FIX_WORDS, UNSURE_REMOVE_WORDS, UNSURE_SHARE_WORDS, YOURSELF_WORDS, approvalWords, archivedWords, askedWords, blockOf, endsWords, hasOtherWays,
  parseCheck, removedWords, sharedAlready, sharedWords,
} from "./appShareModel";
import { type LifetimeInstall, type LifetimeWrite, createLifetimeFlow, keepPackage, lifetimeChanged, parseInstall, restorePackage } from "./packageLifetime";

const JSON_HEAD = { "Content-Type": "application/json" };
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

export function checkShare(pkg: string, act: Act, email: string, fetchImpl: typeof fetch = fetch): Promise<Answer<Card>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/share/check`, {
    method: "POST", headers: JSON_HEAD, body: JSON.stringify({ act, people: [email] }),
  }), (raw) => parseCheck(raw, act));
}

export function sendShare(pkg: string, email: string, version: number, hash: string, fetchImpl: typeof fetch = fetch): Promise<Answer<true>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/share`, {
    method: "POST", headers: JSON_HEAD, body: JSON.stringify({ people: [email], version, share_hash: hash }),
  }), (raw) => (isObject(raw) && Array.isArray(raw.people) && raw.people.includes(email) ? true : null));
}

/** Take the share back. `user` is the id of the check, because a server logs each path. */
export function sendUnshare(pkg: string, user: string, fetchImpl: typeof fetch = fetch): Promise<Answer<{ removed: boolean }>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/share/${encodeURIComponent(user)}`, { method: "DELETE" }),
    (raw) => (isObject(raw) && typeof raw.removed === "boolean" ? { removed: raw.removed } : null));
}

export function askApproval(pkg: string, version: number, fetchImpl: typeof fetch = fetch): Promise<Answer<true>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/versions/${version}/approval`, { method: "POST" }), (raw) => (isObject(raw) ? true : null));
}

/** The own copy of the reader, or null for no copy. `getLifetime` gives one answer for "no copy" and for a read that failed. */
function readOwnCopy(pkg: string, fetchImpl: typeof fetch): Promise<Answer<{ install: LifetimeInstall | null }>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/lifetime`, { cache: "no-store" }), (raw) => {
    if (!isObject(raw) || !("install" in raw)) return null;
    const install = parseInstall(raw);
    return install || raw.install === null ? { install } : null;
  });
}

// ── The flow ───────────────────────────────────────────────────────────────

/** The person of an act, as the reader picked them. */
export interface Who {
  email: string;
  name: string | null;
}

export type Step =
  /** The field and the list. */
  | { kind: "pick" }
  | { kind: "checking"; act: Act; who: Who }
  /** The card. `lead` says why it shows again. */
  | { kind: "card"; act: Act; who: Who; card: Card; lead: string | null }
  /** A next step that reads again: after a lost answer (`settle`), or after a check that failed. */
  | { kind: "again"; act: Act; who: Who; words: string; settle: boolean }
  /** The server refuses the act. `offer` is the one thing that helps. */
  | { kind: "refused"; act: Act; who: Who; words: string; offer: "keep" | "restore" | "approval" | null; version: number | null }
  /** A team, or everyone in the company (SHARE-3a-2b). */
  | PlaceStep
  /** No act works any more in this window. */
  | { kind: "stopped"; words: string };

export interface ShareView {
  /** The last audience that read, or why there is none. */
  found: Answer<Audience> | null;
  /** The own copy of the reader is archived. `until` is the last day of a restore. "unknown": the read of that failed. */
  archived: { until: string | null } | "unknown" | null;
  /** The cursor of the page on the screen. */
  after: string | null;
  /** The last read failed, so the list on the screen can be old. */
  old: boolean;
  reading: boolean;
  /** An act, "Keep", "Restore" or an ask runs. */
  busy: boolean;
  step: Step;
  /** How many acts are done. The tab of the roles reads again when it goes up. */
  acts: number;
  /** What the last act did. */
  notice: string | null;
  /** Why "Keep", "Restore" or the ask did not work. */
  problem: string | null;
}

export const FIRST_SHARE_VIEW: ShareView = {
  found: null, archived: null, after: null, old: false, reading: true, busy: false, step: { kind: "pick" }, acts: 0, notice: null, problem: null,
};

export interface ShareFlow {
  view: () => ShareView;
  /** Read a page of the audience. With no cursor, the first one. */
  read: (after?: string | null) => Promise<void>;
  /** The first press: read what the act does, and show the card. */
  start: (act: Act, who: Who) => Promise<void>;
  /** The first press for a team or for everyone. */
  place: (act: PlaceAct, to: Place) => Promise<void>;
  /** The second press: send the act of the card. */
  press: () => Promise<void>;
  /** Read again after a lost answer or a failed check. */
  again: () => Promise<void>;
  fix: (offer: "keep" | "restore" | "approval") => Promise<void>;
  /** Leave the card. An act that runs cannot be left. */
  cancel: () => void;
  dispose: () => void;
}

const PICK: Step = { kind: "pick" };

export function createShareFlow(
  pkg: string, opts: { onChange: (v: ShareView) => void; fetchImpl?: typeof fetch },
): ShareFlow {
  const fetchImpl: typeof fetch = opts.fetchImpl ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  /** The last answer of Keep or Restore. The flow of the bar keeps the sentence only, and the status decides here too. */
  let wrote: LifetimeWrite = { kind: "ok" };
  const life = createLifetimeFlow(pkg, {
    onChange: () => {}, keep: async (p) => (wrote = await keepPackage(p, fetchImpl)), restore: async (p) => (wrote = await restorePackage(p, fetchImpl)),
  });
  let view = FIRST_SHARE_VIEW;
  let alive = true;
  /** The newest page read and the newest act. An answer of an older one changes nothing. */
  let page = 0;
  let job = 0;
  /** The page that the reader asked for last, so "Read again" reads that one. */
  let want: string | null = null;

  const set = (patch: Partial<ShareView>) => {
    if (!alive) return;
    view = { ...view, ...patch };
    opts.onChange(view);
  };

  /** The own copy of the reader, when the audience has none. An archived copy is not in the audience. */
  async function archivedNow(): Promise<ShareView["archived"]> {
    const got = await readOwnCopy(pkg, fetchImpl);
    if (got.kind !== "ok") return "unknown";
    if (!got.data.install) return null;
    // A copy in another state came back after the read of the audience. A new read shows it.
    return got.data.install.state === "archived" ? { until: got.data.install.restore_until } : "unknown";
  }

  /** Does the app reach people in a way that is not the own copy? With no audience that is not known, and the words name the copy. */
  const others = (): boolean => view.found?.kind !== "ok" || hasOtherWays(view.found.data);

  async function read(after: string | null = want): Promise<void> {
    const mine = ++page;
    want = after;
    set({ reading: true });
    let got = await readAudience(pkg, fetchImpl, after);
    let at = after;
    // The person of the cursor left, or the last person of the page has no share now. The first page always reads.
    if (after !== null && (got.kind === "invalid" || (got.kind === "ok" && got.data.people.length === 0))) {
      if (mine !== page) return;
      at = null;
      got = await readAudience(pkg, fetchImpl, null);
    }
    const lost = got.kind === "lost" || got.kind === "changed" || got.kind === "invalid";
    const bare = got.kind === "ok" && got.data.liveVersion !== null && !got.data.installs.some((i) => i.kind === "private");
    const archived = bare ? await archivedNow() : null;
    if (mine !== page) return;
    if (lost && view.found?.kind === "ok") return set({ reading: false, old: true });
    want = at;
    // This read says what stands, so "we do not know" is not true any more.
    const problem = view.problem === UNSURE_FIX_WORDS && archived !== "unknown" ? null : view.problem;
    set({ found: got, archived, after: at, old: false, reading: false, problem });
  }

  /** The step after an answer that is no card. */
  async function refuse(got: Exclude<Answer<unknown>, { kind: "ok" }>, act: Act, who: Who): Promise<Step> {
    const no = (words: string, offer: "keep" | "restore" | "approval" | null = null, version: number | null = null): Step =>
      ({ kind: "refused", act, who, words, offer, version });
    const again = (words: string): Step => ({ kind: "again", act, who, words, settle: false });
    if (got.kind === "refused") return { kind: "stopped", words: REFUSED_SHARE_WORDS };
    if (got.kind === "signedOut") return { kind: "stopped", words: SIGNED_OUT_WORDS };
    if (got.kind === "off" || got.kind === "gone") return { kind: "stopped", words: NOT_THERE_WORDS };
    if (got.kind === "invalid") return got.code === "own_address" ? no(YOURSELF_WORDS) : got.code === "not_a_member" ? no(NOBODY_WORDS) : again(CHECK_FAILED_WORDS);
    if (got.kind !== "changed") return again(CHECK_FAILED_WORDS);
    switch (got.code) {
      case "not_kept": {
        const own = view.found?.kind === "ok" ? view.found.data.installs.find((i) => i.kind === "private") : undefined;
        return no(endsWords(own?.endsAt ?? null, others(), own?.hidden === "ended"), "keep");
      }
      case "not_active": {
        const copy = await readOwnCopy(pkg, fetchImpl);
        if (copy.kind !== "ok") return copy.kind === "changed" ? again(CHECK_FAILED_WORDS) : refuse(copy, act, who);
        if (!copy.data.install) return no(NO_COPY_WORDS);
        if (copy.data.install.state === "archived") return no(archivedWords(copy.data.install.restore_until, others()), "restore");
        return copy.data.install.state === "paused" ? no(PAUSED_FOR_YOU_WORDS) : again(CHECK_FAILED_WORDS);
      }
      case "not_published":
      case "draft": return no(PUBLISH_THEN_SHARE);
      case "private_only": return no(NO_COPY_WORDS);
      case "approval_required":
        return no(approvalWords(got.version, got.review), got.version === null || got.review === "pending" || got.review === "rejected" ? null : "approval", got.version);
      case "shared_by_another_owner": return no(OTHER_SHARER_WORDS);
      case "version_changed":
      case "consent_changed": return again(MOVED_WORDS);
      default: return again(CHECK_FAILED_WORDS);
    }
  }

  /**
   * Keep or Restore did not answer well. Read what stands: a lost answer can hide a write that worked, and another tab can be
   * first. True when the copy has the state that the press asks for. Else the view says why not.
   */
  async function stands(offer: "keep" | "restore"): Promise<boolean> {
    const status = wrote.kind === "error" ? wrote.status : 0;
    const shut = ({ 401: "signedOut", 403: "refused", 404: "gone" } as const)[status];
    // `act` and `who` are for a card only, and these three answers stop the window.
    if (shut) { set({ busy: false, step: await refuse({ kind: shut }, "share", { email: "", name: null }) }); return false; }
    await read();
    const now = view.found?.kind === "ok" && !view.old ? view.found.data : null;
    const own = now?.installs.find((i) => i.kind === "private");
    if (own && (offer === "restore" || own.endsAt === null)) {
      lifetimeChanged(pkg);
      return true;
    }
    const why = status > 0 && status < 500 ? life.state().problem : null;
    // Nothing read the state, so no word says that the press failed. The refusal of the server is a fact.
    const blind = !now || view.archived === "unknown";
    const same = blind || blockOf(now, view.archived)?.offer === offer;
    // Something else stands now, for example an app with no copy. The block of the list says it.
    set(same ? { busy: false, problem: why ?? (blind ? UNSURE_FIX_WORDS : offer === "keep" ? KEEP_FAILED_WORDS : RESTORE_FAILED_WORDS) } : { busy: false, step: PICK });
    return false;
  }

  /** The act stands. Say it, and read what it changed. */
  async function done(act: Act, who: Who, person: CardPerson | null): Promise<void> {
    set({ busy: false, step: PICK, acts: view.acts + 1, problem: null, notice: act === "share" && person ? sharedWords(person) : removedWords(person ?? who) });
    if (alive) await read();
  }

  const placed = createPlaceFlow(pkg, {
    fetchImpl,
    audience: () => (view.found?.kind === "ok" ? view.found.data : null),
    async reread() {
      await read();
      return view.found?.kind === "ok" && !view.old ? view.found.data : null;
    },
    step: () => (view.step.kind === "place" ? view.step : null),
    show: (step, busy) => set({ step, busy, notice: null, problem: null }),
    stop: (words) => set({ busy: false, step: { kind: "stopped", words } }),
    // The list reads first, and the card stays busy. Else the row of a place that went shows again with a Remove
    // that works, and the roles of that place read once more and find nothing.
    async done(words) {
      set({ busy: true, problem: null });
      if (alive) await read();
      set({ busy: false, step: PICK, notice: words, acts: view.acts + 1 });
    },
  });

  /** Read what the act does now, and show it. `lead` says why a card shows again. */
  async function check(act: Act, who: Who, lead: string | null): Promise<void> {
    const mine = ++job;
    set({ step: { kind: "checking", act, who }, busy: false, notice: null, problem: null });
    const got = await checkShare(pkg, act, who.email, fetchImpl);
    if (mine !== job) return;
    if (got.kind === "ok" && got.data.person) return set({ step: { kind: "card", act, who, card: got.data, lead } });
    // Nobody has a share to take back: another tab or another session did it already.
    if (got.kind === "ok" && act === "unshare") return done(act, who, null);
    const step = got.kind === "ok" ? { kind: "refused" as const, act, who, words: NOBODY_WORDS, offer: null, version: null } : await refuse(got, act, who);
    if (mine === job) set({ step });
  }

  /** After a lost answer: read if the act stands. The flow sends nothing here. */
  async function settle(act: Act, who: Who, person: CardPerson | null): Promise<void> {
    const got = await checkShare(pkg, act, who.email, fetchImpl);
    if (got.kind === "ok") {
      const now = got.data.person;
      if (act === "share" && now?.shared) return done(act, who, now);
      if (act === "unshare" && !now) return done(act, who, person);
      if (now) return set({ busy: false, step: { kind: "card", act, who, card: got.data, lead: act === "share" ? NOT_SHARED_YET_WORDS : NOT_REMOVED_YET_WORDS } });
      return set({ busy: false, step: { kind: "refused", act, who, words: NOBODY_WORDS, offer: null, version: null } });
    }
    if (got.kind === "lost") return set({ busy: false, step: { kind: "again", act, who, words: act === "share" ? UNSURE_SHARE_WORDS : UNSURE_REMOVE_WORDS, settle: true } });
    set({ busy: false, step: await refuse(got, act, who) });
  }

  async function share(who: Who, card: Card, person: CardPerson): Promise<void> {
    if (card.version === null || card.hash === null) return;
    set({ busy: true });
    const got = await sendShare(pkg, person.email, card.version, card.hash, fetchImpl);
    if (got.kind === "ok") return done("share", who, person);
    if (got.kind === "lost") return settle("share", who, person);
    if (got.kind === "changed" && (got.code === "version_changed" || got.code === "consent_changed")) return check("share", who, MOVED_WORDS);
    set({ busy: false, step: await refuse(got, "share", who) });
  }

  async function unshare(who: Who, card: Card, person: CardPerson): Promise<void> {
    set({ busy: true });
    // The DELETE takes no hash. So the card on the screen must be the card of now.
    const now = await checkShare(pkg, "unshare", person.email, fetchImpl);
    if (now.kind === "lost") return set({ busy: false, step: { kind: "card", act: "unshare", who, card, lead: NOTHING_SENT_WORDS } });
    if (now.kind !== "ok") return set({ busy: false, step: await refuse(now, "unshare", who) });
    if (!now.data.person) return done("unshare", who, null);
    if (now.data.hash !== card.hash) {
      return set({ busy: false, step: { kind: "card", act: "unshare", who, card: now.data, lead: MOVED_WORDS } });
    }
    // A share with an address that no member has. The path takes an id only.
    if (now.data.person.id === null) return set({ busy: false, step: { kind: "refused", act: "unshare", who, words: NO_ACCOUNT_WORDS, offer: null, version: null } });
    const got = await sendUnshare(pkg, now.data.person.id, fetchImpl);
    if (got.kind === "ok") return done("unshare", who, got.data.removed ? now.data.person : null);
    if (got.kind === "lost") return settle("unshare", who, person);
    set({ busy: false, step: await refuse(got, "unshare", who) });
  }

  /** Ask for the approval of the version that a team waits for. */
  async function askForPlace(step: PlaceStep, version: number): Promise<void> {
    const got = await askApproval(pkg, version, fetchImpl);
    if (got.kind === "lost") return set({ busy: false, problem: ASK_FAILED_WORDS });
    // Somebody approved it while the words were on the screen.
    if (got.kind === "changed" && got.review === "approved") return placed.open(step.act, step.to);
    if (got.kind === "refused" || got.kind === "signedOut") return set({ busy: false, step: { kind: "stopped", words: got.kind === "refused" ? REFUSED_SHARE_WORDS : SIGNED_OUT_WORDS } });
    if (got.kind === "off" || got.kind === "gone") return set({ busy: false, step: { kind: "stopped", words: NOT_THERE_WORDS } });
    const words = got.kind === "ok" ? askedWords(version) : got.kind === "changed" && got.review === "rejected" ? approvalWords(version, "rejected") : CANNOT_ASK_WORDS;
    set({ busy: false, step: { ...step, words, offer: null } });
  }

  return {
    view: () => view,
    dispose: () => { alive = false; placed.leave(); },
    read: (after) => read(after === undefined ? want : after),
    async start(act, who) {
      if (view.busy || view.step.kind !== "pick") return;
      await check(act, who, null);
    },
    async place(act, to) {
      if (view.busy || view.step.kind !== "pick") return;
      await placed.open(act, to);
    },
    async press() {
      const { step } = view;
      if (!view.busy && step.kind === "place") return placed.press();
      if (view.busy || step.kind !== "card" || !step.card.person || sharedAlready(step.card)) return;
      await (step.act === "share" ? share : unshare)(step.who, step.card, step.card.person);
    },
    async again() {
      const { step } = view;
      if (!view.busy && step.kind === "place") return placed.again();
      if (view.busy || step.kind !== "again") return;
      if (!step.settle) return check(step.act, step.who, null);
      set({ busy: true });
      await settle(step.act, step.who, null);
    },
    async fix(offer) {
      if (view.busy) return;
      const { step } = view;
      set({ busy: true, problem: null, notice: null });
      if (offer === "approval") {
        if (step.kind === "place" && step.version !== null) return askForPlace(step, step.version);
        if (step.kind !== "refused" || step.version === null) return set({ busy: false });
        const { version, act, who } = step;
        const got = await askApproval(pkg, version, fetchImpl);
        if (got.kind === "lost") return set({ busy: false, problem: ASK_FAILED_WORDS });
        if (got.kind !== "ok" && got.kind !== "changed" && got.kind !== "invalid") return set({ busy: false, step: await refuse(got, act, who) });
        // Somebody approved it while the words were on the screen.
        if (got.kind === "changed" && got.review === "approved") return check(act, who, null);
        const words = got.kind === "ok" ? askedWords(version) : got.kind === "changed" && got.review === "rejected" ? approvalWords(version, "rejected") : CANNOT_ASK_WORDS;
        return set({ busy: false, step: { ...step, words, offer: null } });
      }
      if (!(await life.press(offer)) && !(await stands(offer))) return;
      if (offer === "keep" && step.kind === "refused") {
        await Promise.all([check(step.act, step.who, null), read()]);
        return;
      }
      // Read first. Else the act ends beside a button that the read then takes away, and the focus goes with it.
      await read();
      set({ busy: false, step: PICK, notice: offer === "keep" ? KEPT_WORDS : RESTORED_WORDS });
    },
    cancel() {
      if (view.busy) return;
      job += 1;
      placed.leave();
      set({ step: PICK, notice: null, problem: null });
    },
  };
}
