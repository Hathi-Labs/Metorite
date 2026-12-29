/**
 * The gateway door of the two small chat helpers (task 6408): the follow-up
 * suggestions and the compaction of a long chat.
 *
 * Each helper route calls the gateway's `/v1/chat/completions` with the LLM
 * bearer and no member. A box with a per-box deployment key refuses that call,
 * because the member chooses the organization that pays. So on Aroh the
 * suggestions were always empty, and each compaction failed.
 *
 * With the server flag `CHAT_HELPER_VIA_GATEWAY` on (`1` or `true`), a helper
 * route calls `POST /chat/helper-completion` with `gatewayHeaders`. The gateway
 * reads the member from the session and makes the one model call as that
 * member (`gateway/routes/chat_helper.py`). The answer is `{ content }`.
 *
 * A SECOND flag, `CHAT_DIRECT_VIA_GATEWAY`, moves the direct mode of the chat
 * (`mode: "litellm"` of `app/api/agent/chat/route.ts`) to
 * `POST /chat/helper-stream` (task 6800). That door answers the OpenAI chat
 * stream, frame by frame. The flags are apart, because the owner approved the
 * first one on Aroh for the suggestions and the compaction only.
 *
 * With its flag off or unset, a route sends the same request as before, byte
 * for byte. Both flags are off in code. Aroh's `workbench.env.local.template`
 * sets the first one, and no template names the second one.
 *
 * Fences: `app/api/chat/suggestions/route.gateway.test.ts`,
 * `app/api/chat/sessions/[sessionId]/compact/route.gateway.test.ts` and
 * `app/api/agent/chat/route.gateway.test.ts`.
 */
import { GATEWAY_URL, gatewayFetch, gatewayHeaders } from "@/lib/gateway";
import { codeForStatus, isRunErrorCode, type RunErrorCode } from "@/lib/runErrors";

/** The kinds that the gateway door takes. It refuses any other with a 422. */
export type ChatHelperKind = "suggestions" | "compact";

/** One message of the call. */
export interface ChatHelperMessage {
  role: "system" | "user" | "assistant";
  content: string;
}

/** The fields of the call, other than the kind. */
export interface ChatHelperRequest {
  model: string;
  max_tokens: number;
  temperature: number;
  messages: ChatHelperMessage[];
}

/** Whether the helper routes call the gateway door. Read on each request. */
export function chatHelperViaGateway(
  env: string | undefined = process.env.CHAT_HELPER_VIA_GATEWAY,
): boolean {
  return isOn(env);
}

/** Whether the direct chat mode calls the gateway door. Read on each request. */
export function chatDirectViaGateway(
  env: string | undefined = process.env.CHAT_DIRECT_VIA_GATEWAY,
): boolean {
  return isOn(env);
}

function isOn(env: string | undefined): boolean {
  const v = (env ?? "").trim().toLowerCase();
  return v === "1" || v === "true";
}

/**
 * The one call to the gateway door, as the signed-in member.
 *
 * @throws {NoIdentityError} when nobody is signed in (`gatewayHeaders`).
 */
export async function fetchChatHelper(
  kind: ChatHelperKind,
  request: ChatHelperRequest,
  signal?: AbortSignal,
): Promise<Response> {
  return gatewayFetch(`${GATEWAY_URL}/chat/helper-completion`, {
    method: "POST",
    headers: await gatewayHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ kind, ...request }),
    ...(signal ? { signal } : {}),
  });
}

/** The text of a door answer: `content`, or "" when it is absent. */
export function chatHelperContent(data: unknown): string {
  const content = (data as { content?: unknown } | null)?.content;
  return typeof content === "string" ? content : "";
}

/**
 * The one call to the streamed door, as the signed-in member. The door picks the
 * size of the answer, so the body names the model and the messages only.
 *
 * @throws {NoIdentityError} when nobody is signed in (`gatewayHeaders`).
 */
export async function fetchChatStream(
  request: { model: string; messages: { role: string; content: string }[] },
  signal: AbortSignal,
): Promise<Response> {
  return gatewayFetch(`${GATEWAY_URL}/chat/helper-stream`, {
    method: "POST",
    headers: await gatewayHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(request),
    signal,
  });
}

/** A failure of the streamed door, in the words of the chat's error event. */
export interface ChatStreamFault {
  content: string;
  code: RunErrorCode;
}

/** Read `{ code, message }`. The status names the cause when the code does not. */
function faultOf(raw: unknown, status: number): ChatStreamFault {
  const v = (raw ?? {}) as { code?: unknown; message?: unknown };
  return {
    content: typeof v.message === "string" && v.message ? v.message : `status ${status}`,
    code: isRunErrorCode(v.code) ? v.code : codeForStatus(status),
  };
}

/** The refusal in the body of an answer that is not 200 (`{ detail: … }`). */
export function chatStreamRefusal(status: number, text: string): ChatStreamFault {
  try {
    return faultOf((JSON.parse(text) as { detail?: unknown } | null)?.detail, status);
  } catch {
    return faultOf(null, status);
  }
}

/** The fault that the door puts in a frame after the answer started, or null. */
export function chatStreamFrameFault(frame: unknown): ChatStreamFault | null {
  const error = (frame as { error?: unknown } | null)?.error;
  return error ? faultOf(error, 502) : null;
}
