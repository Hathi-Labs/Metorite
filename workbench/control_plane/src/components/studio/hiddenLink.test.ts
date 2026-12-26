/**
 * SHARE-1i fence (task 6851): no form asks a member for the id of a record. A relation to an object that the member does
 * not see shows its stored link as text, or a sentence. A required one stops the save, and the form says so at the top.
 *
 * Mutation 1: give the hidden target no control of its own in `Control`. "asks for no id" turns red.
 * Mutation 2: drop the `check.ok` return of the submit. "sends nothing" turns red.
 * Mutation 3: drop the hidden entry of `relationTargets`. "asks for no id" turns red.
 */
import { type ReactElement, createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/ui/Toast";
import { FormView, StudioForm } from "@/components/studio/StudioForm";
import { type Rights, parseCan } from "@/lib/studio/memberCan";
import { fieldSpecs } from "@/lib/studio/packagePreview";
import type { ObjectRow } from "@/lib/studio/realDoor";
import { relationTargets } from "@/lib/studio/relationPick";

const f = (key: string, type = "text", more: object = {}) => ({ key, type, label: null, required: false, many: false, options: null, to: null, hot: false, ...more });
const CUSTOMER = { id: "o2", name: "customer", label: "Customer", rules: [], fields: [f("title")] } as unknown as ObjectRow;
const order = (more: object = {}) => ({ id: "o1", name: "order", label: "Order", rules: [], fields: [f("title", "text", { required: true }), f("customer", "relation", { to: "customer", ...more })] }) as unknown as ObjectRow;
const ACTIONS = ["order", "customer"].flatMap((o) => ["list", "get", "create", "update"].map((v) => ({ id: `${o}_${v}`, uses: `object:${o}.${v}` })));
const member = (changed: string | null, verbs: string[] = []): Rights => ({ owner: false, can: parseCan({
  order: { verbs: ["list", "get", "create", "update"], closed: [], unread: [], no_new: [], changed: null },
  customer: { verbs, closed: [], unread: verbs.length ? [] : ["title"], no_new: [], changed } }) });
const ID = "11111111-1111-4111-8111-111111111111";
const WORDS = "You cannot see Customers, so you cannot pick one here. Ask the owner of the app for a role.";
const props = (who: Rights | undefined, more: object = {}, rest: object = {}) => {
  const objects = [order(more), CUSTOMER];
  return { fields: fieldSpecs(objects[0]), door: { scope: "t", read: vi.fn(async () => []), run: vi.fn(async () => ({ ok: true })) } as never,
    action: "object:order.create", targets: relationTargets(objects, ACTIONS, who), declared: ["order", "customer"], submitLabel: "Add record", ...rest };
};
const draw = (who: Rights | undefined, more: object = {}, rest: object = {}) =>
  renderToStaticMarkup(createElement(ToastProvider, null, createElement(StudioForm, props(who, more, rest))));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const button = (html: string) => /<button[^>]*type="submit"[^>]*>/.exec(html)![0];
const edit = (names?: object) => ({ action: "object:order.update", extraArgs: { id: "r1" }, initial: { title: "Desk", customer: { id: ID } }, names });

describe("a link to an object that the member does not see", () => {
  it("asks for no id, says why, and the rest of the form saves", () => {
    for (const more of [{}, { many: true }]) {
      const html = draw(member(null), more);
      expect(text(html)).toContain(WORDS);
      expect(html).not.toMatch(/The id of|One id on each line|Search by name|data-form-blocked/);
      expect(button(html)).not.toContain('disabled=""');
    }
    expect(text(draw(member("read")))).toContain("so you cannot pick one here. Ask the owner of the app to update it.");
  });
  it("shows a stored link as text, with no control that changes it", () => {
    expect(text(draw(member(null), {}, edit({ [ID]: "Cafe Lumen" })))).toContain("Cafe Lumen");
    expect(text(draw(member(null), {}, edit({ [ID]: null })))).toContain("Restricted");
    for (const names of [undefined, { [ID]: "Cafe Lumen" }]) {
      const html = draw(member(null), {}, edit(names));
      expect(html).toContain('data-read-only=""');
      expect(html).not.toMatch(/>Change<|The id of|so you cannot pick/);
      expect(html).not.toContain(ID);
    }
  });
  it("reads Hidden for a link that the server keeps back, with no hint to type", () => {
    const [title, link] = fieldSpecs(order());
    const html = draw(member(null), {}, { ...edit(), fields: [title, { ...link, reads: false }], initial: { title: "Desk" } });
    expect(text(html)).toContain("Hidden");
    expect(html).not.toContain("Leave it empty to keep");
  });
  it("a required one stops the save: the form says so at the top, and the button is off", () => {
    const html = draw(member(null), { required: true });
    expect(text(html)).toContain("You cannot save this form now. Customer is required.");
    // The field says why, and the line at the top does not say it again.
    expect(text(html).split(WORDS)).toHaveLength(2);
    expect(html.indexOf("data-form-blocked")).toBeLessThan(html.indexOf("data-field"));
    expect(button(html)).toContain('disabled=""');
    // An edit of a record that has its link saves, because the link stays.
    expect(draw(member(null), { required: true }, edit({ [ID]: "Cafe Lumen" }))).not.toContain("data-form-blocked");
  });
  it("sends nothing for Enter in a form that is blocked", async () => {
    const run = vi.fn(async () => ({ ok: true }));
    let view: Parameters<typeof FormView>[0] | null = null;
    // The real StudioForm, with its FormView caught, so the test calls the submit that Enter calls.
    const catcher = (who: Rights) => {
      const p = props(who, { required: true }, { door: { scope: "t", run } as never, initial: { title: "Desk" } });
      const Probe = () => { const el = StudioForm(p) as ReactElement<{ children: ReactElement<Parameters<typeof FormView>[0]> }>; view = el.props.children.props; return null; };
      renderToStaticMarkup(createElement(ToastProvider, null, createElement(Probe)));
      return view!;
    };
    const stopped = catcher(member(null));
    stopped.onSubmit();
    await Promise.resolve();
    expect(run).not.toHaveBeenCalled();
    expect(stopped.blocked).toContain("Customer is required.");
    expect(catcher(member(null, ["list", "get"])).blocked).toBeUndefined();
  });
  it("the owner, the flag off and a reader keep the picker", () => {
    for (const who of [undefined, { owner: true }, { owner: false }, member(null, ["list", "get"])] as (Rights | undefined)[]) {
      for (const more of [{}, { required: true }]) {
        const html = draw(who, more);
        expect(html).toContain("Search by name");
        expect(html).not.toMatch(/data-no-pick|data-form-blocked/);
        expect(button(html)).not.toContain('disabled=""');
      }
    }
  });
});
