/**
 * STU-CF-R2 fence (verifier finding F1): a move that is no link click asks before it drops an edit.
 *
 * Mutation: return true in `mayLeave` for a dirty page with a "no".
 */
import { describe, expect, it } from "vitest";

import { LEAVE_QUESTION, mayLeave } from "./useLeaveGuard";

describe("mayLeave", () => {
  it("asks only with an unsaved edit, and obeys the answer", () => {
    const asked: string[] = [];
    expect(mayLeave(false, (q) => { asked.push(q); return false; })).toBe(true);
    expect(asked).toEqual([]);
    expect(mayLeave(true, (q) => { asked.push(q); return false; })).toBe(false);
    expect(mayLeave(true, () => true)).toBe(true);
    expect(asked).toEqual([LEAVE_QUESTION]);
  });
});
