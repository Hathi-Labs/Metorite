// A small driver for a test that presses a screen. The suite is node-env and
// has no renderer. This calls each real component, keeps the state of each hook
// by its place in the tree, and hands back the host elements. A press calls the
// real `onClick`.
//
// In the test file, before the component import:
//   vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("@/lib/draw.testkit")).hooks }));
//   vi.mock("next/navigation", …) and vi.mock("…/ui/modal", () => ({ useModal: … })) as needed.
//
// It is no browser: focus, layout, the key order and the form rules of the
// browser are not here. `submit` runs the `onSubmit` of a form.

import { Fragment, type ReactElement, type ReactNode } from "react";

type Props = Record<string, unknown>;
export type Drawn = { type: string; props: Props; kids: (Drawn | string)[] };

let state = new Map<string, unknown>();
let effects: (() => void)[] = [];
let used = new Set<string>();
let place = "";
let n = 0;

function useState(first: unknown): [unknown, (next: unknown) => void] {
  const key = `${place}#${n++}`;
  const home = state;
  used.add(key);
  if (!home.has(key)) home.set(key, typeof first === "function" ? (first as () => unknown)() : first);
  return [
    home.get(key),
    (next) => void home.set(key, typeof next === "function" ? (next as (v: unknown) => unknown)(home.get(key)) : next),
  ];
}
function useEffect(run: () => void, deps?: unknown[]) {
  const box = useState(() => ({ deps: undefined as unknown[] | undefined }))[0] as { deps?: unknown[] };
  if (deps && box.deps && box.deps.length === deps.length && box.deps.every((d, i) => Object.is(d, deps[i]))) return;
  effects.push(() => {
    box.deps = deps ?? undefined;
    run();
  });
}
export const hooks = {
  useState,
  useRef: (first: unknown) => useState(() => ({ current: first }))[0],
  useEffect,
  useLayoutEffect: useEffect,
  useMemo: (make: () => unknown) => make(),
  useCallback: (f: unknown) => f,
  useId: () => `id-${place}#${n++}`,
  // No provider here: a screen with no page around it gets the first value.
  useContext: (c: unknown) => (c as { _currentValue: unknown })._currentValue,
  useTransition: () => [false, (f: () => void) => f()],
};

function walk(node: ReactNode, at: string): (Drawn | string)[] {
  if (node === null || node === undefined || typeof node === "boolean") return [];
  if (typeof node === "string" || typeof node === "number") return [String(node)];
  if (Array.isArray(node)) return node.flatMap((k, i) => walk(k, `${at}/${(k as ReactElement | null)?.key ?? i}`));
  const el = node as ReactElement<{ children?: ReactNode }>;
  if (typeof el.type === "function") {
    place = `${at}/${el.key ?? ""}:${el.type.name}`;
    n = 0;
    const here = place;
    // React sees no difference between one element and a bare fragment whose
    // first child it is. So a component can keep its state across the two.
    let out = (el.type as (p: unknown) => ReactNode)(el.props);
    const bare = out as ReactElement<{ children?: ReactNode }> | null;
    if (bare && typeof bare === "object" && bare.type === Fragment && bare.key === null) out = bare.props.children;
    return walk(Array.isArray(out) ? out : [out], here);
  }
  const kids = walk(el.props.children, `${at}/${String(el.type)}`);
  return typeof el.type === "string" ? [{ type: el.type, props: el.props as Props, kids }] : kids;
}

export const flat = (nodes: (Drawn | string)[]): Drawn[] =>
  nodes.flatMap((k) => (typeof k === "string" ? [] : [k, ...flat(k.kids)]));
export const words = (nodes: (Drawn | string)[]): string =>
  nodes.map((k) => (typeof k === "string" ? k : words(k.kids))).join("");
/** The accessible name of a control. */
export const nameOf = (d: Drawn): string => String(d.props["aria-label"] ?? words(d.kids)).trim();

const event = (extra: object = {}) => {
  const e = { prevented: false, preventDefault: () => void (e.prevented = true), stopPropagation() {}, ...extra };
  return e;
};

/** Mount a screen. Each read draws it again, with the state of now. */
export function mount(make: () => ReactNode) {
  state = new Map();
  let tree: (Drawn | string)[] = [];
  const show = () => {
    for (let i = 0; i < 20; i++) {
      effects = [];
      used = new Set();
      tree = walk(make(), "");
      // A component that left the tree loses its state, as in React.
      for (const k of state.keys()) if (!used.has(k)) state.delete(k);
      const run = effects;
      if (run.length === 0) return tree;
      const before = JSON.stringify([...state.values()].filter((v) => typeof v !== "object"));
      run.forEach((f) => f());
      if (JSON.stringify([...state.values()].filter((v) => typeof v !== "object")) === before) return tree;
    }
    return tree;
  };
  const controls = () => flat(show()).filter((d) => d.type === "button" || d.type === "a");
  const find = (name: string | RegExp) =>
    controls().filter((d) => (typeof name === "string" ? nameOf(d) === name : name.test(nameOf(d))));
  const one = (name: string | RegExp) => {
    const got = find(name);
    if (got.length !== 1) {
      throw new Error(`${got.length} controls named ${name}. On screen: ${controls().map(nameOf).join(" | ")}`);
    }
    return got[0];
  };
  const field = (label: string | RegExp) => {
    const all = flat(show());
    const l = all.find((d) => d.type === "label" && (typeof label === "string" ? words(d.kids) === label : label.test(words(d.kids))));
    const hit = (v: unknown) => typeof v === "string" && (typeof label === "string" ? v === label : label.test(v));
    const f = l
      ? all.find((d) => d.props.id === l.props.htmlFor)
      : all.find((d) => d.type === "input" && hit(d.props["aria-label"]));
    if (!f) throw new Error(`No field ${label}`);
    return f;
  };
  return {
    text: () => words(show()),
    all: () => flat(show()),
    has: (name: string | RegExp) => find(name).length > 0,
    control: one,
    field,
    /** Press a control. A dead one does nothing, as in a browser. A submit
     *  button submits its form. */
    async press(name: string | RegExp) {
      const b = one(name);
      if (b.props.disabled) return;
      if (b.props.type === "submit") return this.submit();
      (b.props.onClick as ((e: unknown) => void) | undefined)?.(event());
      await flush();
    },
    async submit() {
      const forms = flat(show()).filter((d) => d.type === "form");
      (forms.at(-1)?.props.onSubmit as ((e: unknown) => void) | undefined)?.(event());
      await flush();
    },
    async type(label: string | RegExp, value: string) {
      const f = field(label);
      flat(show()).filter((d) => d.type === "form").forEach((d) => (d.props.onInput as (() => void) | undefined)?.());
      (f.props.onChange as ((e: unknown) => void) | undefined)?.({ target: { value }, currentTarget: { value } });
      await flush();
    },
    /** Send a key to the form of the dialog. True: the browser may act on it. */
    key(key: string, tag = "INPUT", repeat = false) {
      const e = event({ key, repeat, target: { tagName: tag } });
      flat(show()).filter((d) => d.type === "form").forEach((d) => (d.props.onKeyDown as ((e: unknown) => void) | undefined)?.(e));
      return !e.prevented;
    },
  };
}

/** Let the promises of a write finish. */
export const flush = async () => {
  for (let i = 0; i < 12; i++) await Promise.resolve();
};
