// The words of an action that ended badly stay on the page (task 6736).
//
// Mutations that these tests catch: return "retry" for a failed action. Drop
// `final` from `splitRows`. Read only `error` and not `detail`. Say "Try again"
// when no answer came. Show the id of the row.
import { describe, expect, it } from "vitest";

import { afterLoad } from "./approvalLink";
import {
  ALREADY_DECIDED, FAILED_FALLBACK, type Kept, NO_ANSWER, outcomeOf, splitRows,
} from "./approvalOutcome";

/** `STOPPED_WITH_ERROR` and `CLAIM_LOST` of `action_broker/broker.py`. */
const STOPPED =
  "This action stopped with an error. It may have run. Check the result before you do it again.";
const LOST =
  "This action is already decided, or it could not be saved. This request did nothing. Refresh and look again.";

const row = (id: string) => ({ id });
const keptOf = (id: string, final: boolean): Record<string, Kept<{ id: string }>> => ({
  [id]: { row: row(id), words: STOPPED, final },
});

describe("outcomeOf approve", () => {
  it("lets a good answer leave the page", () => {
    expect(outcomeOf("approve", 200, { ok: true, status: "applied" })).toEqual({ kind: "done" });
  });

  it("keeps the words of a crashed action, for good", () => {
    expect(outcomeOf("approve", 200, { ok: false, status: "failed", error: STOPPED })).toEqual({
      kind: "kept", words: STOPPED, final: true,
    });
  });

  it("keeps the words of a refusal by the handler", () => {
    const said = "This contact has no phone number.";
    expect(outcomeOf("approve", 200, { ok: false, status: "failed", error: said })).toMatchObject({
      kind: "kept", words: said, final: true,
    });
  });

  it("never shows raw provider text, and still says to check", () => {
    const raw = '{"code":"INVALID_DATA","status":"error"}';
    expect(outcomeOf("approve", 200, { ok: false, status: "failed", error: raw })).toMatchObject({
      words: FAILED_FALLBACK,
    });
  });

  it("keeps a lost claim, and lets the next read decide about the buttons", () => {
    expect(outcomeOf("approve", 200, { ok: false, error: LOST })).toEqual({
      kind: "kept", words: LOST, final: false,
    });
  });

  it.each([
    "action '0f8fad5b-d9cb-469f-a165-70867728950e' is failed, not pending",
    "no pending action '0f8fad5b-d9cb-469f-a165-70867728950e'",
  ])("says a decided action in plain words: %s", (error) => {
    for (const act of ["approve", "reject"] as const) {
      expect(outcomeOf(act, 200, { ok: false, error })).toMatchObject({
        kind: "kept", words: ALREADY_DECIDED,
      });
    }
  });

  it.each([[null, null], [504, {}], [502, null], [500, {}]])(
    "says that the action may still run when no answer came (%s)",
    (status, body) => {
      expect(outcomeOf("approve", status, body)).toEqual({
        kind: "kept", words: NO_ANSWER, final: false,
      });
      expect(NO_ANSWER).not.toMatch(/try again/i);
    },
  );

  it("shows the detail of a refusal, and keeps the buttons", () => {
    const detail = "You cannot approve this action.";
    expect(outcomeOf("approve", 403, { detail })).toEqual({ kind: "retry", words: detail });
    expect(outcomeOf("approve", 422, { detail: [{ msg: "The id is not valid." }] })).toEqual({
      kind: "retry", words: "The id is not valid.",
    });
  });
});

describe("outcomeOf reject", () => {
  it.each([[null, null], [504, {}], [500, {}]])("keeps the buttons, because a reject runs nothing (%s)", (s, b) => {
    expect(outcomeOf("reject", s, b)).toEqual({
      kind: "retry", words: "Could not reject this action. Try again.",
    });
  });
});

describe("splitRows", () => {
  it("keeps a crashed action after the next read of the queue", () => {
    const next = afterLoad({ rows: [row("a"), row("b")], load: "ok" }, { ok: true, rows: [row("b")] });
    const { open, closed } = splitRows(next.rows, keptOf("a", true));
    expect(open.map((r) => r.id)).toEqual(["b"]);
    expect(closed.map((k) => [k.row.id, k.words])).toEqual([["a", STOPPED]]);
  });

  it("gives no buttons back when an old read still lists the crashed action", () => {
    const { open, closed } = splitRows([row("a"), row("b")], keptOf("a", true));
    expect(open.map((r) => r.id)).toEqual(["b"]);
    expect(closed).toHaveLength(1);
  });

  it("gives the buttons back when the server says that the row still waits", () => {
    const { open, closed } = splitRows([row("a")], keptOf("a", false));
    expect(open.map((r) => r.id)).toEqual(["a"]);
    expect(closed).toEqual([]);
  });
});
