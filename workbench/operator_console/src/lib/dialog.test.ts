/** The locks of the one dialog and the one drawer. Every hard act stands on
 *  them, so each lock has a test that fails when the lock goes. */
import { createElement as h } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("./draw.testkit")).hooks }));
const modal = vi.hoisted(() => ({ escape: () => {} }));
vi.mock("../app/ui/modal", () => ({
  useModal: (f: () => void) => {
    modal.escape = f;
    return { current: null };
  },
}));

import { Dialog, type DialogAct } from "@/app/ui/Dialog";
import { Drawer } from "@/app/ui/Drawer";
import { Field } from "@/app/ui/Form";
import { flush, mount } from "./draw.testkit";

let shut: ReturnType<typeof vi.fn>;
let now = 0;
beforeEach(() => {
  shut = vi.fn();
  now = 1000;
  vi.stubGlobal("document", { activeElement: null, body: null });
  vi.spyOn(performance, "now").mockImplementation(() => now);
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** An act that ends when the test says so. */
function slow() {
  let end: (said: string | null) => void = () => {};
  const run = vi.fn(() => new Promise<string | null>((r) => (end = r)));
  return { run, end: async (said: string | null) => { end(said); await flush(); } };
}
const open = (act: Partial<DialogAct> & Pick<DialogAct, "run">, props: object = {}, kids: unknown = null) =>
  mount(() => h(Dialog, { title: "Suspend?", target: "Acme", onClose: shut as () => void, act: { label: "Suspend", ...act }, ...props }, kids as never));

describe("the dialog", () => {
  it("🔴 runs one act for two presses, and does not close while it runs", async () => {
    const a = slow();
    const d = open(a);
    await d.press("Suspend");
    await d.press("Suspend");
    await d.submit();
    expect(a.run).toHaveBeenCalledTimes(1);
    await d.press("Close");
    modal.escape();
    expect(shut).not.toHaveBeenCalled();
    await a.end(null);
    expect(shut).toHaveBeenCalledTimes(1);
  });
  it("🔴 shows a refusal word for word, stays open, and lets the person try again", async () => {
    const run = vi.fn(async () => "Needs an admin.");
    const d = open({ run });
    await d.press("Suspend");
    expect(d.text()).toContain("Needs an admin.");
    expect(shut).not.toHaveBeenCalled();
    await d.press("Suspend");
    expect(run).toHaveBeenCalledTimes(2);
  });
  it("🔴 opens a typed act for the exact name only", async () => {
    const run = vi.fn(async () => null);
    const d = open({ run, danger: true }, { typed: "acme" });
    await d.submit();
    await d.type("Type acme", "acm");
    await d.submit();
    expect(run).not.toHaveBeenCalled();
    await d.type("Type acme", "acme");
    await d.submit();
    expect(run).toHaveBeenCalledTimes(1);
  });
  it("🔴 does not run a blocked act, and says why", async () => {
    const run = vi.fn(async () => null);
    const d = open({ run, blocked: "Reason needed" });
    await d.submit();
    expect(run).not.toHaveBeenCalled();
    expect(d.text()).toContain("Reason needed");
  });
  it("🔴 stops an Enter that repeats, that comes at once, or that confirms a hard act from a field", () => {
    const run = async () => null;
    const plain = open({ run });
    expect(plain.key("Enter")).toBe(false);
    now += 500;
    expect(plain.key("Enter")).toBe(true);
    expect(plain.key("Enter", "INPUT", true)).toBe(false);
    expect(plain.key("Enter", "TEXTAREA", true)).toBe(true);
    const hard = open({ run, danger: true });
    hard.text();
    now += 500;
    expect(hard.key("Enter")).toBe(false);
    expect(hard.key("Enter", "BUTTON")).toBe(true);
  });
  it("🔴 asks before Escape drops typed text, and runs nothing while it asks", async () => {
    const run = vi.fn(async () => null);
    const d = open({ run }, {}, h(Field, { label: "Reason", onChange: () => {} }));
    await d.type("Reason", "late");
    d.text(); // draw again, so Escape meets the state of now
    modal.escape();
    expect(d.text()).toContain("Discard?");
    await d.submit();
    expect(run).not.toHaveBeenCalled();
    expect(shut).not.toHaveBeenCalled();
    await d.press("Discard");
    expect(shut).toHaveBeenCalledTimes(1);
  });
  it("🔴 asks before the X or Escape drops a thing that shows once", async () => {
    const d = mount(() => h(Dialog, { title: "New key", dirty: true, onClose: shut as () => void }));
    const x = d.all().find((k) => k.type === "button" && k.props["aria-label"] === "Close");
    (x?.props.onClick as (e: unknown) => void)({});
    expect(d.text()).toContain("Discard?");
    expect(shut).not.toHaveBeenCalled();
  });
});

describe("the drawer", () => {
  const drawer = (p: object) => mount(() => h(Drawer, { title: "Fast", onClose: shut as () => void, foot: "Save", ...p } as never));
  it("🔴 never closes while its Save runs", async () => {
    const d = drawer({ busy: true, dirty: true });
    await d.press("Close");
    modal.escape();
    expect(shut).not.toHaveBeenCalled();
    expect(d.text()).not.toContain("Discard");
  });
  it("🔴 a link inside does not leave the page during a save, or with changes", () => {
    const go = (p: object) => {
      const d = drawer(p);
      const stop = vi.fn();
      const root = d.all().find((k) => k.type === "dialog");
      (root?.props.onClickCapture as (e: unknown) => void)({ target: { closest: () => ({}) }, preventDefault: stop });
      return { stopped: stop.mock.calls.length === 1, asks: d.text().includes("Discard changes?") };
    };
    expect(go({ busy: true, dirty: true })).toEqual({ stopped: true, asks: false });
    expect(go({ dirty: true })).toEqual({ stopped: true, asks: true });
    expect(go({})).toEqual({ stopped: false, asks: false });
  });
  it("🔴 asks before it drops changes, and closes at once with none", async () => {
    const d = drawer({ dirty: true });
    await d.press("Close");
    expect(d.text()).toContain("Discard changes?");
    expect(shut).not.toHaveBeenCalled();
    await d.press("Discard");
    expect(shut).toHaveBeenCalledTimes(1);
    await drawer({}).press("Close");
    expect(shut).toHaveBeenCalledTimes(2);
  });
});
