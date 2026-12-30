/**
 * A stand-in for the React hooks, so a test can run one component or hook in
 * `node` and press what it drew. It renders no child: it gives back the
 * element tree of the function itself. `stoppedAgentsReread.test.ts` does the
 * same for one hook.
 */
import type { ReactNode } from "react";

type Slot = { value?: unknown; deps?: unknown[]; cleanup?: () => void };

export const hooks = { slots: [] as Slot[], at: 0, dirty: false, effects: [] as (() => void)[] };

const slot = (): Slot => (hooks.slots[hooks.at++] ??= {});
const changed = (a?: unknown[], b?: unknown[]) => !a || !b || b.some((v, i) => !Object.is(v, a[i]));

/** The hooks to put over `react` with `vi.mock`. */
export const standIns = {
  useState: (initial: unknown) => {
    const s = slot();
    if (!("value" in s)) s.value = typeof initial === "function" ? (initial as () => unknown)() : initial;
    const set = (next: unknown) => {
      const value = typeof next === "function" ? (next as (v: unknown) => unknown)(s.value) : next;
      if (Object.is(value, s.value)) return;
      s.value = value;
      hooks.dirty = true;
    };
    return [s.value, set];
  },
  useRef: (initial: unknown) => {
    const s = slot();
    s.value ??= { current: initial };
    return s.value;
  },
  useCallback: (fn: unknown, deps: unknown[]) => {
    const s = slot();
    if (changed(s.deps, deps)) Object.assign(s, { value: fn, deps });
    return s.value;
  },
  useMemo: (make: () => unknown, deps: unknown[]) => {
    const s = slot();
    if (changed(s.deps, deps)) Object.assign(s, { value: make(), deps });
    return s.value;
  },
  useEffect: (run: () => void | (() => void), deps?: unknown[]) => {
    const s = slot();
    if (!changed(s.deps, deps)) return;
    s.deps = deps;
    hooks.effects.push(() => {
      s.cleanup?.();
      s.cleanup = run() || undefined;
    });
  },
};

export function mount<T>(run: () => T): { now: () => T; render: () => T; unmount: () => void } {
  hooks.slots = [];
  let out: T;
  const render = () => {
    do {
      hooks.at = 0;
      hooks.dirty = false;
      hooks.effects = [];
      out = run();
      hooks.effects.forEach((effect) => effect());
    } while (hooks.dirty);
    return out;
  };
  render();
  const unmount = () => hooks.slots.forEach((s) => s.cleanup?.());
  return { now: () => render(), render, unmount };
}

export interface Found {
  type: unknown;
  props: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
}

/** Each element of a tree that *match* takes. */
export function find(tree: ReactNode, match: (el: Found) => boolean): Found[] {
  if (Array.isArray(tree)) return tree.flatMap((child) => find(child, match));
  if (!tree || typeof tree !== "object" || !("props" in tree)) return [];
  const el = tree as unknown as Found;
  return [...(match(el) ? [el] : []), ...find(el.props.children as ReactNode, match)];
}

/** Let each settled promise run its next step. */
export async function settle(): Promise<void> {
  for (let i = 0; i < 20; i += 1) await Promise.resolve();
}
