/**
 * STU task 4848 fence: the form of a logic action renders its own inputs and its lines, hides a
 * `when` input until its select matches, stops "Add line" at the cap, and shows the words of a
 * refusal. The runner has no DOM, so the form renders to a string.
 *
 * Mutation 1: draw `spec.fields` in `LogicFormView`, not `shownFields(...)`. "hides a when input" turns red.
 * Mutation 2: drop `disabled={state.rows.length >= lines.max}`. "stops Add line at the cap" turns red.
 * Mutation 3: drop `<SubmitRow ... status={status}`. "shows the message of a refusal" turns red.
 * Mutation 4: draw a raw `<button>` or `<select>`. "uses the house controls only" turns red.
 * Mutation 5 (verifier P2): pass the state of the press to `afterLogicSend`, or set its state with no
 * check. "reads the newest state after the await" turns red.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { addRow, afterLogicSend, editInput, initialLogicState, logicFormSpec, sendArgs, type LogicState } from "@/lib/studio/formModel";
import { mapAnswer } from "@/lib/studio/realDoor";

import { LogicFormView } from "./StudioForm";

const spec = logicFormSpec({
  inputs: [{ key: "kind", type: "select", required: true, options: ["receipt", "transfer"] }],
  lines: {
    label: "Lines", max: 2,
    fields: [
      { key: "qty", type: "number", required: true },
      { key: "to_place", type: "text", label: "To place", when: { field: "kind", values: ["transfer"] } },
    ],
  },
});

const noop = () => undefined;
const draw = (state: LogicState, extra: Partial<Parameters<typeof LogicFormView>[0]> = {}) =>
  renderToStaticMarkup(createElement(LogicFormView, {
    spec, state, errors: {}, formId: "f", title: "Move stock",
    onInput: noop, onRow: noop, onBlur: noop, onRowBlur: noop, onAddRow: noop, onRemoveRow: noop, onSubmit: noop,
    ...extra,
  }));

describe("the form of a logic action", () => {
  it("draws its own inputs and one row of its lines", () => {
    const html = draw(initialLogicState(spec, () => "k"));
    expect(html).toContain('data-field="kind"');
    expect(html).toContain('data-lines="lines"');
    expect(html).toContain('data-line="0"');
    expect(html).toContain('id="f-lines-0-qty"');
    // The last row has no remove button.
    expect(html).not.toContain("Remove line 1");
  });

  it("hides a when input until its select holds a listed value", () => {
    const s = initialLogicState(spec, () => "k");
    expect(draw(editInput(s, "kind", "receipt"))).not.toContain('data-field="to_place"');
    expect(draw(editInput(s, "kind", "transfer"))).toContain('data-field="to_place"');
  });

  it("stops Add line at the cap, and gives each row a remove button when two show", () => {
    const one = draw(initialLogicState(spec, () => "k"));
    const addOf = (html: string) => html.match(/<button[^>]*>(?:(?!<\/button>).)*Add line/)?.[0] ?? "";
    expect(addOf(one)).not.toContain('disabled=""');
    const s = addRow(initialLogicState(spec, () => "k"), spec);
    const two = draw(s);
    expect(addOf(two)).toContain('disabled=""');
    expect(two).toContain("2 of 2 lines");
    expect(two).toContain('aria-label="Remove line 2"');
  });

  it("shows the message of a refusal as it came, and the error of a row under its input", () => {
    const message = "Each inward line takes a rate, and no other line does.";
    const html = draw(initialLogicState(spec, () => "k"), {
      status: { ok: false, text: message }, errors: { "lines-0-qty": "Enter a number." },
    });
    expect(html).toContain(message);
    expect(html).toContain('id="f-lines-0-qty-err"');
    expect(html).toContain("Enter a number.");
  });

  it("reads the newest state after the await, so an edit while pending survives the answer", () => {
    const src = readFileSync(resolve(__dirname, "./StudioForm.tsx"), "utf-8");
    const submit = src.slice(src.indexOf("export function StudioLogicForm"));
    expect(submit).toContain("const current = latest.current;");
    expect(submit).toContain("afterLogicSend(spec, current, out, { savedMessage, sentKey })");
    expect(submit).toContain("setState((prev) => (prev === current ? next.state : prev));");
    expect(submit).not.toMatch(/afterLogicSend\(spec, state,/);
  });

  it("uses the house controls only", () => {
    const src = readFileSync(resolve(__dirname, "./StudioForm.tsx"), "utf-8");
    expect(src).not.toMatch(/<(button|select|input|textarea)[\s>]/);
    expect(src).toContain("sendArgs(door, action, check.body, busy, view ? { view } : undefined)");
  });

  // STU-E3-2a. The runner has no DOM, so these read the source of the three senders and the page.
  // `formModel.test.ts` holds what `sendArgs` and `sendRecord` send. Mutation: drop `view={model.view}`
  // in `AppFrame.tsx`, and the first case turns red. Mutation: let the dialog take `view`, and the
  // second case turns red. Mutation: pass a view in the ask flow, and the third case turns red.
  it("a form view sends its view id: the page passes the view of the block to both forms", () => {
    const src = readFileSync(resolve(__dirname, "./StudioForm.tsx"), "utf-8");
    expect(src).toContain("sendRecord(door, action, check.value, busy, extraArgs, view ? { view } : undefined)");
    const frame = readFileSync(resolve(__dirname, "../../app/studio/package-preview/AppFrame.tsx"), "utf-8");
    const form = frame.slice(frame.indexOf('case "form":'), frame.indexOf('case "tree":'));
    expect(form.match(/view=\{model\.view\}/g)).toHaveLength(2);
    expect(form).toContain("<StudioLogicForm");
    expect(form).toContain("<StudioForm ");
  });

  it("a dialog with no view sends no view id", () => {
    const src = readFileSync(resolve(__dirname, "./StudioFormDialog.tsx"), "utf-8");
    expect(src).toContain('Omit<StudioFormProps, "title" | "view">');
  });

  it("a row action and a board move send no view id", () => {
    // A row action sends through the ask flow, and a board move through `boardMove.ts`.
    const ask = readFileSync(resolve(__dirname, "../../lib/studio/deleteRecord.ts"), "utf-8");
    expect(ask).toContain("await door.run(action, args);");
    const move = readFileSync(resolve(__dirname, "../../lib/studio/boardMove.ts"), "utf-8");
    expect(move).toContain("await door.run(update, { id, data: { [groupBy]: to } });");
    const row = readFileSync(resolve(__dirname, "./StudioRowAction.tsx"), "utf-8");
    expect(row).toContain("createAskFlow(door, spec.action, args)");
    for (const src of [ask, move, row]) expect(src).not.toMatch(/view\s*:/);
  });

  // OPM-1e-3. Mutation 6: drop `message={errors[k]}` from the row inputs of `LogicFormView`. This case turns red.
  it("a bad_input of the door shows its sentence under the Rate input of its line", async () => {
    const rated = logicFormSpec({
      inputs: [{ key: "kind", type: "select", required: true, options: ["receipt"] }],
      lines: { label: "Lines", max: 2, fields: [
        { key: "qty", type: "number", required: true },
        { key: "rate", type: "money", label: "Rate" },
      ] },
    });
    const text = "This line brings stock in, so it needs a rate. Enter the rate.";
    const door = {
      scope: "t", read: async () => [],
      run: async () => mapAnswer(422, { detail: { code: "bad_input", message: `Line 1: ${text}`, rule: null,
        fieldErrors: [{ field: "lines.0.rate", message: text }] } }),
    };
    const state = editInput(initialLogicState(rated, () => "k"), "kind", "receipt", () => "k");
    const out = await sendArgs(door, "post_stock", { key: "k" }, { current: false });
    if (out.kind !== "sent") throw new Error("busy");
    const next = afterLogicSend(rated, state, out, { savedMessage: "Sent", sentKey: "k" });
    const html = renderToStaticMarkup(createElement(LogicFormView, {
      spec: rated, state, errors: next.errors, status: next.status, formId: "f", title: "Move stock",
      onInput: noop, onRow: noop, onBlur: noop, onRowBlur: noop, onAddRow: noop, onRemoveRow: noop, onSubmit: noop,
    }));
    const line = html.slice(html.indexOf('data-line="0"'));
    const rate = line.slice(line.indexOf('data-field="rate"'));
    expect(rate).toContain(">Rate<");
    expect(rate).toContain('id="f-lines-0-rate-err"');
    expect(rate.slice(rate.indexOf('id="f-lines-0-rate-err"'))).toContain(text);
    expect(line.slice(0, line.indexOf('data-field="rate"'))).not.toContain(text);
  });
});
