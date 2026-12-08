/**
 * STU task 4848 fence: a Studio form that submits to a logic action. It sends its own inputs, its
 * lines and one client key. It keeps the key on a resend, and makes a new one after a success or an
 * edit. A hidden input is not checked and not sent. A refusal shows the words of the door.
 *
 * Mutation 1: make `afterLogicSend` call `initialLogicState` on a refusal. "keeps the key ..." turns red.
 * Mutation 2: drop `key: makeKey()` from `editInput`. "makes a new key after an edit" turns red.
 * Mutation 3: check every input in `checkLogicForm`, not `shownFields`. "hides a when input ..." turns red.
 * Mutation 4: map a refusal code to a sentence in `sendArgs`. "shows the message of the door" turns red.
 * Mutation 5 (verifier P2): drop the `sentKey` branch of `afterLogicSend`. "keeps an edit made while
 * the send was pending" turns red, because a success then wipes the newer edit.
 */
import { describe, expect, it } from "vitest";

import type { ActionResult, StudioDataDoor } from "./dataDoor";
import {
  addRow, afterLogicSend, checkLogicForm, editInput, editRow, initialLogicState, isShown, logicFieldErrors, logicFormSpec,
  newFormKey, removeRow, rowFieldKey, sendArgs, sendRecord, shownFields, type LogicState,
} from "./formModel";
import type { ViewDef } from "./manifest";
import { createRealDoor, mapAnswer } from "./realDoor";
import { mapView } from "./viewBlocks";

const ITEM = "11111111-1111-4111-8111-111111111111";
const HERE = "22222222-2222-4222-8222-222222222222";
const THERE = "33333333-3333-4333-8333-333333333333";

/** The movement form of `operations_apps.md` §5.7, cut down: kind, and lines with a transfer target. */
const VIEW: Pick<ViewDef, "inputs" | "lines"> = {
  inputs: [
    { key: "kind", type: "select", required: true, options: ["receipt", "issue", "transfer"] },
    { key: "source", type: "text" },
  ],
  lines: {
    label: "Lines", max: 3,
    fields: [
      { key: "item", type: "relation", to: "item", required: true },
      { key: "location", type: "relation", to: "location", required: true },
      { key: "qty", type: "number", required: true },
      { key: "to_location", type: "relation", to: "location", required: true, when: { field: "kind", values: ["transfer"] } },
    ],
  },
};
const spec = logicFormSpec(VIEW);

/** A key maker that counts, so a test can see when a new key is made. */
function keys() {
  let n = 0;
  return () => `k${++n}`;
}

/** A filled form: one line, with the kind given. */
function filled(kind: string, make = keys()): LogicState {
  let s = initialLogicState(spec, make);
  s = editInput(s, "kind", kind, make);
  s = editRow(s, 0, "item", ITEM, make);
  s = editRow(s, 0, "location", HERE, make);
  s = editRow(s, 0, "qty", "2", make);
  return s;
}

/** A door that records each call and answers from a list. */
function fakeDoor(answers: Array<ActionResult | Error>) {
  const calls: Array<{ action: string; args: Record<string, unknown> | undefined; opts?: { view?: string } }> = [];
  const door: StudioDataDoor = {
    scope: "app:live",
    read: async () => [],
    run: async (action, args, opts) => {
      calls.push(opts === undefined ? { action, args } : { action, args, opts });
      const a = answers.shift() ?? { ok: true };
      if (a instanceof Error) throw a;
      return a;
    },
  };
  return { door, calls };
}

describe("the spec of a logic form", () => {
  it("turns the inputs and the lines of the view into field specs and conditions", () => {
    expect(spec.fields.map((f) => f.key)).toEqual(["kind", "source"]);
    expect(spec.fields[0]).toMatchObject({ type: "select", required: true, options: ["receipt", "issue", "transfer"] });
    expect(spec.lines).toMatchObject({ key: "lines", label: "Lines", max: 3 });
    expect(spec.lines?.fields.find((f) => f.key === "item")).toMatchObject({ type: "relation", to: "item" });
    expect(spec.lines?.when).toEqual({ to_location: { field: "kind", values: ["transfer"] } });
  });
});

describe("a when input", () => {
  it("hides a when input until its select holds a listed value", () => {
    const lines = spec.lines!;
    const s = filled("receipt");
    expect(isShown(lines, "to_location", s.rows[0].drafts, s.drafts)).toBe(false);
    expect(shownFields(lines, s.rows[0].drafts, s.drafts).map((f) => f.key)).toEqual(["item", "location", "qty"]);
    const t = editInput(s, "kind", "transfer");
    expect(shownFields(lines, t.rows[0].drafts, t.drafts).map((f) => f.key)).toContain("to_location");
    // A hidden required input is not checked and not sent.
    const r = checkLogicForm(spec, s);
    expect(r.ok).toBe(true);
    if (r.ok) expect((r.body.lines as Record<string, unknown>[])[0]).not.toHaveProperty("to_location");
    // A shown required input is checked.
    const bad = checkLogicForm(spec, t);
    expect(bad).toMatchObject({ ok: false, first: rowFieldKey("lines", 0, "to_location") });
  });
});

describe("the body of a submit", () => {
  it("holds the inputs, the lines and the client key, in the shape of the logic input", () => {
    const s = editRow(filled("transfer"), 0, "to_location", THERE, () => "fixed");
    const r = checkLogicForm(spec, s);
    expect(r).toEqual({
      ok: true,
      body: { kind: "transfer", lines: [{ item: ITEM, location: HERE, qty: 2, to_location: THERE }], key: "fixed" },
    });
  });

  it("names the bad input of a row by its row, and focuses the first one", () => {
    let s = filled("receipt");
    s = addRow(s, spec);
    const r = checkLogicForm(spec, s);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(Object.keys(r.errors).sort()).toEqual(["lines-1-item", "lines-1-location", "lines-1-qty"]);
    expect(r.first).toBe("lines-1-item");
  });

  it("adds rows up to the cap, and keeps the last row", () => {
    let s = initialLogicState(spec);
    for (let i = 0; i < 5; i++) s = addRow(s, spec);
    expect(s.rows).toHaveLength(3);
    expect(new Set(s.rows.map((r) => r.id)).size).toBe(3);
    s = removeRow(removeRow(removeRow(s, 0), 0), 0);
    expect(s.rows).toHaveLength(1);
  });
});

describe("the client key", () => {
  it("makes one UUID for each open form", () => {
    const a = newFormKey();
    expect(a).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(newFormKey()).not.toBe(a);
  });

  it("makes a new key after an edit of an input, of a row, and of the rows", () => {
    const s = initialLogicState(spec, () => "k0");
    expect(editInput(s, "source", "PO 1", () => "k1").key).toBe("k1");
    expect(editRow(s, 0, "qty", "3", () => "k2").key).toBe("k2");
    expect(addRow(s, spec, () => "k3").key).toBe("k3");
    expect(removeRow(addRow(s, spec, () => "k3"), 1, () => "k4").key).toBe("k4");
  });

  it("submits once with the key, keeps the key on a resend after a lost answer and a 503, and makes a new one after a success", async () => {
    const make = keys();
    let state = editRow(filled("receipt", make), 0, "qty", "2", () => "K");
    const busyText = "This app is busy now. Try again in a moment.";
    const { door, calls } = fakeDoor([new Error("lost"), { ok: false, message: busyText }, { ok: true }]);
    const busy = { current: false };
    const send = async () => {
      const r = checkLogicForm(spec, state);
      if (!r.ok) throw new Error("bad form");
      const out = await sendArgs(door, "post", r.body, busy);
      if (out.kind !== "sent") throw new Error("busy");
      return afterLogicSend(spec, state, out, { savedMessage: "Sent" }, make);
    };
    // A second press while the first is pending sends nothing.
    const first = send();
    const second = await sendArgs(door, "post", {}, busy);
    expect(second).toEqual({ kind: "busy" });
    let out = await first;
    expect(out.state.key).toBe("K");
    state = out.state;
    out = await send();
    expect(out.status?.text).toBe(busyText);
    expect(out.state.key).toBe("K");
    state = out.state;
    out = await send();
    expect(out.toast).toBe("Sent");
    expect(out.state.key).not.toBe("K");
    expect(out.state.drafts.kind).toBe("");
    expect(calls.map((c) => [c.action, c.args?.key])).toEqual([["post", "K"], ["post", "K"], ["post", "K"]]);
    expect(calls[0].args).not.toHaveProperty("data");
  });

  it("keeps the key after a refusal, so a resend of the same values posts once", async () => {
    const state = editRow(filled("receipt"), 0, "qty", "2", () => "K");
    const { door } = fakeDoor([{ ok: false, message: "The item is not known.", data: { fieldErrors: {} } }]);
    const r = checkLogicForm(spec, state);
    if (!r.ok) throw new Error("bad form");
    const out = await sendArgs(door, "post", r.body, { current: false });
    if (out.kind !== "sent") throw new Error("busy");
    const next = afterLogicSend(spec, state, out, { savedMessage: "Sent" });
    expect(next.state).toBe(state);
    expect(next.state.key).toBe("K");
  });
});

describe("an edit while the send is pending (verifier finding P2)", () => {
  /** Press, edit while the door has not answered, then answer with `answer`. */
  async function pressEditAnswer(answer: ActionResult) {
    const make = keys();
    const pressed = editRow(filled("receipt", make), 0, "qty", "2", () => "SENT");
    let release!: () => void;
    const gate = new Promise<void>((r) => { release = r; });
    const door: StudioDataDoor = {
      scope: "app:live", read: async () => [],
      run: async () => { await gate; return answer; },
    };
    const r = checkLogicForm(spec, pressed);
    if (!r.ok) throw new Error("bad form");
    const pending = sendArgs(door, "post", r.body, { current: false });
    // The member edits while the send is pending: a new value and a newer key.
    const current = editInput(pressed, "source", "PO 7", () => "NEWER");
    release();
    const out = await pending;
    if (out.kind !== "sent") throw new Error("busy");
    return afterLogicSend(spec, current, out, { savedMessage: "Sent", sentKey: pressed.key }, make);
  }

  it("keeps an edit made while the send was pending, and its newer key, after a 503", async () => {
    const next = await pressEditAnswer({ ok: false, message: "This app is busy now. Try again in a moment." });
    expect(next.state.drafts.source).toBe("PO 7");
    expect(next.state.key).toBe("NEWER");
    expect(next.status?.text).toBe("This app is busy now. Try again in a moment.");
  });

  it("keeps an edit made while the send was pending after a success: the edit is a new intent", async () => {
    const next = await pressEditAnswer({ ok: true });
    expect(next.toast).toBe("Sent");
    expect(next.state.drafts.source).toBe("PO 7");
    expect(next.state.key).toBe("NEWER");
  });

  it("empties the form after a success with no edit while pending", async () => {
    const make = keys();
    const s = filled("receipt", make);
    const next = afterLogicSend(spec, s, { kind: "sent", ok: true, message: null, fieldErrors: {} },
      { savedMessage: "Sent", sentKey: s.key }, make);
    expect(next.state.drafts.kind).toBe("");
    expect(next.state.key).not.toBe(s.key);
  });
});

describe("a refusal", () => {
  it("shows the message of the door, through the real door, with no code map", async () => {
    const message = "Each inward line takes a rate, and no other line does.";
    let sent: unknown = null;
    const fetchImpl = (async (_url: string, init?: { body?: string }) => {
      sent = JSON.parse(String(init?.body));
      return {
        status: 422,
        json: async () => ({ detail: { code: "bad_input", message, rule: null, fieldErrors: [] } }),
        headers: { get: () => null },
      };
    }) as unknown as typeof fetch;
    const door = createRealDoor({
      packageId: "44444444-4444-4444-8444-444444444444",
      actions: [{ id: "post", uses: "logic:ops_post_stock" }], fetchImpl,
    });
    const state = editRow(filled("receipt"), 0, "qty", "2", () => "K");
    const r = checkLogicForm(spec, state);
    if (!r.ok) throw new Error("bad form");
    const out = await sendArgs(door, "post", r.body, { current: false });
    if (out.kind !== "sent") throw new Error("busy");
    expect(sent).toEqual({ kind: "receipt", lines: [{ item: ITEM, location: HERE, qty: 2 }], key: "K" });
    const next = afterLogicSend(spec, state, out, { savedMessage: "Sent" });
    expect(next.status).toEqual({ ok: false, text: message });
    expect(next.state.key).toBe("K");
  });
});

// STU-E3-2a. A form view sends its view id with its submit. Mutation: drop `opts` in `sendArgs`, and
// the first case turns red. Mutation: always pass an opts object, and the second case turns red.
describe("the view id of a form submit", () => {
  it("a form view sends its view id, for a record form and for a logic form", async () => {
    const { door, calls } = fakeDoor([{ ok: true }, { ok: true }]);
    await sendRecord(door, "object:visit.create", { site: "A" }, { current: false }, undefined, { view: "new_visit" });
    await sendArgs(door, "post", { kind: "receipt", key: "K" }, { current: false }, { view: "post_form" });
    expect(calls).toEqual([
      { action: "object:visit.create", args: { data: { site: "A" } }, opts: { view: "new_visit" } },
      { action: "post", args: { kind: "receipt", key: "K" }, opts: { view: "post_form" } },
    ]);
  });

  it("a dialog with no view and a row action send no view id", async () => {
    const { door, calls } = fakeDoor([{ ok: true }, { ok: true }, { ok: true }]);
    await sendRecord(door, "object:visit.update", { site: "B" }, { current: false }, { id: "r1" });
    await sendArgs(door, "close_visit", { id: "r1" }, { current: false });
    await sendArgs(door, "close_visit", { id: "r1" }, { current: false }, {});
    expect(calls.every((c) => !("opts" in c))).toBe(true);
  });

  it("the form block of a view carries the view id, so its form can send it", () => {
    const actions = [{ id: "add", uses: "object:visit.create" }, { id: "post", uses: "logic:ops_post_stock" }];
    const objects = [{ name: "visit", label: "Visit", fields: [{ key: "site", type: "text" }] }];
    const ctx = { actions, objects, owner: true } as unknown as Parameters<typeof mapView>[1];
    const record = mapView({ id: "new_visit", block: "form", object: "visit" } as ViewDef, ctx);
    const logic = mapView({ id: "post_form", block: "form", submit: "post", ...VIEW } as ViewDef, ctx);
    expect(record).toMatchObject({ kind: "form", view: "new_visit" });
    expect(logic).toMatchObject({ kind: "form", view: "post_form" });
  });
});

// OPM-1e-3. The door names the input of a `bad_input` as `lines.<index>.<key>`. The form shows the
// sentence under that input of that line. Mutation 6: return `out.fieldErrors` as it came from
// `logicFieldErrors`. "a receipt with no rate shows the sentence at the rate" turns red.
describe("a bad_input that names an input of a line (OPM-1e-3)", () => {
  const rated = logicFormSpec({
    inputs: [{ key: "kind", type: "select", required: true, options: ["receipt", "issue"] }],
    lines: {
      label: "Lines", max: 3,
      fields: [
        { key: "qty", type: "number", required: true },
        { key: "rate", type: "money", label: "Rate", when: { field: "kind", values: ["receipt"] } },
      ],
    },
  });
  const TEXT = "This line brings stock in, so it needs a rate. Enter the rate.";
  /** The 422 of the door for a receipt whose line `index` has no rate, through the real map. */
  const refusal = (index: number, field = "rate") => mapAnswer(422, { detail: {
    code: "bad_input", message: `Line ${index + 1}: ${TEXT}`, rule: null,
    fieldErrors: [{ field: `lines.${index}.${field}`, message: TEXT }],
  } });
  const twoLines = (kind: string) => {
    const make = keys();
    let s = addRow(initialLogicState(rated, make), rated, make);
    s = editInput(s, "kind", kind, make);
    s = editRow(s, 0, "qty", "1", make);
    return editRow(s, 1, "qty", "2", make);
  };
  const sendAnd = async (state: LogicState, answer: ActionResult) => {
    const { door } = fakeDoor([answer]);
    const out = await sendArgs(door, "post", { key: state.key }, { current: false });
    if (out.kind !== "sent") throw new Error("busy");
    return afterLogicSend(rated, state, out, { savedMessage: "Sent", sentKey: state.key });
  };

  it("a receipt with no rate shows the sentence at the rate of its line, and focuses it", async () => {
    const state = twoLines("receipt");
    const next = await sendAnd(state, refusal(1));
    expect(next.errors).toEqual({ [rowFieldKey("lines", 1, "rate")]: TEXT });
    expect(next.focus).toBe(rowFieldKey("lines", 1, "rate"));
    expect(next.status).toBeNull();
    expect(next.state).toBe(state);
  });

  it("a line input that does not show goes to the status line with its line number", async () => {
    const next = await sendAnd(twoLines("issue"), refusal(0));
    expect(next.errors).toEqual({});
    expect(next.status).toEqual({ ok: false, text: `Line 1: ${TEXT}` });
  });

  it("an input of the form shows at that input, and a refusal with no field keeps the door's sentence", async () => {
    const own = await sendAnd(twoLines("receipt"), mapAnswer(422, { detail: {
      code: "bad_input", message: "Pick a kind.", rule: null, fieldErrors: [{ field: "kind", message: "Pick a kind." }],
    } }));
    expect(own.errors).toEqual({ kind: "Pick a kind." });
    const fixed = "The input does not fit this logic module, so send the input that it declares.";
    const none = await sendAnd(twoLines("receipt"), mapAnswer(422, { detail: {
      code: "bad_input", message: fixed, rule: null, fieldErrors: [],
    } }));
    expect(none.errors).toEqual({});
    expect(none.status).toEqual({ ok: false, text: fixed });
  });

  it("after an edit while the send was pending, a line error shows in the status line", async () => {
    const state = twoLines("receipt");
    const { door } = fakeDoor([refusal(1)]);
    const out = await sendArgs(door, "post", { key: state.key }, { current: false });
    if (out.kind !== "sent") throw new Error("busy");
    const edited = removeRow(state, 0, () => "newer");
    const next = afterLogicSend(rated, edited, out, { savedMessage: "Sent", sentKey: state.key });
    expect(next.errors).toEqual({});
    expect(next.status?.text).toBe(`Line 2: ${TEXT}`);
  });

  it("names no line of another lines key, and keeps it as it came", () => {
    const placed = logicFieldErrors(rated, twoLines("receipt"), { "parts.0.rate": "x", "lines.9.rate": "y" });
    expect(placed.errors).toEqual({ "parts.0.rate": "x", "Line 10": "y" });
    expect(placed.rows).toEqual({});
  });
});
