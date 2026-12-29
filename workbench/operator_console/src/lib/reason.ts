// The reason of a hard act, for the record (OPC-ID-4b, task 7024).
//
// Client-safe. The Console keeps the words in `control_audit`, and Activity
// shows them.

/** The Console answers 422 to a longer one (`Reason` in its `main.py`). */
export const REASON_MAX = 500;

/** The part of a body for a reason that a person MAY give. A blank one sends no
 *  field at all, so a Console from before the field gets the body it knows. */
export function typedReason(typed: unknown): { reason?: string } {
  const words = typeof typed === "string" ? typed.trim() : "";
  return words ? { reason: words } : {};
}
