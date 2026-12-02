import { ApiError } from "./api";

/**
 * WS-STU I1b. The notice of a refused rollback or enable.
 *
 * The gateway can refuse with 422 `graph_invalid` and a list of issues, for
 * example `needs_connection`. `ApiError.message` is then the JSON of the
 * detail, so the member would read raw JSON. This gives the plain sentences
 * of the issues, joined by a space. Each other error keeps its message.
 *
 * The issues belong to the version that the route makes live, not to the
 * draft on the canvas, so the caller does not put them on the nodes.
 */
export function refusalNotice(e: unknown): string {
  if (e instanceof ApiError) {
    // An entry that is null, or has no text message, is skipped.
    const sentences = e
      .issues()
      .map((i) => (i && typeof i.message === "string" ? i.message.trim() : ""))
      .filter((m) => m.length > 0);
    if (sentences.length) return sentences.join(" ");
  }
  return String(e instanceof Error ? e.message : e);
}
