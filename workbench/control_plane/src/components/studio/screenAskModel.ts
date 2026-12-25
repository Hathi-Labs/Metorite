/**
 * The ask of a custom screen, as a model with no React (STU-L1c D4 to D6b, task 4878,
 * `ai_studio_rows/L1.md`).
 *
 * A screen calls `cc.door.run(action, args)`. The dispatcher of its frame hands the call to
 * the ask handler of the cell, and this model is that handler. It asks the door for ONE
 * request (`door.ask`, the query `ask=1`), reads the request, and shows the one card,
 * `AppRequestCard`, in the parent, under the frame. Screen code cannot click the card, hide
 * it or draw over it, because the card is outside the frame.
 *
 * - Approve: the model sends the decision (`decideRequest`), then spends the request
 *   (`door.spend`). The answer of the spend goes back to the screen.
 * - Decline: the model sends the decision, and the screen gets `door_refused` with
 *   {@link DECLINED_SENTENCE}.
 * - The 300 s end, or `gone` (a heartbeat kill, `frame_left` or an unmount), before Approve:
 *   the model removes the card, spends nothing, and declines the request once (audit H1). A
 *   decline that fails is not retried, and the request expires on the server.
 * - Approve commits the ask (fix round P2). After that, the 300 s end does nothing, and `gone`
 *   only removes the card. The approve and the spend run to their end, and nothing declines
 *   the request. The dispatcher drops the answer of a gone frame. So a spent request is never
 *   declined, and no approved request stays unspent because of a timer.
 * - A Decline or an Approve that does not land keeps the card with its error.
 *
 * Each network call has the 30 s limit of a call (`call_seconds`, audit H3). The model holds the
 * 300 s wait (`approval_seconds`). The dispatcher and the SDK give `door.run` 300 s plus two
 * calls, so a committed spend can still answer. The read back after a lost answer (task 6499) takes only the
 * time that is left of it.
 *
 * The door words of a refused ask or spend are written for an agent, so the model maps
 * them to member sentences (audit H5, {@link askRefusalSentence}). Fence:
 * `screenAskModel.test.ts`.
 *
 * BRAIN-8c (task 6612): a core write changes a CRM deal or adds a project task, so the host never guesses its
 * result. A spend with no clear answer reads the state of the request, and it sends nothing by itself. A change
 * that was refused, or whose result nobody knows, leaves the card with its state and one sentence, outside the
 * frame, so the code of the screen cannot hide it. A click never stores a core write. The card shows the sentence of
 * the CRM or of Projects (`host`). The frame gets a fixed sentence of ours only, because that sentence can name a record.
 *
 * STU-L1e (task 6191, owner answer 106acb63): a real click on Save stores a create or an update at once.
 * The dispatcher decides that a real click started the call (`clicked`), and {@link runClickWrite} then
 * runs it through `run` of the door with one new key, with no card.
 */
import { BridgeCallError, NO_ASK_REASON, SCREEN_CALL_LIMITS } from "@/app/build/apps/lib/ccBridge";
import type { AppRequest, AppRequestDecision, AppRequestState } from "@/lib/appRequest";
import type { ActionResult, DoorAnswer, StudioDataDoor } from "@/lib/studio/dataDoor";
import { isCoreWrite } from "@/lib/studio/doorVet";
import { hostSentence } from "@/lib/studio/doorWords";
import { UNSURE_SENTENCE, ruleSentence } from "@/lib/studio/screenMemberWords";
import { ACTION_FAILED } from "@/lib/studio/TypedActionButton";

/** D4. The reason of a declined card. */
export const DECLINED_SENTENCE = "The member declined this change.";
/** D4 (H5). A 409 `request_expired`, `request_spent` or `request_mismatch`. */
export const STALE_SENTENCE = "This approval is no longer valid, so make the change again.";
/** D4 (H5). A 403 `approval_required`: no card can open for this app here. */
export const NO_CARD_SENTENCE = "This app cannot ask for an approval here.";

/** Task 5937. The words on the card after a spend that did not run and can run again. */
export const RETRY_SENTENCE = "The change did not run. Try again.";

/** BRAIN-8c. A core write that the request says was refused, when the sentence of the refusal was lost. */
export const NOT_SAVED_SENTENCE = "This change was not saved. Look at the record, then make the change again.";

/** Task 6499. The words on the card after a lost answer. An approved request runs once, so a second try is safe. */
export const LOST_SENTENCE = "The answer was lost. Try again: the change is stored only once.";

/** Task 6499. An answer that says nothing about the write: no answer, a raw fault, or an error of a proxy on the way. */
export function lostAnswer(answer: Pick<DoorAnswer, "status">): boolean {
  return [0, 500, 502, 504].includes(answer.status);
}

/**
 * Task 6499. After a lost answer, a second answer that still says nothing about the first call: it is lost too, or
 * the gateway gave it before it read the key or the request (no session, no access, a limit, a busy store).
 */
export function saysNothing(answer: Pick<DoorAnswer, "status" | "code">): boolean {
  return answer.status === 0 || answer.status >= 500 || [401, 403, 404, 429].includes(answer.status) || answer.code === CLICK_REPEATED;
}

/** The codes of a 409 that mean the request can no longer run. */
const STALE_CODES: ReadonlySet<string> = new Set(["request_expired", "request_spent", "request_mismatch"]);

/** The 409 code of a click key that the gateway took before (`click_write.REPEATED`). */
const CLICK_REPEATED = "click_repeated";

/** D4 (H5). The member sentence of a refused ask or spend. Each other answer keeps the sentence of `mapAnswer`, with no place before a rule ({@link ruleSentence}). */
export function askRefusalSentence(answer: Pick<DoorAnswer, "status" | "code" | "message">): string {
  if (answer.status === 409 && typeof answer.code === "string" && STALE_CODES.has(answer.code)) return STALE_SENTENCE;
  if (answer.status === 403 && answer.code === "approval_required") return NO_CARD_SENTENCE;
  return ruleSentence(answer.message || ACTION_FAILED);
}

/** The card that waits for the member, as the view draws it. */
export interface OpenAskCard {
  request: AppRequest;
  /** The decision on its way. */
  busy: AppRequestDecision | null;
  /** Why the last approve did not land. Approve and Decline try again. */
  error: string | null;
  decide: (decision: AppRequestDecision) => void;
  /**
   * Task 5937. Set only on an APPROVED request that did not run (the spend failed with a busy store or
   * a lost call). "Try again" spends it once, and it never asks the member to approve again.
   */
  retry?: () => void;
  /** The retry on its way. */
  retrying?: boolean;
  /**
   * BRAIN-8c. Set only on a core write that ended with no save, or with a result that nobody knows. The card
   * then shows the state, this sentence and "Close", and it can send nothing.
   */
  end?: { sentence: string; close: () => void };
}

/** BRAIN-8c. What one spend of a core write came to. */
export type CoreEnd =
  | { kind: "ran"; answer: DoorAnswer }
  | { kind: "retry"; lost: boolean }
  | CoreLeft;

/** BRAIN-8c. An end with no save: `sentence` is for the card, and `frame` is for the screen. */
export interface CoreLeft { kind: "refused" | "unknown"; sentence: string; frame: string }

/**
 * BRAIN-8c. The end of one spend of a core write. A clear answer stands. A lost answer, a 429, a 5xx and a 409
 * `request_spent` are read back from the request (`state`): `done` ran, `approved` is not spent yet, so the member may
 * try again, and `refused` was not saved. Each other state, and a read that fails, is unknown.
 *
 * A call with no answer can still be on its way when the request reads `approved`, and then it writes later. So that
 * end is `lost`, and nobody says that the change did not run. `before` is true when an earlier call of this request was
 * lost. Then no refusal says what that call did (a paused app gives 423 before it reads the request), so the state of the
 * request decides.
 */
export async function coreEnd(spent: DoorAnswer, state: () => Promise<AppRequestState | null>, before = false): Promise<CoreEnd> {
  if (spent.ok) return { kind: "ran", answer: spent };
  const unknown: CoreEnd = { kind: "unknown", sentence: UNSURE_SENTENCE, frame: UNSURE_SENTENCE };
  if (spent.code === "result_unknown") return unknown;
  const again = retryable(spent) || spent.code === "request_spent";
  if (!again && !before) {
    const frame = askRefusalSentence(spent);
    return { kind: "refused", sentence: hostSentence(spent) ?? frame, frame };
  }
  const now = await state().catch(() => null);
  if (now === "done") return { kind: "ran", answer: { ok: true, status: 200 } };
  // A 500 of the gateway rolls back, and a 429 or a 503 comes before the spend. Each other one can still run.
  if (now === "approved" && again) return { kind: "retry", lost: before || ![429, 500, 503].includes(spent.status) };
  if (now === "refused") return { kind: "refused", sentence: NOT_SAVED_SENTENCE, frame: NOT_SAVED_SENTENCE };
  return unknown;
}

/** Task 5937. A spend that can work on a second try: a busy store (5xx), a limit (429) or a lost call. */
export function retryable(answer: Pick<DoorAnswer, "status">): boolean {
  const s = answer.status ?? 0;
  return s === 0 || s === 429 || s >= 500;
}

/**
 * The card that the view keeps after one `show` (fix round 2). A card replaces the card. A
 * removal that names a request removes only that card, so a committed ask of a gone frame that
 * ends late never clears the card of a newer ask in the same cell.
 */
export function nextCard(prev: OpenAskCard | null, card: OpenAskCard | null, requestId?: string): OpenAskCard | null {
  if (card !== null) return card;
  if (prev && requestId !== undefined && prev.request.request_id !== requestId) return prev;
  return null;
}

export interface ScreenAskDeps {
  door: StudioDataDoor;
  readRequest: (requestId: string) => Promise<AppRequest | null>;
  decideRequest: (requestId: string, decision: AppRequestDecision, key: string) => Promise<{ state: AppRequestState }>;
  /** One idempotency key for each decision, so a retry of a press decides once. */
  newKey: () => string;
  /**
   * Draw the card, or remove it with null. A removal names its request, so the view removes only
   * that card, never the card of a later ask in the same cell (fix round 2).
   */
  show: (card: OpenAskCard | null, requestId?: string) => void;
  /** For a test. Default: `call_seconds` of `SCREEN_CALL_LIMITS`, in ms. */
  callMs?: number;
  /** For a test. Default: `approval_seconds` of `SCREEN_CALL_LIMITS`, in ms. */
  approvalMs?: number;
}

/** `p`, or `timeout` after `ms`. The call goes on, and its answer is dropped. */
function limited<T>(p: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new BridgeCallError("timeout")), ms);
  });
  return Promise.race([p, late]).finally(() => clearTimeout(timer));
}

/** What a screen gets for a write that ran: the `ActionResult` of the spend. */
function ran(answer: DoorAnswer): { ok: true; data?: unknown } {
  return answer.data === undefined ? { ok: true } : { ok: true, data: answer.data };
}

/**
 * STU-L1e D4. One click write of a screen: `run` of the door with the key `key`, and no card. The door sends
 * the query `click=<key>` with no `ask`, so the BFF signs the direct proof and the gateway writes once as the
 * member. The screen gets the `ActionResult` of a write that ran, or `door_refused` with the sentence of the
 * door. The call has the 30 s limit of a call.
 *
 * Task 6499. After a lost answer the call goes once more with the SAME key. The gateway takes a key once, so the
 * second call never stores a second record. A second answer that says nothing about the first call
 * ({@link saysNothing}) leaves the result open: {@link UNSURE_SENTENCE}.
 *
 * BRAIN-8c: a click never stores a core write, and no key of a click binds one. So this path sends none, not one time.
 */
export async function runClickWrite(
  door: StudioDataDoor, action: string, args: Record<string, unknown>, gone: AbortSignal, key: string,
  callMs: number = SCREEN_CALL_LIMITS.call_seconds * 1000,
): Promise<unknown> {
  if (gone.aborted) throw gone.reason;
  if (isCoreWrite(action)) throw new BridgeCallError("door_refused", NO_CARD_SENTENCE);
  const send = async (): Promise<DoorAnswer> => {
    try {
      const out: ActionResult & { status?: number } = await limited(door.run(action, args, { click: key }), callMs);
      // The live door gives a status with each click write. An answer with none is a refusal of the door itself.
      return { ...out, status: out.status ?? (out.ok ? 200 : 400) };
    } catch {
      return { ok: false, message: ACTION_FAILED, status: 0 };
    }
  };
  let out = await send();
  if (!out.ok && lostAnswer(out)) {
    out = await send();
    if (!out.ok && saysNothing(out)) {
      throw new BridgeCallError("door_refused", UNSURE_SENTENCE);
    }
  }
  if (out.ok) return ran(out);
  throw new BridgeCallError("door_refused", ruleSentence(out.message || ACTION_FAILED));
}

/**
 * Task 6001. One `cc.door.run` on a test door (`makeTestDoor`): the write runs on the memory of the door at once.
 * No request opens and no card draws, because nothing leaves the page. A refusal is the `ActionResult` of the
 * door, never a throw.
 */
export async function runTestAsk(
  door: StudioDataDoor, action: string, args: Record<string, unknown>, gone: AbortSignal,
): Promise<unknown> {
  if (gone.aborted) throw gone.reason;
  return door.run(action, args);
}

/**
 * One `cc.door.run` of a screen (D4 to D6). It resolves with the answer of the spend, or it
 * throws a {@link BridgeCallError}. See the file header for each path.
 */
export async function runScreenAsk(
  deps: ScreenAskDeps, action: string, args: Record<string, unknown>, gone: AbortSignal,
): Promise<unknown> {
  const { door } = deps;
  const callMs = deps.callMs ?? SCREEN_CALL_LIMITS.call_seconds * 1000;
  const approvalMs = deps.approvalMs ?? SCREEN_CALL_LIMITS.approval_seconds * 1000;
  if (!door.ask || !door.spend) throw new BridgeCallError("door_refused", NO_ASK_REASON);
  if (gone.aborted) throw gone.reason;
  // A decline with no retry (H1). A failure leaves the request to expire on the server.
  const declineOnce = (requestId: string) => {
    void limited(deps.decideRequest(requestId, "decline", deps.newKey()), callMs).catch(() => undefined);
  };
  // D5. The wait for the member ends after `approval_seconds`, counted from the call. Only an ask
  // that is not committed ends then (fix round P2). `onExpire` is set once the card draws.
  let expired = false;
  let onExpire: (() => void) | null = null;
  const clock = setTimeout(() => {
    expired = true;
    onExpire?.();
  }, approvalMs);
  // The state of the request now, or null when the read fails. It ends just before the SDK and the dispatcher
  // drop this call (`runSeconds`), so the screen still gets the unsure words and not a bare timeout.
  const endsAt = Date.now() + approvalMs + 2 * callMs - callMs / 30;
  const readBack = async (requestId: string): Promise<AppRequest | null> => {
    const ms = Math.min(callMs, endsAt - Date.now());
    if (ms <= 0) return null;
    try {
      return await limited(deps.readRequest(requestId), ms);
    } catch {
      return null;
    }
  };
  const core = isCoreWrite(action);
  /**
   * BRAIN-8c. One spend of a core write, and its end. It never throws, and it never sends again (task 6499 sends an
   * object write again): the CRM or Projects does the write outside the transaction of the request.
   */
  const spendCore = async (requestId: string, before: boolean): Promise<CoreEnd> => {
    let spent: DoorAnswer;
    try {
      spent = await limited(door.spend!(action, requestId), callMs);
    } catch {
      spent = { ok: false, message: ACTION_FAILED, status: 0 };
    }
    return coreEnd(spent, async () => (await readBack(requestId))?.state ?? null, before);
  };
  /** BRAIN-8c. Leave the card with the state and the sentence of a core write that did not save. */
  const leave = (shown: AppRequest, end: CoreLeft): BridgeCallError => {
    if (!gone.aborted) {
      deps.show({
        request: { ...shown, state: end.kind }, busy: null, error: null, decide: () => undefined,
        end: { sentence: end.sentence, close: () => deps.show(null, shown.request_id) },
      });
    }
    return new BridgeCallError("door_refused", end.frame);
  };
  // Task 5937. The card of an APPROVED request that did not run, or whose answer was lost (task 6499, `lost`).
  // Each press spends the SAME request, and the server spends a request once, so no press stores twice.
  const tryAgain = (shown: AppRequest, firstError: string | null, firstLost: boolean): Promise<unknown> =>
    new Promise<unknown>((resolve, reject) => {
      const requestId = shown.request_id;
      let settled = false;
      let retrying = false;
      let error = firstError;
      // True while a spend of this request may have run, or may still run.
      let lost = firstLost;
      const finish = (end: () => void) => {
        if (settled) return;
        settled = true;
        gone.removeEventListener("abort", onGone);
        onExpire = null;
        deps.show(null, requestId);
        end();
      };
      const giveUp = () => finish(() => reject(lost ? new BridgeCallError("door_refused", UNSURE_SENTENCE) : new BridgeCallError("timeout")));
      const draw = () => {
        if (!settled && !gone.aborted) deps.show({ request: shown, busy: null, error, decide: () => undefined, retry, retrying });
      };
      const again = (words: string) => {
        retrying = false;
        if (expired) return giveUp();
        error = words;
        draw();
      };
      const onGone = () => finish(() => reject(gone.reason));
      onExpire = () => {
        if (!retrying) giveUp();
      };
      const retry = () => {
        if (settled || retrying) return;
        retrying = true;
        error = null;
        draw();
        void (async () => {
          if (core) {
            const end = await spendCore(requestId, lost);
            if (end.kind === "ran") return finish(() => resolve(ran(end.answer)));
            // The request is not spent yet, so the member may press again. The server spends it once.
            if (end.kind === "retry") {
              lost = end.lost;
              return again(lost ? LOST_SENTENCE : RETRY_SENTENCE);
            }
            return finish(() => reject(leave(shown, end)));
          }
          let spent: DoorAnswer;
          try {
            spent = await limited(door.spend!(action, requestId), callMs);
          } catch {
            // The answer was lost. The spend may have run.
            spent = { ok: false, message: ACTION_FAILED, status: 0 };
          }
          if (spent.ok) return finish(() => resolve(ran(spent)));
          // P2 of the review: a lost answer, or a 409 `request_spent` after one, is read back from the
          // request. A request that ran is a success, never a stale approval.
          if (lostAnswer(spent) || spent.code === "request_spent") {
            const now = await readBack(requestId);
            if (now?.state === "done") return finish(() => resolve({ ok: true }));
            // A raw fault rolls the write back, so a request that is still approved after it did not run.
            if (spent.status === 500 && now?.state === "approved") return again(lost ? LOST_SENTENCE : RETRY_SENTENCE);
            if (lostAnswer(spent)) {
              lost = true;
              if (now === null || now.state === "approved") return again(LOST_SENTENCE);
            } else if (now === null) {
              // Spent, and nobody can say with which end.
              lost = true;
              return giveUp();
            } else if (now.state === "approved") return again(RETRY_SENTENCE);
          }
          if (!lostAnswer(spent) && retryable(spent)) return again(lost ? LOST_SENTENCE : RETRY_SENTENCE);
          if (lost && !lostAnswer(spent) && saysNothing(spent)) return giveUp();
          finish(() => reject(new BridgeCallError("door_refused", askRefusalSentence(spent))));
        })();
      };
      if (gone.aborted) return onGone();
      if (expired) return giveUp();
      gone.addEventListener("abort", onGone, { once: true });
      draw();
    });
  try {
    const asked = await limited(door.ask(action, args), callMs);
    if (asked.state !== "awaiting") {
      if (asked.ok) return ran(asked);
      throw new BridgeCallError("door_refused", askRefusalSentence(asked));
    }
    const requestId = asked.requestId;
    const stop = (): unknown => (gone.aborted ? gone.reason : expired ? new BridgeCallError("timeout") : null);
    if (stop()) {
      declineOnce(requestId);
      throw stop();
    }
    let request: AppRequest | null;
    try {
      request = await limited(deps.readRequest(requestId), callMs);
    } catch (err) {
      declineOnce(requestId);
      throw err instanceof BridgeCallError ? err : new BridgeCallError("door_refused", ACTION_FAILED);
    }
    if (!request || request.request_id !== requestId) {
      // The request store is dark for this org, or the request is not the member's.
      declineOnce(requestId);
      throw new BridgeCallError("door_refused", NO_CARD_SENTENCE);
    }
    if (stop()) {
      declineOnce(requestId);
      throw stop();
    }
    const shown: AppRequest = request;
    // Task 5937. The member approved this request before, and the spend did not run. The card has no
    // Approve. "Try again" spends the request once. A refusal of a rule closes it on the server.
    if (shown.state === "approved") return await tryAgain(shown, null, false);
    const approveKey = deps.newKey();
    const declineKey = deps.newKey();

    return await new Promise<unknown>((resolve, reject) => {
      let settled = false;
      // Fix round P2: Approve commits the ask. Then no timer and no gone frame declines it,
      // and the spend runs to its end. A gone frame drops only the answer (the dispatcher).
      let committed = false;
      let busy: AppRequestDecision | null = null;
      let error: string | null = null;
      const finish = (end: () => void) => {
        if (settled) return;
        settled = true;
        gone.removeEventListener("abort", onGone);
        onExpire = null;
        deps.show(null, requestId);
        end();
      };
      // D6 and D5, for an ask that is not committed: remove the card, spend nothing, decline once.
      const end = (reason: unknown) => finish(() => {
        declineOnce(requestId);
        reject(reason);
      });
      const onGone = () => {
        if (committed) deps.show(null, requestId);
        else end(gone.reason);
      };
      onExpire = () => {
        if (!committed) end(new BridgeCallError("timeout"));
      };
      const draw = () => {
        if (!settled && !gone.aborted) deps.show({ request: shown, busy, error, decide });
      };
      // A decision that did not land keeps the card with its error. Approve and Decline try again.
      const missed = (err: unknown) => {
        committed = false;
        busy = null;
        if (gone.aborted) return end(gone.reason);
        if (expired) return end(new BridgeCallError("timeout"));
        error = err instanceof Error && err.message ? err.message : ACTION_FAILED;
        draw();
      };
      const decide = (decision: AppRequestDecision) => {
        if (settled || busy) return;
        busy = decision;
        error = null;
        committed = decision === "approve";
        draw();
        void (async () => {
          if (decision === "decline") {
            try {
              await limited(deps.decideRequest(requestId, "decline", declineKey), callMs);
            } catch (err) {
              if (!settled) missed(err);
              return;
            }
            finish(() => reject(new BridgeCallError("door_refused", DECLINED_SENTENCE)));
            return;
          }
          try {
            await limited(deps.decideRequest(requestId, "approve", approveKey), callMs);
          } catch (err) {
            if (!settled) missed(err);
            return;
          }
          if (core) {
            const end = await spendCore(requestId, false);
            finish(() => (end.kind === "ran" ? resolve(ran(end.answer))
              : reject(end.kind === "retry" ? new BridgeCallError("door_refused", end.lost ? UNSURE_SENTENCE : RETRY_SENTENCE) : leave(shown, end))));
            return;
          }
          let spent: DoorAnswer;
          try {
            spent = await limited(door.spend!(action, requestId), callMs);
          } catch {
            spent = { ok: false, message: ACTION_FAILED, status: 0 };
          }
          // Task 6499. A lost answer is not a refusal. Read the request back: it ran, or the card stays and
          // "Try again" spends the same request.
          if (!spent.ok && lostAnswer(spent)) {
            const now = await readBack(requestId);
            if (now?.state === "done") return finish(() => resolve({ ok: true }));
            // A raw fault rolls the write back. A request that is still approved after it did not run, so it is a refusal.
            if (now === null || (now.state === "approved" && spent.status !== 500)) {
              return finish(() => {
                tryAgain({ ...shown, state: "approved" }, LOST_SENTENCE, true).then(resolve, reject);
              });
            }
          }
          finish(() => (spent.ok ? resolve(ran(spent)) : reject(new BridgeCallError("door_refused", askRefusalSentence(spent)))));
        })();
      };
      gone.addEventListener("abort", onGone, { once: true });
      draw();
    });
  } finally {
    clearTimeout(clock);
  }
}
