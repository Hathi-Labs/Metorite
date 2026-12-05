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
 * - `gone` aborts (the 300 s end, a heartbeat kill, `frame_left` or an unmount): the model
 *   removes the card, spends nothing, and declines the request once (audit H1). A decline
 *   that fails is not retried, and the request expires on the server.
 *
 * Each network call has the 30 s limit of a call (`call_seconds`, audit H3). The wait for the
 * member has none here: the dispatcher holds the 300 s limit.
 *
 * The door words of a refused ask or spend are written for an agent, so the model maps
 * them to member sentences (audit H5, {@link askRefusalSentence}). Fence:
 * `screenAskModel.test.ts`.
 */
import { BridgeCallError, NO_ASK_REASON, SCREEN_CALL_LIMITS } from "@/app/build/apps/lib/ccBridge";
import type { AppRequest, AppRequestDecision, AppRequestState } from "@/lib/appRequest";
import type { DoorAnswer, StudioDataDoor } from "@/lib/studio/dataDoor";
import { ACTION_FAILED } from "@/lib/studio/TypedActionButton";

/** D4. The reason of a declined card. */
export const DECLINED_SENTENCE = "The member declined this change.";
/** D4 (H5). A 409 `request_expired`, `request_spent` or `request_mismatch`. */
export const STALE_SENTENCE = "This approval is no longer valid, so make the change again.";
/** D4 (H5). A 403 `approval_required`: no card can open for this app here. */
export const NO_CARD_SENTENCE = "This app cannot ask for an approval here.";

/** The codes of a 409 that mean the request can no longer run. */
const STALE_CODES: ReadonlySet<string> = new Set(["request_expired", "request_spent", "request_mismatch"]);

/** D4 (H5). The member sentence of a refused ask or spend. Each other answer keeps the sentence of `mapAnswer`. */
export function askRefusalSentence(answer: Pick<DoorAnswer, "status" | "code" | "message">): string {
  if (answer.status === 409 && typeof answer.code === "string" && STALE_CODES.has(answer.code)) return STALE_SENTENCE;
  if (answer.status === 403 && answer.code === "approval_required") return NO_CARD_SENTENCE;
  return answer.message || ACTION_FAILED;
}

/** The card that waits for the member, as the view draws it. */
export interface OpenAskCard {
  request: AppRequest;
  /** The decision on its way. */
  busy: AppRequestDecision | null;
  /** Why the last approve did not land. Approve and Decline try again. */
  error: string | null;
  decide: (decision: AppRequestDecision) => void;
}

export interface ScreenAskDeps {
  door: StudioDataDoor;
  readRequest: (requestId: string) => Promise<AppRequest | null>;
  decideRequest: (requestId: string, decision: AppRequestDecision, key: string) => Promise<{ state: AppRequestState }>;
  /** One idempotency key for each decision, so a retry of a press decides once. */
  newKey: () => string;
  /** Draw the card, or remove it with null. */
  show: (card: OpenAskCard | null) => void;
  /** For a test. Default: `call_seconds` of `SCREEN_CALL_LIMITS`, in ms. */
  callMs?: number;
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
 * One `cc.door.run` of a screen (D4 to D6). It resolves with the answer of the spend, or it
 * throws a {@link BridgeCallError}. See the file header for each path.
 */
export async function runScreenAsk(
  deps: ScreenAskDeps, action: string, args: Record<string, unknown>, gone: AbortSignal,
): Promise<unknown> {
  const { door } = deps;
  const callMs = deps.callMs ?? SCREEN_CALL_LIMITS.call_seconds * 1000;
  if (!door.ask || !door.spend) throw new BridgeCallError("door_refused", NO_ASK_REASON);
  if (gone.aborted) throw gone.reason;
  // A decline with no retry (H1). A failure leaves the request to expire on the server.
  const declineOnce = (requestId: string) => {
    void limited(deps.decideRequest(requestId, "decline", deps.newKey()), callMs).catch(() => undefined);
  };

  const asked = await limited(door.ask(action, args), callMs);
  if (asked.state !== "awaiting") {
    if (asked.ok) return ran(asked);
    throw new BridgeCallError("door_refused", askRefusalSentence(asked));
  }
  const requestId = asked.requestId;
  if (gone.aborted) {
    declineOnce(requestId);
    throw gone.reason;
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
  if (gone.aborted) {
    declineOnce(requestId);
    throw gone.reason;
  }
  const shown: AppRequest = request;
  const approveKey = deps.newKey();
  const declineKey = deps.newKey();

  return new Promise<unknown>((resolve, reject) => {
    let settled = false;
    let busy: AppRequestDecision | null = null;
    let error: string | null = null;
    const finish = (end: () => void) => {
      if (settled) return;
      settled = true;
      gone.removeEventListener("abort", onGone);
      deps.show(null);
      end();
    };
    // D6: the frame went, or the 300 s ended. Remove the card, spend nothing, decline once.
    const onGone = () => finish(() => {
      declineOnce(requestId);
      reject(gone.reason);
    });
    const draw = () => {
      if (!settled) deps.show({ request: shown, busy, error, decide });
    };
    const decide = (decision: AppRequestDecision) => {
      if (settled || busy) return;
      busy = decision;
      error = null;
      draw();
      void (async () => {
        if (decision === "decline") {
          await limited(deps.decideRequest(requestId, "decline", declineKey), callMs).catch(() => undefined);
          finish(() => reject(new BridgeCallError("door_refused", DECLINED_SENTENCE)));
          return;
        }
        try {
          await limited(deps.decideRequest(requestId, "approve", approveKey), callMs);
        } catch (err) {
          if (settled) return;
          busy = null;
          error = err instanceof Error && err.message ? err.message : ACTION_FAILED;
          draw();
          return;
        }
        // The frame went while the approve was on its way: spend nothing (H1).
        if (settled || gone.aborted) return;
        let spent: DoorAnswer;
        try {
          spent = await limited(door.spend!(action, requestId), callMs);
        } catch (err) {
          finish(() => reject(err instanceof BridgeCallError ? err : new BridgeCallError("door_refused", ACTION_FAILED)));
          return;
        }
        finish(() => (spent.ok ? resolve(ran(spent)) : reject(new BridgeCallError("door_refused", askRefusalSentence(spent)))));
      })();
    };
    gone.addEventListener("abort", onGone, { once: true });
    draw();
  });
}
