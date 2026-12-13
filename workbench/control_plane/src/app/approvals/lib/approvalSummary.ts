/**
 * The row title of one pending action in the approval queue (task 6288).
 *
 * An `approval.record` action carries `{kind, summary, args}`. The summary
 * says what the member approves, so the row shows it. Other actions keep
 * their action name. The gateway `_action_title` follows the same order.
 */

/** The longest title the row shows. */
export const TITLE_MAX = 120;

const words = (s: string): string => s.split(/[._\-\s]+/).join(" ").trim();

export function rowTitle(
  action: string,
  payload: unknown,
): { title: string; mono: boolean } {
  if (action !== "approval.record") return { title: action, mono: true };
  const p =
    payload && typeof payload === "object" && !Array.isArray(payload)
      ? (payload as Record<string, unknown>)
      : {};
  if (typeof p.summary === "string" && p.summary.trim()) {
    const s = p.summary.trim();
    const title = s.length <= TITLE_MAX ? s : `${s.slice(0, TITLE_MAX - 1).trimEnd()}…`;
    return { title, mono: false };
  }
  const kind = typeof p.kind === "string" ? words(p.kind) : "";
  if (kind) return { title: kind[0].toUpperCase() + kind.slice(1), mono: false };
  return { title: action, mono: true };
}
