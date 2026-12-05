/**
 * STU-L4b-2 (task 5070). A relation of a form in the frame of a custom screen is read-only.
 *
 * The kit build puts `kitFormPicker.ts` in the place of `components/studio/formPicker.ts`. This
 * file does the same swap for the REAL `StudioForm`, with `vi.mock`. So the markup here is the
 * markup of the frame. `studioKitClosure.test.ts` holds that the build does the swap.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/studio/formPicker", () => import("@/lib/studio/kitFormPicker"));

import StudioForm, { FormView, MORE_LINKS_HINT, PICK_PLACEHOLDER } from "@/components/studio/StudioForm";
import { WAITING_SENTENCE } from "./doorWords";
import type { StudioDataDoor } from "./dataDoor";
import type { FieldSpec } from "./fieldCheck";

const NAMED = "11111111-aaaa-4aaa-8aaa-111111111111";
const OTHER = "22222222-bbbb-4bbb-8bbb-222222222222";

const FIELDS: FieldSpec[] = [
  { key: "title", type: "text", label: "Title" },
  { key: "customer", type: "relation", label: "Customer", to: "customer" },
  { key: "sites", type: "relation", label: "Sites", to: "site", many: true },
  { key: "account", type: "relation", label: "Account", to: "crm.company" },
  { key: "product", type: "relation", label: "Product", to: "crm.product", required: true },
];
const door: StudioDataDoor = { scope: "screen:frame", read: async () => [], run: async () => ({ ok: false }) };

/** The markup of one field row. */
function row(html: string, key: string): string {
  const at = html.indexOf(`data-field="${key}"`);
  expect(at, key).toBeGreaterThan(0);
  const next = html.indexOf("data-field=", at + 1);
  // The last row ends where the submit row starts.
  return html.slice(at, next < 0 ? html.indexOf('<div class="flex flex-wrap items-center gap-3">', at) : next);
}

const draw = (initial?: Record<string, unknown>) =>
  renderToStaticMarkup(createElement(StudioForm, {
    fields: FIELDS, door, action: "object:visit.update", initial,
    names: { [NAMED]: "Acme Plant", [OTHER]: "North yard" },
    // The app form picks with these. The frame form does not.
    targets: { customer: { label: "Customer", fields: [] }, site: { label: "Site", fields: [] } },
    declared: ["customer", "site"],
  }));

describe("a relation field in the frame is read-only", () => {
  it("names each stored link as text, with no input, no button, no id and no id hint", () => {
    const html = draw({ title: "T", customer: { id: NAMED }, sites: [{ id: NAMED }, { id: OTHER }], account: { id: OTHER } });
    for (const [key, words] of [["customer", "Acme Plant"], ["sites", "Acme Plant, North yard"], ["account", "North yard"]]) {
      const part = row(html, key);
      expect(part, key).toContain("data-read-only");
      expect(part, key).toContain(`>${words}</div>`);
      expect(part, key).not.toMatch(/<input|<textarea|<select|<button/);
    }
    expect(html).not.toContain(NAMED);
    expect(html).not.toContain(OTHER);
    expect(html).not.toContain(">Change<");
    expect(html).not.toMatch(/Keep the current|Remove link|the id of|One id on each line/i);
    expect(html).not.toContain(PICK_PLACEHOLDER);
    expect(html).not.toContain(MORE_LINKS_HINT);
    // A field that is no relation keeps its box.
    expect(row(html, "title")).toContain("<input");
  });

  it("shows a dash for a new record, and keeps the focus target of a required field", () => {
    const html = draw();
    for (const key of ["customer", "sites", "account", "product"]) {
      const part = row(html, key);
      expect(part, key).toContain(">—</div>");
      expect(part, key).toContain('tabindex="-1"');
      expect(part, key).not.toMatch(/<input|<textarea|<button|the id of/i);
    }
    expect(row(html, "product")).toMatch(/ id="[^"]+-product"/);
  });
});

describe("a form in the frame does not wait for a native submit", () => {
  // The sandbox has no `allow-forms`, so a `type="submit"` button would do nothing there.
  it("draws its button as a plain button", () => {
    const html = draw();
    expect(html).not.toContain('type="submit"');
    expect(html).toMatch(/<button type="button"[^>]*>Save<\/button>/);
  });
});

describe("the waiting line of a frame save (STU-L1c)", () => {
  // `StudioForm` sets it while a frame save waits for the card of the member. It is no save, so it
  // takes the muted ink of a hint, not the success ink.
  it("draws as a polite status in the muted ink, and the app lines keep their ink", () => {
    const view = (status: { ok: boolean; text: string; waiting?: boolean }) => renderToStaticMarkup(createElement(FormView, {
      fields: FIELDS, drafts: {}, errors: {}, formId: "f", submitting: status.waiting === true, status,
      onDraft: () => undefined, onBlur: () => undefined, onSubmit: () => undefined,
    }));
    const waiting = view({ ok: true, waiting: true, text: WAITING_SENTENCE });
    expect(waiting).toContain(`<span role="status" class="text-xs text-muted-foreground">${WAITING_SENTENCE}</span>`);
    expect(waiting).toMatch(/<button type="button"[^>]*disabled=""/);
    expect(view({ ok: true, text: "Saved" })).toContain('<span role="status" class="text-xs text-success">Saved</span>');
    expect(view({ ok: false, text: "No" })).toContain('<span role="alert" class="text-xs text-destructive">No</span>');
  });
});

describe("a read-only relation shows what the save sends (fix round, P1)", () => {
  // `StudioForm` keeps the drafts of the first mount. A new `initial` changes the stored links, and
  // not the draft. So the field must name the ids of the draft. Mutation: show `links.stored` -> red.
  it("names the ids of the draft, and not the stored links of a newer initial", () => {
    const html = renderToStaticMarkup(createElement(FormView, {
      fields: FIELDS, formId: "f", errors: {},
      drafts: { title: "T", customer: NAMED, sites: `${NAMED}\n${OTHER}`, account: "", product: "" },
      links: {
        customer: { stored: [OTHER], known: new Set([OTHER]) },
        sites: { stored: [OTHER], known: new Set([OTHER]) },
        account: { stored: [NAMED], known: new Set([NAMED]) },
      },
      names: { [NAMED]: "Acme Plant", [OTHER]: "North yard" },
      onDraft: () => undefined, onBlur: () => undefined, onSubmit: () => undefined,
    }));
    expect(row(html, "customer")).toContain(">Acme Plant</div>");
    expect(row(html, "sites")).toContain(">Acme Plant, North yard</div>");
    expect(row(html, "account")).toContain(">—</div>");
  });

  it("shows a name only for the same id, and the general words for an id that names do not hold", () => {
    const html = renderToStaticMarkup(createElement(FormView, {
      fields: FIELDS, formId: "f", errors: {}, drafts: { customer: OTHER },
      names: { [NAMED]: "Acme Plant" },
      onDraft: () => undefined, onBlur: () => undefined, onSubmit: () => undefined,
    }));
    expect(row(html, "customer")).not.toContain("Acme Plant");
    expect(row(html, "customer")).toContain(">Linked record</div>");
  });
});

describe("the fields of a frame form are locked while a save waits (fix round, P1)", () => {
  const view = (submitting: boolean) => renderToStaticMarkup(createElement(FormView, {
    fields: [...FIELDS, { key: "stage", type: "select", label: "Stage", options: ["A"] },
      { key: "urgent", type: "checkbox", label: "Urgent" }, { key: "notes", type: "richText", label: "Notes" }],
    drafts: {}, errors: {}, formId: "f", submitting,
    onDraft: () => undefined, onBlur: () => undefined, onSubmit: () => undefined,
  }));

  // Mutation: draw no fieldset, or leave it enabled -> red. The browser half is the e2e spec.
  it("puts every control in one disabled fieldset, and the submit row outside it", () => {
    const html = view(true);
    const open = html.indexOf("<fieldset disabled=\"\"");
    const close = html.indexOf("</fieldset>");
    expect(open).toBeGreaterThan(0);
    const inside = html.slice(open, close);
    for (const tag of ['data-field="title"', 'data-field="stage"', 'data-field="urgent"', 'data-field="notes"']) {
      expect(inside).toContain(tag);
    }
    expect(inside).toMatch(/<input[^>]*type="checkbox"/);
    expect(inside).toContain("<textarea");
    expect(html.slice(close)).toContain(">Save</button>");
    expect(html).toContain('aria-busy="true"');
  });

  it("leaves the fieldset open when no save waits", () => {
    const html = view(false);
    expect(html).toContain("<fieldset");
    expect(html).not.toMatch(/<fieldset[^>]*disabled/);
    expect(html).not.toContain("aria-busy");
  });
});

describe("Enter that commits an IME text submits nothing (fix round)", () => {
  // `FormView` has no hook, so a call gives its `<form>` element and the key handler of the frame.
  type Handler = (e: unknown) => void;
  const g = globalThis as unknown as { HTMLInputElement?: unknown };
  const before = g.HTMLInputElement;
  class FakeInput {}
  const press = (native: { isComposing?: boolean; keyCode?: number }) => {
    g.HTMLInputElement = FakeInput;
    try {
      let sent = 0;
      const form = FormView({
        fields: FIELDS, drafts: {}, errors: {}, formId: "f",
        onDraft: () => undefined, onBlur: () => undefined, onSubmit: () => { sent += 1; },
      }) as unknown as { props: { onKeyDown?: Handler } };
      let stopped = false;
      form.props.onKeyDown?.({
        key: "Enter", defaultPrevented: false, target: new FakeInput(),
        currentTarget: { contains: () => true }, nativeEvent: { isComposing: false, keyCode: 13, ...native },
        preventDefault: () => { stopped = true; },
      });
      return { sent, stopped };
    } finally {
      g.HTMLInputElement = before;
    }
  };

  it("submits on a plain Enter in a box of the form", () => {
    expect(press({})).toEqual({ sent: 1, stopped: true });
  });

  // Mutation: drop either half of the IME guard -> red.
  it("submits nothing while the IME composes, or on the key code 229", () => {
    expect(press({ isComposing: true })).toEqual({ sent: 0, stopped: false });
    expect(press({ keyCode: 229 })).toEqual({ sent: 0, stopped: false });
  });
});
