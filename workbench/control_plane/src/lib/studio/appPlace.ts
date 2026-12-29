/**
 * The flow of a share with a team or with everyone in the company (WS-STU SHARE-3a-2b, task 6862).
 *
 *   GET    /api/studio/packages/{id}/install/consent?scope=   the terms of an add and of an update
 *   POST   /api/studio/packages/{id}/install                  the add and the update, with the hash of the terms
 *   DELETE /api/studio/packages/{id}/install                  the removal, with the scope in the body
 *   GET    /api/studio/packages/{id}/install/roles?scope=     the roles that the card names
 *
 * It is a part of `createShareFlow` (`appShare.ts`), so the window runs ONE act at a time, of a person or of a place. The
 * terms and the POST are those of `createInstallFlow`, the one install flow of the workbench.
 *
 * The rules of an act:
 *
 * - Each act has two presses. The first one reads, and shows the card. The second one sends.
 * - The POST carries the hash of the terms on the screen. A 409 shows the new terms, and nothing goes out without a press.
 * - A role that the card cannot read stops the card. It never says "no roles" for a read that failed.
 * - A lost answer can hide an act that worked. The flow reads what stands, and it sends nothing.
 *
 * Fence: `appPlace.test.ts`. The words are in `appPlaceModel.ts`.
 */
import { type Answer, REFUSED_SHARE_WORDS, SIGNED_OUT_WORDS, ask, readRoles } from "./appAccess";
import { type Audience, PUBLISH_THEN_SHARE } from "./appAccessModel";
import {
  type Place, type PlaceAct, type RoleWay,
  PLACE_LOST_WORDS, PLACE_UNSURE_WORDS, TEAM_GONE_WORDS, heldRoles, pendingWords, placeDone, placeDoneWords, waysToRead,
} from "./appPlaceModel";
import { CHECK_FAILED_WORDS, MOVED_WORDS, NOT_THERE_WORDS, approvalWords } from "./appShareModel";
import { type ConsentAnswer, type InstallFlow, type Refusal, createInstallFlow } from "./installConsent";

/** The card of a place. */
export interface PlaceStep {
  kind: "place";
  act: PlaceAct;
  to: Place;
  /** `again` reads again. `refused` and `waits` have no act, only Back and the one thing that helps. */
  phase: "checking" | "ready" | "again" | "refused" | "waits";
  /** The terms, for an add and an update. */
  answer: ConsentAnswer | null;
  /** The roles are on, by the answer of the server. Null when no read said it. */
  rolesOn: boolean | null;
  ways: readonly RoleWay[];
  core: boolean;
  /** Why the card shows again, or the words of a phase with no card. */
  words: string | null;
  offer: "approval" | null;
  version: number | null;
}

export function removePlace(pkg: string, scope: string, fetchImpl: typeof fetch = fetch): Promise<Answer<true>> {
  return ask(() => fetchImpl(`/api/studio/packages/${pkg}/install`, {
    method: "DELETE", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scope }),
  }), (raw) => ((raw as { removed?: unknown } | null)?.removed === true ? true : null));
}

/** What the flow needs from the window that holds it. */
export interface PlaceHost {
  fetchImpl: typeof fetch;
  audience: () => Audience | null;
  /** Read the audience again. Null when the read failed, because the list on the screen can be old. */
  reread: () => Promise<Audience | null>;
  step: () => PlaceStep | null;
  show: (step: PlaceStep, busy: boolean) => void;
  /** No act works any more in this window. */
  stop: (words: string) => void;
  /** The act stands. */
  done: (words: string) => Promise<void>;
}

export interface PlaceFlow {
  open: (act: PlaceAct, to: Place) => Promise<void>;
  press: () => Promise<void>;
  again: () => Promise<void>;
  /** Leave the card, or the window. No answer after this changes the screen. */
  leave: () => void;
}

/** How many reads of roles go out at once. An app can have 100 teams. */
const AT_ONCE = 6;

export function createPlaceFlow(pkg: string, host: PlaceHost): PlaceFlow {
  const { fetchImpl } = host;
  let install: InstallFlow | null = null;
  let job = 0;
  /** The press got no answer, so "Check again" reads what stands. */
  let lost = false;

  const patch = (more: Partial<PlaceStep>, busy = false): void => {
    const now = host.step();
    if (now) host.show({ ...now, ...more }, busy);
  };
  const stopOf = (kind: string): string | null =>
    (kind === "refused" ? REFUSED_SHARE_WORDS : kind === "signedOut" ? SIGNED_OUT_WORDS : null);

  /** The roles of each way of the card, "off" when the roles are off, or null for a read that failed. A stop ends the window. */
  async function readWays(act: PlaceAct, to: Place): Promise<{ on: boolean | null; core: boolean; ways: RoleWay[] } | { stop: string } | null> {
    const now = host.audience();
    const asked = now ? waysToRead(act, to, now) : [];
    const ways: RoleWay[] = [];
    let core = false;
    let on: boolean | null = null;
    for (let i = 0; i < asked.length; i += AT_ONCE) {
      const part = asked.slice(i, i + AT_ONCE);
      const got = await Promise.all(part.map((w) => readRoles(pkg, w.scope, fetchImpl)));
      for (const [n, r] of got.entries()) {
        // The way went after the read of the audience, so it has no role to name.
        if (r.kind === "gone") continue;
        if (r.kind === "off") return { on: false, core: false, ways: [] };
        const stop = stopOf(r.kind);
        if (stop) return { stop };
        if (r.kind !== "ok") return null;
        on = true;
        core ||= r.data.core === true;
        ways.push({ scope: part[n].scope, name: part[n].name, roles: heldRoles(r.data) });
      }
    }
    return { on, core, ways };
  }

  /** The step after a refusal of the terms or of the POST. */
  function refuse(why: Refusal | undefined, act: PlaceAct): void {
    const no = (words: string, offer: PlaceStep["offer"] = null): void => patch({ phase: "refused", words, offer, version: why?.version ?? null });
    if (!why) return patch({ phase: "again", words: CHECK_FAILED_WORDS });
    if (why.code === "unknown_group") return no(TEAM_GONE_WORDS);
    if (why.status === 401) return host.stop(SIGNED_OUT_WORDS);
    if (why.status === 403) return host.stop(REFUSED_SHARE_WORDS);
    if (why.status === 404) return host.stop(NOT_THERE_WORDS);
    if (why.code === "not_published") return no(PUBLISH_THEN_SHARE);
    if (why.code === "approval_required") {
      const ends = why.version === null || why.review === "pending" || why.review === "rejected";
      return no(approvalWords(why.version, why.review), ends ? null : "approval");
    }
    // Each other refusal is a sentence of the server, for example of an app that is paused.
    return why.message ? no(why.message) : patch({ phase: act === "remove" ? "ready" : "again", words: CHECK_FAILED_WORDS });
  }

  async function open(act: PlaceAct, to: Place): Promise<void> {
    const mine = ++job;
    lost = false;
    install?.dispose();
    install = act === "remove" ? null : createInstallFlow(pkg, to.scope, { onChange: () => {}, fetchImpl });
    host.show({ kind: "place", act, to, phase: "checking", answer: null, rolesOn: null, ways: [], core: false, words: null, offer: null, version: null }, false);
    const [read, roles] = await Promise.all([install ? install.load() : null, readWays(act, to)]);
    if (mine !== job) return;
    if (read?.kind === "hidden") return refuse(read.why, act);
    if (roles && "stop" in roles) return host.stop(roles.stop);
    if (read?.kind === "error" || !roles) return patch({ phase: "again", words: CHECK_FAILED_WORDS });
    patch({ phase: "ready", answer: read?.answer ?? null, rolesOn: roles.on, core: roles.core, ways: roles.ways, version: read?.answer.version ?? null });
  }

  /** Read if a press with no answer worked. It sends nothing. */
  async function settle(act: PlaceAct, to: Place): Promise<void> {
    const mine = job;
    lost = true;
    if (act === "remove") {
      const now = await host.reread();
      if (mine !== job) return;
      if (!now) return patch({ phase: "again", words: PLACE_UNSURE_WORDS });
      // A list that is cut can miss a team, so a place that is not in it is not a proof there.
      if (!now.installs.some((i) => i.scope === to.scope)) {
        return now.installsMore === 0 ? host.done(placeDoneWords(act, to, null)) : patch({ phase: "again", words: PLACE_UNSURE_WORDS });
      }
      lost = false;
      return patch({ phase: "ready", words: PLACE_LOST_WORDS.remove });
    }
    const read = await install?.load();
    if (mine !== job) return;
    if (read?.kind === "hidden") return refuse(read.why, act);
    if (read?.kind !== "ok") return patch({ phase: "again", words: PLACE_UNSURE_WORDS });
    if (placeDone(read.answer)) return host.done(placeDoneWords(act, to, read.answer.version));
    lost = false;
    patch({ phase: "ready", answer: read.answer, version: read.answer.version, words: PLACE_LOST_WORDS[act] });
  }

  async function send(act: PlaceAct, to: Place): Promise<void> {
    const mine = job;
    const out = await install?.install();
    if (mine !== job) return;
    const now = install?.view();
    if (!out || !now) return patch({});
    if (out.kind === "installed") return host.done(placeDoneWords(act, to, out.version));
    if (out.kind === "pending") return patch({ phase: "waits", words: pendingWords(act, to, now.answer?.version ?? null) });
    if (out.kind === "changed") {
      if (now.phase === "gone") {
        // The new terms did not come. One more read says why: a team that went is no app that went.
        const read = await install?.load();
        if (mine !== job) return;
        return read?.kind === "hidden" ? refuse(read.why, act) : patch({ phase: "again", words: CHECK_FAILED_WORDS });
      }
      return now.changed ? patch({ answer: now.answer, version: now.answer?.version ?? null, words: MOVED_WORDS }) : patch({ phase: "again", words: CHECK_FAILED_WORDS });
    }
    if (out.status === 0 || out.status >= 500) return settle(act, to);
    refuse(out.why, act);
  }

  async function drop(to: Place): Promise<void> {
    const mine = job;
    const got = await removePlace(pkg, to.scope, fetchImpl);
    if (mine !== job) return;
    // Another tab or another session took it away first. The end is the same.
    if (got.kind === "ok" || got.kind === "gone") return host.done(placeDoneWords("remove", to, null));
    if (got.kind === "lost") return settle("remove", to);
    if (got.kind === "off") return host.stop(NOT_THERE_WORDS);
    const stop = stopOf(got.kind);
    if (stop) return host.stop(stop);
    patch({ words: CHECK_FAILED_WORDS });
  }

  return {
    open,
    async press() {
      const now = host.step();
      if (now?.phase !== "ready" || (now.act !== "remove" && (!now.answer || placeDone(now.answer)))) return;
      patch({ words: null }, true);
      await (now.act === "remove" ? drop(now.to) : send(now.act, now.to));
    },
    async again() {
      const now = host.step();
      if (now?.phase !== "again") return;
      if (!lost) return open(now.act, now.to);
      patch({}, true);
      await settle(now.act, now.to);
    },
    leave() { job += 1; install?.dispose(); install = null; },
  };
}
