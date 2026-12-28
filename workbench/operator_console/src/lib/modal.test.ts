/** What `useModal` does to the native dialog. The browser itself is not here:
 *  a small stand-in has the parts that the hook touches. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const kit = vi.hoisted(() => ({ dialog: null as unknown, done: [] as (() => void)[] }));
vi.mock("react", async (real) => ({
  ...(await real<object>()),
  useRef: (first: unknown) => ({ current: first === null ? kit.dialog : first }),
  useEffect: (run: () => void) => run(),
  useLayoutEffect: (run: () => () => void) => void kit.done.push(run()),
}));

import { useModal } from "@/app/ui/modal";

const hear = new Map<string, (e: unknown) => void>();
const opener = { focus: vi.fn() };
let field: { focus: ReturnType<typeof vi.fn> } | null;
let d: Record<string, unknown> & { open: boolean; showModal: ReturnType<typeof vi.fn>; focus: ReturnType<typeof vi.fn> };
let frames: (() => void)[];

beforeEach(() => {
  hear.clear();
  opener.focus.mockClear();
  frames = [];
  field = { focus: vi.fn() };
  d = {
    open: false,
    isConnected: true,
    tabIndex: 0,
    showModal: vi.fn(() => void (d.open = true)),
    close: vi.fn(() => void (d.open = false)),
    focus: vi.fn(),
    querySelector: () => field,
    addEventListener: (name: string, f: (e: unknown) => void) => hear.set(name, f),
    removeEventListener: (name: string) => hear.delete(name),
  };
  kit.dialog = d;
  vi.stubGlobal("document", { activeElement: opener });
  vi.stubGlobal("requestAnimationFrame", (f: () => void) => frames.push(f));
});
afterEach(() => {
  kit.done.splice(0).forEach((f) => f());
  vi.unstubAllGlobals();
});
const event = (extra: object = {}) => ({ target: d, preventDefault: vi.fn(), stopPropagation: vi.fn(), ...extra });

describe("the native dialog", () => {
  it("🔴 starts in the first field, and on the panel when there is none or when asked", () => {
    const f = field!;
    useModal(() => {});
    expect(f.focus).toHaveBeenCalledTimes(1);
    expect(d.focus).not.toHaveBeenCalled();
    useModal(() => {}, "panel");
    expect(d.focus).toHaveBeenCalledTimes(1);
    field = null;
    useModal(() => {});
    expect(d.focus).toHaveBeenCalledTimes(2);
    // Without it, a dialog element does not take the focus.
    expect(d.tabIndex).toBe(-1);
  });

  it("🔴 gives Escape to the owner, and the browser closes nothing", () => {
    const escape = vi.fn();
    useModal(escape);
    const key = event({ key: "Escape" });
    hear.get("keydown")!(key);
    expect(key.preventDefault).toHaveBeenCalled();
    expect(key.stopPropagation).toHaveBeenCalled();
    const cancel = event();
    hear.get("cancel")!(cancel);
    expect(cancel.preventDefault).toHaveBeenCalled();
    expect(escape).toHaveBeenCalledTimes(2);
    hear.get("keydown")!(event({ key: "Enter" }));
    hear.get("cancel")!(event({ target: {} }));
    expect(escape).toHaveBeenCalledTimes(2);
    expect(d.open).toBe(true);
  });

  it("🔴 opens again after a close that got through, and takes the focus again", () => {
    field = null;
    const escape = vi.fn();
    useModal(escape);
    d.open = false;
    hear.get("close")!(event());
    frames.forEach((f) => f());
    expect(escape).toHaveBeenCalledTimes(1);
    expect(d.open).toBe(true);
    expect(d.showModal).toHaveBeenCalledTimes(2);
    expect(d.focus).toHaveBeenCalledTimes(2);
  });

  it("stays shut when it left the page, and the focus goes back to the opener", () => {
    const escape = vi.fn();
    useModal(escape);
    const late = hear.get("close")!;
    kit.done.splice(0).forEach((f) => f());
    expect(opener.focus).toHaveBeenCalledTimes(1);
    late(event());
    frames.forEach((f) => f());
    expect(escape).not.toHaveBeenCalled();
    expect(d.showModal).toHaveBeenCalledTimes(1);
  });
});
