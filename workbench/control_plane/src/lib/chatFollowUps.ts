/**
 * The follow-ups that a model writes for the last exchange (task 4002, and
 * task 4419 for the gray text in the box). The gate is gone: the chat asks once
 * for each finished answer, for each member. The top item is the gray text
 * (`lib/chatGhost.ts`).
 *
 * R6: the gateway still accepts a stored or sent `follow_up_suggestions` key
 * and ignores it, so an old client gets no 400. A later release drops the key.
 */

/** The follow-up texts for the last exchange, or none. */
export async function requestFollowUps(
  exchange: { userMessage: string; assistantMessage: string; agentName: string },
  signal?: AbortSignal,
  fetcher: typeof fetch = fetch,
): Promise<string[]> {
  const res = await fetcher("/api/chat/suggestions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(exchange),
    signal,
  });
  const body = (await res.json()) as { suggestions?: unknown };
  return Array.isArray(body.suggestions)
    ? (body.suggestions as unknown[]).filter((s): s is string => typeof s === "string")
    : [];
}
