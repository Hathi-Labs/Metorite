// The words of an action that ended badly stay on the page (task 6736).
//
// Mutations that these tests catch: return "retry" for a failed action. Drop
// `final` from `listRows`. Read only `error` and not `detail`. Say "Try again"
// when no answer came. Show the id of a row. Take an answer with no `ok` as
// good. Put a kept row at the top. Lose the caution of the first try.
import { describe, expect, it } from "vitest";

import { describeFailure } from "@/lib/apiError";

import { afterLoad } from "./approvalLink";
import {
  FAILED_FALLBACK, keepAfter, type Kept, listRows, NO_ANSWER, NO_HANDLER, NOT_TAKEN, outcomeOf,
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
        kind: "kept", words: NOT_TAKEN,
      });
    }
  });

  it.each([[null, null], [504, {}], [502, null], [500, {}], [200, {}], [200, null]])(
    "says that the action may still run when no answer came (%s)",
    (status, body) => {
      expect(outcomeOf("approve", status, body)).toEqual({
        kind: "kept", words: NO_ANSWER, final: false,
      });
      expect(NO_ANSWER).not.toMatch(/try again/i);
    },
  );

  it.each([
    "run 0f8fad5b-d9cb-469f-a165-70867728950e is not paused",
    "no run 0f8fad5b-d9cb-469f-a165-70867728950e",
  ])("shows no id of a run: %s", (error) => {
    expect(outcomeOf("approve", 200, { ok: false, status: "failed", error })).toEqual({
      kind: "kept", words: FAILED_FALLBACK, final: true,
    });
  });

  it("says in plain words that no code runs the action", () => {
    const error = "no handler registered for action 'crm.update'";
    expect(outcomeOf("approve", 200, { ok: false, error })).toMatchObject({ words: NO_HANDLER });
  });

  it("shows the detail of a refusal, and keeps the buttons", () => {
    // The 403 of the gateway names permissions. The shared plain words do not.
    const detail = "Forbidden: missing permission(s) ['admin:members:read'].";
    expect(outcomeOf("approve", 403, { detail })).toEqual({
      kind: "retry", words: describeFailure(403),
    });
    const limit = "Too many approvals. Wait a minute.";
    expect(outcomeOf("approve", 429, { detail: limit })).toEqual({ kind: "retry", words: limit });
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

const at = (id: string, minute: number) => ({ id, created_at: `2026-12-24T06:0${minute}:00Z` });
const shown = (l: ReturnType<typeof listRows<{ id: string }>>) =>
  l.map((x) => (x.kept ? `${x.row.id} kept` : x.row.id));

describe("listRows", () => {
  it("keeps a crashed action in its own place after the next read", () => {
    const next = afterLoad(
      { rows: [at("a", 3), at("b", 2), at("c", 1)], load: "ok" },
      { ok: true, rows: [at("a", 3), at("c", 1)] },
    );
    const kept = { b: { row: at("b", 2), words: STOPPED, final: true } };
    expect(shown(listRows(next.rows, kept))).toEqual(["a", "b kept", "c"]);
    expect(shown(listRows([], kept))).toEqual(["b kept"]);
  });

  it("gives no buttons back when an old read still lists the crashed action", () => {
    expect(shown(listRows([row("a"), row("b")], keptOf("a", true)))).toEqual(["b", "a kept"]);
  });

  it("gives the buttons back when the server says that the row still waits", () => {
    expect(shown(listRows([row("a")], keptOf("a", false)))).toEqual(["a"]);
  });

  it("keeps a row while its approve runs, although the queue lost it", () => {
    expect(shown(listRows([at("a", 3)], {}, { b: at("b", 2) }))).toEqual(["a", "b"]);
    expect(shown(listRows([at("a", 3)], {}, { a: at("a", 3) }))).toEqual(["a"]);
  });
});

describe("keepAfter", () => {
  const lost = { kind: "kept" as const, words: NO_ANSWER, final: false };
  const taken = { kind: "kept" as const, words: NOT_TAKEN, final: false };
  it("keeps the caution of a lost answer when the second try did nothing", () => {
    const first = keepAfter(row("a"), lost, undefined);
    expect(keepAfter(row("a"), taken, first).words).toBe(NO_ANSWER);
    expect(keepAfter(row("a"), taken, undefined).words).toBe(NOT_TAKEN);
  });
  it("takes the new words when the second try says more", () => {
    const first = keepAfter(row("a"), taken, undefined);
    expect(keepAfter(row("a"), lost, first).words).toBe(NO_ANSWER);
    expect(keepAfter(row("a"), { kind: "kept", words: STOPPED, final: true }, first)).toMatchObject({
      words: STOPPED, final: true,
    });
  });
});
