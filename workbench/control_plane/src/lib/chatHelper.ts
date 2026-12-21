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
 * With the flag off or unset, each route sends the same request as before,
 * byte for byte. The flag is off in code. Only Aroh's
 * `workbench.env.local.template` names it.
 *
 * Fences: `app/api/chat/suggestions/route.gateway.test.ts` and
 * `app/api/chat/sessions/[sessionId]/compact/route.gateway.test.ts`.
 */
import { GATEWAY_URL, gatewayFetch, gatewayHeaders } from "@/lib/gateway";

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
