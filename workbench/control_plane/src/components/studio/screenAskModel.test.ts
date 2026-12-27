/**
 * STU-L1c D4 to D6b (done-when 4 and 5): the ask of a custom screen, as a model.
 *
 * Mutations, each turns a named case red:
 *   - spend before the approve lands -> "Approve decides, then spends once".
 *   - spend after `gone` aborts -> "the frame goes while the approve is on its way".
 *   - drop the decline in `onGone` -> "gone removes the card and declines once".
 *   - drop the STALE_CODES branch -> "maps the refusal codes to member sentences".
 *   - drop the `!door.ask` check -> "a door with no ask".
 *   Fix round (run 2026-12-05, each on a copy, then restored):
 *   - drop `committed` from `onExpire` -> "the 300 s end while the spend runs" fails.
 *   - decline in `onGone` for a committed ask -> "gone after the approve" fails.
 *   - end the ask on a failed decline -> "a Decline that does not land keeps the card" fails.
 *   BRAIN-8c: treat each state but `refused` as a retry in `coreEnd` -> "says that a result is unknown" fails.
 *   Fix round 2: make `nextCard` ignore the request id -> "the late end of an old ask" fails.
 */
import { describe, expect, it, vi } from "vitest";

import { BridgeCallError, NO_ASK_REASON } from "@/app/build/apps/lib/ccBridge";
import type { AppRequest, AppRequestDecision } from "@/lib/appRequest";
import type { AskAnswer, DoorAnswer, StudioDataDoor } from "@/lib/studio/dataDoor";
import { CORE_WRITES } from "@/lib/studio/doorVet";
import { APPROVAL_SENTENCE } from "@/lib/studio/realDoor";
import type { HostSentence } from "@/lib/studio/doorWords";
import { UNSURE_SENTENCE } from "@/lib/studio/screenMemberWords";
import { ACTION_FAILED } from "@/lib/studio/TypedActionButton";

import {
  DECLINED_SENTENCE, LOST_SENTENCE, NOT_SAVED_SENTENCE, NO_CARD_SENTENCE, type OpenAskCard, RETRY_SENTENCE, STALE_SENTENCE,
  askRefusalSentence, nextCard, runScreenAsk, runClickWrite,
} from "./screenAskModel";

const RID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";

function request(id = RID): AppRequest {
  return {
    request_id: id, run_id: "run", state: "awaiting", decision: null, source: "studio", app: "studio",
    subject: null, op: "add", class: "B", client_via: null, card: { title: "Add a visit" },
    call: { body: { data: { site: "A" } } }, expires_at: null, created_at: null, decided_at: null,
  };
}

/** A world of fakes: what the door and the request routes got, and each card that drew. */
function world(opts: {
  ask?: AskAnswer | (() => Promise<AskAnswer>);
  spend?: DoorAnswer | (() => Promise<DoorAnswer>);
  read?: AppRequest | null | (() => Promise<AppRequest | null>);
  decide?: (d: AppRequestDecision) => Promise<{ state: "approved" | "declined" }>;
  noAsk?: boolean;
  approvalMs?: number;
} = {}) {
  const log: string[] = [];
  const cards: (OpenAskCard | null)[] = [];
  const door: StudioDataDoor = {
    scope: "t",
    read: async () => [],
    run: async () => { log.push("run"); return { ok: true }; },
    ...(opts.noAsk ? {} : {
      ask: async (action: string, args?: Record<string, unknown>) => {
        log.push(`ask ${action} ${JSON.stringify(args)}`);
        const a = opts.ask ?? { state: "awaiting", requestId: RID, expiresAt: null };
        return typeof a === "function" ? a() : a;
      },
      spend: async (action: string, rid: string) => {
        log.push(`spend ${action} ${rid}`);
        const s = opts.spend ?? { ok: true, data: { record: { id: "r1" } }, status: 200 };
        return typeof s === "function" ? s() : s;
      },
    }),
  };
  let keys = 0;
  const deps = {
    door,
    readRequest: async (id: string) => {
      log.push(`read ${id}`);
      const r = opts.read === undefined ? request(id) : opts.read;
      return typeof r === "function" ? r() : r;
    },
    decideRequest: async (id: string, d: AppRequestDecision, key: string) => {
      log.push(`decide ${d} ${id} ${key}`);
      return opts.decide ? opts.decide(d) : { state: d === "approve" ? "approved" as const : "declined" as const };
    },
    newKey: () => `k${++keys}`,
    show: (c: OpenAskCard | null) => { cards.push(c); },
    callMs: 50,
    approvalMs: opts.approvalMs ?? 10_000,
  };
  const card = () => cards.at(-1) ?? null;
  return { deps, log, cards, card };
}

const tick = () => new Promise((r) => setTimeout(r, 0));

async function refusal(p: Promise<unknown>): Promise<{ code: string; reason?: string }> {
  try {
    await p;
  } catch (e) {
    expect(e).toBeInstanceOf(BridgeCallError);
    return { code: (e as BridgeCallError).code, reason: (e as BridgeCallError).reason };
  }
  throw new Error("no refusal");
}

describe("the ask of a screen (STU-L1c D4)", () => {
  it("a 202 draws the card, and nothing is spent before the approve", async () => {
    const w = world();
    const p = runScreenAsk(w.deps, "object:visit.create", { data: { site: "A" } }, new AbortController().signal);
    await tick();
    expect(w.card()?.request.request_id).toBe(RID);
    expect(w.card()?.busy).toBeNull();
    expect(w.log).toEqual([`ask object:visit.create {"data":{"site":"A"}}`, `read ${RID}`]);
    expect(w.log.some((l) => l.startsWith("spend") || l === "run")).toBe(false);
    w.card()?.decide("decline");
    await refusal(p);
  });

  it("Approve decides, then spends once, and the screen gets the answer of the spend", async () => {
    const w = world();
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    const open = w.card()!;
    open.decide("approve");
    open.decide("approve");
    await expect(p).resolves.toEqual({ ok: true, data: { record: { id: "r1" } } });
    expect(w.log.slice(2)).toEqual([`decide approve ${RID} k1`, `spend object:visit.create ${RID}`]);
    expect(w.cards.at(-1)).toBeNull();
    expect(w.cards.some((c) => c?.busy === "approve")).toBe(true);
  });

  it("Decline gives door_refused with the member sentence, and spends nothing", async () => {
    const w = world();
    const p = runScreenAsk(w.deps, "object:visit.delete", { id: "a" }, new AbortController().signal);
    await tick();
    w.card()!.decide("decline");
    expect(await refusal(p)).toEqual({ code: "door_refused", reason: DECLINED_SENTENCE });
    expect(w.log.slice(2)).toEqual([`decide decline ${RID} k2`]);
    expect(w.card()).toBeNull();
  });

  it("an approve that fails keeps the card with its error, and a retry uses the same key", async () => {
    let fails = 1;
    const w = world({
      decide: async (d) => {
        if (d === "approve" && fails-- > 0) throw new Error("Your answer was not saved. Try again.");
        return { state: d === "approve" ? "approved" : "declined" };
      },
    });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    w.card()!.decide("approve");
    await tick();
    expect(w.card()).toMatchObject({ busy: null, error: "Your answer was not saved. Try again." });
    expect(w.log.some((l) => l.startsWith("spend"))).toBe(false);
    w.card()!.decide("approve");
    await expect(p).resolves.toMatchObject({ ok: true });
    expect(w.log.filter((l) => l.startsWith("decide approve"))).toEqual([`decide approve ${RID} k1`, `decide approve ${RID} k1`]);
  });

  it("a spend that the door refuses gives door_refused with the member sentence (expiry, H5)", async () => {
    const w = world({ spend: { ok: false, message: ACTION_FAILED, status: 409, code: "request_expired" } });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    w.card()!.decide("approve");
    expect(await refusal(p)).toEqual({ code: "door_refused", reason: STALE_SENTENCE });
    expect(w.card()).toBeNull();
  });

  it("a refused ask opens no card, and maps its code (H5)", async () => {
    const w = world({ ask: { ok: false, message: APPROVAL_SENTENCE, status: 403, code: "approval_required" } });
    expect(await refusal(runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal)))
      .toEqual({ code: "door_refused", reason: NO_CARD_SENTENCE });
    expect(w.cards).toEqual([]);
    expect(w.log.some((l) => l.startsWith("read") || l.startsWith("decide"))).toBe(false);
  });

  it("a request that the member cannot read opens no card, and declines once", async () => {
    const w = world({ read: null });
    expect(await refusal(runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal)))
      .toEqual({ code: "door_refused", reason: NO_CARD_SENTENCE });
    await tick();
    expect(w.cards).toEqual([]);
    expect(w.log.slice(2)).toEqual([`decide decline ${RID} k1`]);
  });

  it("a door with no ask gives door_refused and calls nothing (D6a)", async () => {
    const w = world({ noAsk: true });
    expect(await refusal(runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal)))
      .toEqual({ code: "door_refused", reason: NO_ASK_REASON });
    expect(w.log).toEqual([]);
  });

  it("a network call past its 30 s limit gives timeout, not a wait without end (H3)", async () => {
    const w = world({ ask: () => new Promise<AskAnswer>(() => undefined) });
    expect((await refusal(runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal))).code).toBe("timeout");
  });
});

describe("when the frame goes, or the 300 s end (STU-L1c D5, D6, H1)", () => {
  it("gone removes the card, spends nothing and declines once, with no retry", async () => {
    const w = world({ decide: async () => { throw new Error("down"); } });
    const gone = new AbortController();
    const p = runScreenAsk(w.deps, "object:visit.create", {}, gone.signal);
    await tick();
    expect(w.card()).not.toBeNull();
    gone.abort(new BridgeCallError("timeout"));
    expect((await refusal(p)).code).toBe("timeout");
    await tick();
    expect(w.card()).toBeNull();
    expect(w.log.slice(2)).toEqual([`decide decline ${RID} k3`]);
    expect(w.log.some((l) => l.startsWith("spend"))).toBe(false);
  });

  it("the frame goes while the approve is on its way: no spend", async () => {
    let land: () => void = () => undefined;
    const w = world({
      decide: (d) => new Promise((resolve) => { land = () => resolve({ state: d === "approve" ? "approved" : "declined" }); }),
    });
    const gone = new AbortController();
    const p = runScreenAsk(w.deps, "object:visit.create", {}, gone.signal);
    await tick();
    w.card()!.decide("approve");
    await tick();
    gone.abort(new BridgeCallError("runtime_busy"));
    expect((await refusal(p)).code).toBe("runtime_busy");
    land();
    await tick();
    expect(w.log.some((l) => l.startsWith("spend"))).toBe(false);
    expect(w.card()).toBeNull();
  });

  it("a frame that is gone before the ask answers declines the new request and draws no card", async () => {
    const gone = new AbortController();
    const w = world({ ask: async () => { gone.abort(new BridgeCallError("runtime_busy")); return { state: "awaiting", requestId: RID, expiresAt: null }; } });
    expect((await refusal(runScreenAsk(w.deps, "object:visit.create", {}, gone.signal))).code).toBe("runtime_busy");
    await tick();
    expect(w.cards).toEqual([]);
    expect(w.log.slice(1)).toEqual([`decide decline ${RID} k1`]);
  });
});

describe("the member sentences of a refused ask or spend (STU-L1c D4, H5)", () => {
  it("maps the refusal codes to member sentences, and keeps mapAnswer for each other", () => {
    for (const code of ["request_expired", "request_spent", "request_mismatch"]) {
      expect(askRefusalSentence({ status: 409, code, message: "send ask=1" })).toBe(STALE_SENTENCE);
    }
    expect(askRefusalSentence({ status: 403, code: "approval_required", message: APPROVAL_SENTENCE })).toBe(NO_CARD_SENTENCE);
    expect(askRefusalSentence({ status: 409, code: "request_awaiting", message: "M" })).toBe("M");
    expect(askRefusalSentence({ status: 403, code: "read_only", message: "R" })).toBe("R");
    expect(askRefusalSentence({ status: 500, message: undefined })).toBe(ACTION_FAILED);
  });
});

describe("Approve commits the ask (STU-L1c fix round P2)", () => {
  /** A spend that waits until the test lets it land. */
  function heldSpend() {
    let land: () => void = () => undefined;
    const spend = () => new Promise<DoorAnswer>((resolve) => {
      land = () => resolve({ ok: true, data: { record: { id: "r1" } }, status: 200 });
    });
    return { spend, land: () => land() };
  }

  it("the 300 s end while the spend runs: the screen gets the spend answer, and nothing declines", async () => {
    const held = heldSpend();
    const w = world({ spend: held.spend, approvalMs: 20 });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    w.card()!.decide("approve");
    await tick();
    await new Promise((r) => setTimeout(r, 40));
    held.land();
    await expect(p).resolves.toEqual({ ok: true, data: { record: { id: "r1" } } });
    expect(w.log.filter((l) => l.startsWith("decide decline"))).toEqual([]);
    expect(w.log.filter((l) => l.startsWith("spend"))).toHaveLength(1);
  });

  it("gone while the spend runs: the spend lands, the card goes, and nothing declines", async () => {
    const held = heldSpend();
    const w = world({ spend: held.spend });
    const gone = new AbortController();
    const p = runScreenAsk(w.deps, "object:visit.create", {}, gone.signal);
    await tick();
    w.card()!.decide("approve");
    await tick();
    gone.abort(new BridgeCallError("runtime_busy"));
    expect(w.card()).toBeNull();
    held.land();
    // The model answers. The dispatcher drops the answer of a gone frame.
    await expect(p).resolves.toMatchObject({ ok: true });
    expect(w.log.filter((l) => l.startsWith("decide decline"))).toEqual([]);
  });

  it("gone after the approve and before the spend: no decline, and the spend still runs", async () => {
    let land: () => void = () => undefined;
    const w = world({
      decide: (d) => new Promise((resolve) => { land = () => resolve({ state: d === "approve" ? "approved" : "declined" }); }),
    });
    const gone = new AbortController();
    const p = runScreenAsk(w.deps, "object:visit.create", {}, gone.signal);
    await tick();
    w.card()!.decide("approve");
    await tick();
    gone.abort(new BridgeCallError("runtime_busy"));
    land();
    await expect(p).resolves.toMatchObject({ ok: true });
    expect(w.log.slice(2)).toEqual([`decide approve ${RID} k1`, `spend object:visit.create ${RID}`]);
    expect(w.card()).toBeNull();
  });

  it("the 300 s end before Approve ends the ask with timeout and declines once (H1)", async () => {
    const w = world({ approvalMs: 20 });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    expect((await refusal(p)).code).toBe("timeout");
    await tick();
    expect(w.card()).toBeNull();
    expect(w.log.slice(2)).toEqual([`decide decline ${RID} k3`]);
  });

  it("a Decline that does not land keeps the card with its error, and a retry declines", async () => {
    let fails = 1;
    const w = world({
      decide: async (d) => {
        if (d === "decline" && fails-- > 0) throw new Error("Your answer was not saved. Try again.");
        return { state: d === "approve" ? "approved" : "declined" };
      },
    });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    w.card()!.decide("decline");
    await tick();
    expect(w.card()).toMatchObject({ busy: null, error: "Your answer was not saved. Try again." });
    w.card()!.decide("decline");
    expect(await refusal(p)).toEqual({ code: "door_refused", reason: DECLINED_SENTENCE });
    expect(w.log.filter((l) => l.startsWith("decide decline"))).toEqual([`decide decline ${RID} k2`, `decide decline ${RID} k2`]);
  });
});

describe("one cell, two frames (STU-L1c fix round 2)", () => {
  it("the late end of an old committed ask leaves the card of a newer ask", async () => {
    const RID2 = "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f";
    // One view state, as `useScreenAsk` keeps it, for both asks of the cell.
    let view: OpenAskCard | null = null;
    const show = (c: OpenAskCard | null, id?: string) => { view = nextCard(view, c, id); };
    let land: () => void = () => undefined;
    const old = world({
      spend: () => new Promise<DoorAnswer>((resolve) => { land = () => resolve({ ok: true, status: 200 }); }),
    });
    const gone = new AbortController();
    const first = runScreenAsk({ ...old.deps, show }, "object:visit.create", {}, gone.signal);
    await tick();
    view!.decide("approve");
    await tick();
    // The frame goes, a new frame mounts, and its ask draws a card.
    gone.abort(new BridgeCallError("runtime_busy"));
    const fresh = world({ ask: { state: "awaiting", requestId: RID2, expiresAt: null } });
    const second = runScreenAsk({ ...fresh.deps, show }, "object:visit.create", {}, new AbortController().signal);
    await tick();
    expect(view!.request.request_id).toBe(RID2);
    land();
    await first;
    expect(view).not.toBeNull();
    expect(view!.request.request_id).toBe(RID2);
    view!.decide("decline");
    await refusal(second);
    expect(view).toBeNull();
  });

  it("nextCard: a card replaces, and a removal of another request keeps the card", () => {
    const a = { request: request(RID), busy: null, error: null, decide: () => undefined };
    expect(nextCard(null, a)).toBe(a);
    expect(nextCard(a, null, "other")).toBe(a);
    expect(nextCard(a, null, RID)).toBeNull();
    expect(nextCard(a, null)).toBeNull();
  });
});

describe("an approved request that did not run (task 5937)", () => {
  const approved = (): AppRequest => ({ ...request(), state: "approved", decision: "approve" });
  const busy: DoorAnswer = { ok: false, message: "busy", status: 503, code: "store_busy" };

  it("draws Try again with no Approve, and a 503 keeps the card for the next press", async () => {
    let n = 0;
    const w = world({ read: approved(), spend: async () => (++n === 1 ? busy : { ok: true, data: { record: { id: "r1" } }, status: 200 }) });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    expect(w.card()?.request.state).toBe("approved");
    expect(w.card()?.retry).toBeTypeOf("function");
    w.card()!.retry!();
    await tick();
    expect(w.card()?.error).toBe(RETRY_SENTENCE);
    expect(w.card()?.retrying).toBe(false);
    w.card()!.retry!();
    await expect(p).resolves.toEqual({ ok: true, data: { record: { id: "r1" } } });
    expect(w.log.filter((l) => l.startsWith("spend")).length).toBe(2);
    expect(w.log.some((l) => l.startsWith("decide"))).toBe(false);
    expect(w.card()).toBeNull();
  });

  it("a 422 refusal ends the call with its reason, and the next ask is a new card", async () => {
    const w = world({ read: approved(), spend: { ok: false, message: "Status is not an option.", status: 422, code: "field_invalid" } });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    w.card()!.retry!();
    expect((await refusal(p)).reason).toBe("Status is not an option.");
    expect(w.card()).toBeNull();
    const fresh = world({ ask: { state: "awaiting", requestId: "11111111-2222-4333-8444-555555555555", expiresAt: null } });
    const next = runScreenAsk(fresh.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    expect(fresh.card()?.request.state).toBe("awaiting");
    fresh.card()!.decide("decline");
    await refusal(next);
  });

  it("two presses of Try again spend once", async () => {
    let land: () => void = () => undefined;
    const w = world({ read: approved(), spend: () => new Promise<DoorAnswer>((r) => { land = () => r({ ok: true, status: 200 }); }) });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    const retry = w.card()!.retry!;
    retry();
    retry();
    await tick();
    land();
    await p;
    retry();
    expect(w.log.filter((l) => l.startsWith("spend")).length).toBe(1);
  });

  it("a lost answer is read back, and a request that ran is a success", async () => {
    let n = 0;
    const reads: AppRequest[] = [approved(), approved(), { ...approved(), state: "done" }];
    const w = world({
      spend: async () => (++n === 1 ? { ok: false, message: ACTION_FAILED, status: 0 } : { ok: false, message: "x", status: 409, code: "request_spent" }),
      read: () => Promise.resolve(reads.shift() ?? null),
    });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    w.card()!.retry!();
    await tick();
    // The first read-back still says approved, so the card stays for another press.
    expect(w.card()?.error).toBe(LOST_SENTENCE);
    w.card()!.retry!();
    await expect(p).resolves.toEqual({ ok: true });
    expect(w.card()).toBeNull();
  });

  it("a request_spent after a press whose request is refused is not success", async () => {
    const w = world({
      spend: { ok: false, message: "The app refused this change when it ran.", status: 409, code: "request_closed" },
      read: approved(),
    });
    const p = runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
    await tick();
    w.card()!.retry!();
    expect((await refusal(p)).code).toBe("door_refused");
  });

  it("the 300 s end removes the card and declines nothing", async () => {
    const w = world({ read: approved(), approvalMs: 20 });
    await refusal(runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal));
    expect(w.card()).toBeNull();
    expect(w.log.some((l) => l.startsWith("decide"))).toBe(false);
  });
});

// Task 6499. The spend after Approve can lose its answer. Mutations, each turns a case red: end the ask with a
// refusal after a lost spend; skip the read back; ask for a second request on "Try again".
describe("a lost answer of the spend after Approve (task 6499)", () => {
  const lost: DoorAnswer = { ok: false, message: ACTION_FAILED, status: 0 };
  const at = (state: AppRequest["state"]): AppRequest => ({ ...request(), state, decision: "approve" });
  const start = (w: ReturnType<typeof world>) => runScreenAsk(w.deps, "object:visit.create", {}, new AbortController().signal);
  const count = (w: ReturnType<typeof world>, what: string) => w.log.filter((l) => l.startsWith(what)).length;

  for (const [name, spend] of [
    ["no answer", async () => lost],
    ["a 502 of a proxy", async () => ({ ...lost, status: 502 })],
    ["a spend past its limit", () => new Promise<DoorAnswer>(() => undefined)],
  ] as const) {
    it(`${name}, and the request ran: the screen gets ok, and the spend goes once`, async () => {
      const reads = [request(), at("done")];
      const w = world({ spend, read: async () => reads.shift() ?? null });
      const p = start(w);
      await tick();
      w.card()!.decide("approve");
      await expect(p).resolves.toEqual({ ok: true });
      expect(count(w, "spend")).toBe(1);
      expect(w.card()).toBeNull();
    });
  }

  it("the request did not run yet: the card stays, and Try again spends the SAME request", async () => {
    let n = 0;
    const reads = [request(), at("approved")];
    const w = world({ spend: async () => (++n === 1 ? lost : { ok: true, data: { record: { id: "r1" } }, status: 200 }), read: async () => reads.shift() ?? null });
    const p = start(w);
    await tick();
    w.card()!.decide("approve");
    await tick();
    expect(w.card()?.error).toBe(LOST_SENTENCE);
    w.card()!.retry!();
    await expect(p).resolves.toEqual({ ok: true, data: { record: { id: "r1" } } });
    expect(w.log.filter((l) => l.startsWith("spend"))).toEqual([`spend object:visit.create ${RID}`, `spend object:visit.create ${RID}`]);
    expect(count(w, "ask")).toBe(1);
    expect(count(w, "decide")).toBe(1);
  });

  it("the read back fails too, and the member goes away: the screen gets the unsure words, never a refusal", async () => {
    let n = 0;
    const w = world({ spend: async () => lost, approvalMs: 40, read: async () => { if (++n > 1) throw new Error("offline"); return request(); } });
    const p = start(w);
    await tick();
    w.card()!.decide("approve");
    expect(await refusal(p)).toEqual({ code: "door_refused", reason: UNSURE_SENTENCE });
    expect(w.card()).toBeNull();
    expect(count(w, "decide decline")).toBe(0);
  });

  it("a raw fault that rolled the write back is a refusal at once, and no card waits", async () => {
    const reads = [request(), at("approved")];
    const w = world({ spend: async () => ({ ...lost, status: 500 }), read: async () => reads.shift() ?? null });
    const p = start(w);
    await tick();
    w.card()!.decide("approve");
    expect((await refusal(p)).reason).toBe(ACTION_FAILED);
    expect(w.card()).toBeNull();
  });

  it("a session that ends before Try again leaves the result open", async () => {
    let n = 0;
    const reads = [request(), at("approved")];
    const w = world({ spend: async () => (++n === 1 ? lost : { ok: false, status: 401, message: "Sign in." }), read: async () => reads.shift() ?? null });
    const p = start(w);
    await tick();
    w.card()!.decide("approve");
    await tick();
    w.card()!.retry!();
    expect((await refusal(p)).reason).toBe(UNSURE_SENTENCE);
  });

  it("a request that closed as refused after a lost answer is a refusal", async () => {
    const reads = [request(), at("refused")];
    const w = world({ spend: async () => lost, read: async () => reads.shift() ?? null });
    const p = start(w);
    await tick();
    w.card()!.decide("approve");
    expect((await refusal(p)).reason).toBe(ACTION_FAILED);
  });
});

// STU-L1e (task 6191). A click write runs `run` of the door with its key and no card. The first case fails if
// the key is dropped, and the second if a refusal resolves.
describe("a click write of a screen (STU-L1e)", () => {
  const KEY = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  function runDoor(answer: { ok: boolean; message?: string; data?: unknown }) {
    const runs: [string, unknown, unknown][] = [];
    let asks = 0;
    const door: StudioDataDoor = {
      scope: "t", read: async () => [],
      run: async (action, args, opts) => { runs.push([action, args, opts]); return answer; },
      ask: async () => { asks += 1; return { state: "awaiting", requestId: "r", expiresAt: null }; },
    };
    return { door, runs, asks: () => asks };
  }

  it("runs the write once with its key, and gives the screen the answer of the door", async () => {
    const { door, runs, asks } = runDoor({ ok: true, data: { record: { id: "r1" } } });
    const out = await runClickWrite(door, "object:visit.create", { data: { site: "A" } }, new AbortController().signal, KEY);
    expect(out).toEqual({ ok: true, data: { record: { id: "r1" } } });
    expect(runs).toEqual([["object:visit.create", { data: { site: "A" } }, { click: KEY }]]);
    expect(asks()).toBe(0);
  });

  it("a refusal of the door is door_refused with its sentence, and a gone frame sends nothing", async () => {
    const refused = runDoor({ ok: false, message: APPROVAL_SENTENCE });
    await expect(runClickWrite(refused.door, "object:visit.update", {}, new AbortController().signal, KEY))
      .rejects.toMatchObject({ code: "door_refused", reason: APPROVAL_SENTENCE });
    const blank = runDoor({ ok: false });
    await expect(runClickWrite(blank.door, "object:visit.update", {}, new AbortController().signal, KEY))
      .rejects.toMatchObject({ code: "door_refused", reason: ACTION_FAILED });
    const gone = new AbortController();
    gone.abort(new BridgeCallError("runtime_busy"));
    const idle = runDoor({ ok: true });
    await expect(runClickWrite(idle.door, "object:visit.create", {}, gone.signal, KEY)).rejects.toMatchObject({ code: "runtime_busy" });
    expect(idle.runs).toEqual([]);
  });

  // Task 6678. Mutation: give `out.message` to the screen as it is. The screen then reads the words of a failed read.
  it("a rule of a line gives the screen the sentence of the rule, on a click and on a card", async () => {
    const answer = (words: string) => ({ ok: false, message: words, status: 422 }) as DoorAnswer;
    const raw = "Line 1 of `moves`: Rule `one_change_at_a_time` of object `part_move`: Somebody else changed the stock of this part at the same time.";
    const plain = "Somebody else changed the stock of this part at the same time.";
    await expect(runClickWrite(runDoor(answer(raw)).door, "object:part.update", {}, new AbortController().signal, KEY)).rejects.toMatchObject({ code: "door_refused", reason: plain });
    expect(askRefusalSentence(answer(raw))).toBe(plain);
    // A line error of no rule keeps its words. The frame then shows its general sentence, as before.
    for (const other of ["Line 2 of `moves`: Field `quantity` must be a number.", "A plain sentence."]) {
      expect(askRefusalSentence(answer(other))).toBe(other);
      await expect(runClickWrite(runDoor(answer(other)).door, "object:part.update", {}, new AbortController().signal, KEY)).rejects.toMatchObject({ reason: other });
    }
  });

  // Task 6499. Mutations: a new key for the second try; a refusal for `click_repeated` after a lost answer.
  function clicks(answers: (DoorAnswer | null)[]) {
    const keys: unknown[] = [];
    const door: StudioDataDoor = {
      scope: "t", read: async () => [],
      run: (_a, _b, o) => { keys.push(o?.click); const a = answers.shift(); return a ? Promise.resolve(a) : new Promise(() => undefined); },
    };
    return { keys, out: runClickWrite(door, "object:visit.create", {}, new AbortController().signal, KEY, 10) };
  }
  const lost: DoorAnswer = { ok: false, message: ACTION_FAILED, status: 0 };

  it("a lost answer goes once more with the same key", async () => {
    const w = clicks([lost, { ok: true, status: 200, data: { record: { id: "r1" } } }]);
    await expect(w.out).resolves.toEqual({ ok: true, data: { record: { id: "r1" } } });
    expect(w.keys).toEqual([KEY, KEY]);
  });

  it("a taken key, a second lost answer, a limit or no answer at all is unsure, never a refusal", async () => {
    for (const second of [{ ok: false, status: 409, code: "click_repeated" }, { ok: false, status: 429 }, { ok: false, status: 401 }, { ok: false, status: 403 },
      { ok: false, status: 503 }, { ...lost, status: 504 }, null] as (DoorAnswer | null)[]) {
      const w = clicks([null, second]);
      await expect(w.out).rejects.toMatchObject({ code: "door_refused", reason: UNSURE_SENTENCE });
      expect(w.keys).toEqual([KEY, KEY]);
    }
  });

  it("a refusal after a lost answer keeps its own words, because a refused write gives its key back", async () => {
    const w = clicks([lost, { ok: false, status: 422, message: "Status is not an option." }]);
    await expect(w.out).rejects.toMatchObject({ code: "door_refused", reason: "Status is not an option." });
  });
});

// BRAIN-8c (task 6612). A core write changes a CRM deal or adds a task, so the host never guesses its result.
describe("the spend of a core write (BRAIN-8c)", () => {
  const ASK = "crm.update_deal";
  const LOST: DoorAnswer = { ok: false, message: ACTION_FAILED, status: 0 };
  type State = AppRequest["state"];
  /** Approve the card of a core write whose spend answers `spend`, while the request then reads `now`. */
  async function approved(spend: DoorAnswer | (() => Promise<DoorAnswer>), now: State | null | "down", first: State = "awaiting") {
    let reads = 0;
    const w = world({
      spend,
      read: async () => {
        reads += 1;
        if (reads === 1) return { ...request(), state: first };
        if (now === "down") throw new Error("down");
        return now === null ? null : { ...request(), state: now };
      },
    });
    const p = runScreenAsk(w.deps, ASK, { record_id: "d" }, new AbortController().signal);
    p.catch(() => undefined);
    await tick();
    if (first === "approved") w.card()!.retry!();
    else w.card()!.decide("approve");
    return { w, p };
  }
  const withHost = (a: DoorAnswer, host: string): DoorAnswer & HostSentence => ({ ...a, host });
  const spends = (w: { log: string[] }) => w.log.filter((l) => l.startsWith("spend")).length;

  it("gives the id and the stamp of a write that ran, and removes the card", async () => {
    const { w, p } = await approved({ ok: true, data: { result: { id: "d", updated_at: "t" } }, status: 200 }, "done");
    await expect(p).resolves.toEqual({ ok: true, data: { result: { id: "d", updated_at: "t" } } });
    expect(w.card()).toBeNull();
    expect(w.log.filter((l) => l.startsWith("read"))).toHaveLength(1);
  });

  it("keeps the card with the sentence of a refusal, and is never ok", async () => {
    const words = "This record changed after the card was made, so ask for the change again.";
    const { w, p } = await approved(withHost({ ok: false, message: "Fixed words.", status: 412, code: "record_changed" }, words), "refused");
    // P3-1: the card shows the sentence of the CRM, and the frame gets the fixed one.
    expect(await refusal(p)).toEqual({ code: "door_refused", reason: "Fixed words." });
    expect(w.card()).toMatchObject({ request: { state: "refused" }, end: { sentence: words } });
    expect(w.card()?.retry).toBeUndefined();
    w.card()!.end!.close();
    expect(w.card()).toBeNull();
    expect(spends(w)).toBe(1);
  });

  it("gives the frame no sentence of the CRM when the ask itself is refused", async () => {
    const w = world({ ask: withHost({ ok: false, message: "Fixed words.", status: 422, code: "x" }, "Oven works is a space.") });
    const p = runScreenAsk(w.deps, ASK, { record_id: "d" }, new AbortController().signal);
    expect(await refusal(p)).toEqual({ code: "door_refused", reason: "Fixed words." });
    expect(w.card()).toBeNull();
  });

  it("says that a result is unknown, and sends nothing again", async () => {
    for (const [spend, now] of [
      [{ ok: false, message: "agent words ask=1", status: 409, code: "result_unknown" }, "unknown"],
      [LOST, "unknown"], [LOST, "down"], [LOST, null], [{ ...LOST, status: 502 }, "unknown"],
      [{ ...LOST, status: 409, code: "request_spent" }, "unknown"],
      [() => new Promise<DoorAnswer>(() => undefined), "unknown"],
    ] as [DoorAnswer | (() => Promise<DoorAnswer>), State | null | "down"][]) {
      for (const first of ["awaiting", "approved"] as const) {
        const { w, p } = await approved(spend, now, first);
        expect(await refusal(p)).toEqual({ code: "door_refused", reason: UNSURE_SENTENCE });
        expect(w.card()).toMatchObject({ request: { state: "unknown" }, end: { sentence: UNSURE_SENTENCE } });
        expect(w.card()?.retry).toBeUndefined();
        expect(spends(w)).toBe(1);
      }
    }
  });

  it("never sends a core write again after a lost answer, where an object write goes again (task 6499)", async () => {
    // A click path, if the dispatcher ever gave it one: no call, not one time.
    for (const action of CORE_WRITES) {
      const sent: unknown[] = [];
      const door: StudioDataDoor = {
        scope: "t", read: async () => [], run: async (_a, _b, o) => { sent.push(o?.click); return { ok: false, message: ACTION_FAILED, status: 0 } as DoorAnswer; },
      };
      await expect(runClickWrite(door, action, {}, new AbortController().signal, "k", 10)).rejects.toMatchObject({ code: "door_refused" });
      expect(sent).toEqual([]);
    }
    // The card path: each lost answer, with a request that nobody can read. One spend, no "Try again", and no LOST_SENTENCE.
    for (const status of [0, 500, 502, 504]) {
      for (const first of ["awaiting", "approved"] as const) {
        const { w, p } = await approved({ ...LOST, status }, null, first);
        expect(await refusal(p)).toEqual({ code: "door_refused", reason: UNSURE_SENTENCE });
        expect(w.card()?.retry).toBeUndefined();
        expect(JSON.stringify(w.card())).not.toContain(LOST_SENTENCE);
        expect(spends(w)).toBe(1);
      }
    }
  });

  it("reads a lost answer from the request: a write that ran is ok, and a refused one is not", async () => {
    await expect((await approved(LOST, "done")).p).resolves.toEqual({ ok: true });
    expect(await refusal((await approved(LOST, "refused")).p)).toEqual({ code: "door_refused", reason: NOT_SAVED_SENTENCE });
  });

  it("never says that a change did not run while its first call can still write", async () => {
    const quiet: (DoorAnswer | (() => Promise<DoorAnswer>))[] = [LOST, { ...LOST, status: 502 }, { ...LOST, status: 504 }, () => new Promise<DoorAnswer>(() => undefined)];
    for (const spend of quiet) {
      // The first approve: the screen gets the unsure words, so the frame marks the answer `unsure`.
      const first = await approved(spend, "approved");
      expect(await refusal(first.p)).toEqual({ code: "door_refused", reason: UNSURE_SENTENCE });
      expect(spends(first.w)).toBe(1);
      // The card of an approved request keeps "Try again", with words that promise one change.
      const { w } = await approved(spend, "approved", "approved");
      await vi.waitFor(() => expect(w.card()).toMatchObject({ error: LOST_SENTENCE, retrying: false }));
      expect(w.card()?.retry).toBeTypeOf("function");
      expect(spends(w)).toBe(1);
    }
  });

  it("stays unsure after a lost call, when the next answer says nothing about it", async () => {
    for (const [next, words] of [[503, LOST_SENTENCE], [429, LOST_SENTENCE], [403, null], [401, null], [423, null], [409, null]] as [number, string | null][]) {
      let n = 0;
      const { w, p } = await approved(async () => (++n === 1 ? LOST : { ok: false, message: "No.", status: next }), "approved", "approved");
      await vi.waitFor(() => expect(w.card()).toMatchObject({ error: LOST_SENTENCE, retrying: false }));
      w.card()!.retry!();
      await vi.waitFor(() => expect(w.card()?.retrying).not.toBe(true));
      if (words) expect(w.card()).toMatchObject({ error: words });
      else {
        expect(await refusal(p)).toEqual({ code: "door_refused", reason: UNSURE_SENTENCE });
        expect(w.card()).toMatchObject({ request: { state: "unknown" } });
      }
      expect(spends(w)).toBe(2);
    }
  });

  it("offers Try again only when the request says that nothing was spent", async () => {
    const { w } = await approved({ ...LOST, status: 503 }, "approved", "approved");
    await tick();
    expect(w.card()).toMatchObject({ error: RETRY_SENTENCE });
    expect(w.card()?.retry).toBeTypeOf("function");
    expect(w.card()?.end).toBeUndefined();
    expect(spends(w)).toBe(1);
    const first = await approved({ ...LOST, status: 503 }, "approved");
    expect(await refusal(first.p)).toEqual({ code: "door_refused", reason: RETRY_SENTENCE });
  });
});
