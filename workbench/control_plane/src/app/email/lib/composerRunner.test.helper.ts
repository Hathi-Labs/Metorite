// Task 7503: run a composer of the email app in a test, with no DOM.
//
// This package has no DOM in Vitest, so `stubBrowser` gives the few globals
// that the composers read. `mount` gives React a small set of hooks
// and calls the component as a function. So a test runs the handlers of the
// real component, and not a copy of them. It draws no child component: a test
// reads the element tree and calls the props, as a child or the browser does.
// `mailServer` is a false gateway. Tests only, and no product code imports it.
import React from "react";

/** The browser globals that the composers read when they draw and poll. */
export function stubBrowser(stub: (name: string, value: unknown) => void): void {
  const quiet = { addEventListener: () => {}, removeEventListener: () => {}, dispatchEvent: () => true };
  stub("window", { ...quiet, innerHeight: 800, location: { origin: "http://x.test" } });
  stub("document", { ...quiet, visibilityState: "visible", activeElement: null });
}

// ── The hooks ───────────────────────────────────────────────────────────

type Props = Record<string, unknown>;
interface Cell {
  value?: unknown;
  deps?: readonly unknown[];
  cleanup?: () => void;
  set?: unknown;
}

const INTERNALS = (React as unknown as Record<string, { H: unknown }>)
  .__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;

const changed = (a: readonly unknown[] | undefined, b: readonly unknown[] | undefined) =>
  !a || !b || a.length !== b.length || a.some((v, i) => !Object.is(v, b[i]));

export interface Mounted {
  /** Each element of the tree of now whose props pass `test`. */
  all(test: (props: Props) => boolean): Props[];
  /** The one element whose props pass `test`. It throws when there is none. */
  one(test: (props: Props) => boolean): Props;
  /** Draw again with other props. */
  update(props: Props): void;
  unmount(): void;
}

/** Mount `component`. A state change draws it again in a microtask. */
export function mount(component: unknown, first: Props): Mounted {
  const draw = component as (props: Props) => unknown;
  const cells: Cell[] = [];
  let props = first;
  let tree: unknown = null;
  let at = 0;
  let dirty = false;
  let drawing = false;
  let alive = true;
  let effects: (() => void)[] = [];

  const cell = () => (cells[at++] ??= {});
  const wake = () => {
    if (dirty || !alive) return;
    dirty = true;
    if (!drawing) queueMicrotask(render);
  };
  const reducer = (reduce: (s: unknown, a: unknown) => unknown, arg: unknown, init?: (a: unknown) => unknown) => {
    const c = cell();
    if (!c.set) {
      c.value = init ? init(arg) : arg;
      c.set = (action: unknown) => {
        const next = reduce(c.value, action);
        if (Object.is(next, c.value)) return;
        c.value = next;
        wake();
      };
    }
    return [c.value, c.set];
  };
  const effect = (run: () => unknown, deps?: readonly unknown[]) => {
    const c = cell();
    if (!changed(c.deps, deps)) return;
    // The deps count from the run. A draw that React throws away runs nothing.
    effects.push(() => {
      c.deps = deps;
      c.cleanup?.();
      c.cleanup = run() as (() => void) | undefined;
    });
  };
  const memo = (make: () => unknown, deps?: readonly unknown[]) => {
    const c = cell();
    if (changed(c.deps, deps)) {
      c.value = make();
      c.deps = deps;
    }
    return c.value;
  };
  const apply = (s: unknown, a: unknown) => (typeof a === "function" ? a(s) : a);
  const hooks = {
    useReducer: reducer,
    useState: (init: unknown) =>
      reducer(apply, undefined, () => (typeof init === "function" ? init() : init)),
    useRef: (value: unknown) => (cell().value ??= { current: value }),
    useEffect: effect,
    useLayoutEffect: effect,
    useInsertionEffect: effect,
    useImperativeHandle: () => undefined,
    useMemo: memo,
    useCallback: (fn: unknown, deps?: readonly unknown[]) => memo(() => fn, deps),
    useContext: (context: { _currentValue: unknown }) => context._currentValue,
    useDebugValue: () => undefined,
    useId: () => "id",
    useSyncExternalStore: (subscribe: (f: () => void) => () => void, get: () => unknown) => {
      effect(() => subscribe(wake), [subscribe]);
      return get();
    },
  };

  function render() {
    if (!alive) return;
    drawing = true;
    const before = INTERNALS.H;
    INTERNALS.H = hooks;
    try {
      for (let i = 0; ; i += 1) {
        if (i > 50) throw new Error("the component draws without end");
        dirty = false;
        at = 0;
        effects = [];
        tree = draw(props);
        // A state change during the draw draws again, before the effects.
        if (!dirty) break;
      }
    } finally {
      INTERNALS.H = before;
      drawing = false;
    }
    const due = effects;
    effects = [];
    for (const run of due) run();
  }

  const walk = (node: unknown, found: Props[]) => {
    if (Array.isArray(node)) {
      for (const n of node) walk(n, found);
      return;
    }
    if (!React.isValidElement(node)) return;
    const p = node.props as Props;
    found.push(p);
    for (const v of Object.values(p)) {
      if (Array.isArray(v) || React.isValidElement(v)) walk(v, found);
    }
  };
  const all = (test: (p: Props) => boolean) => {
    const found: Props[] = [];
    walk(tree, found);
    return found.filter(test);
  };

  render();
  return {
    all,
    one(test) {
      const [hit] = all(test);
      if (!hit) throw new Error("no such element in the tree");
      return hit;
    },
    update(next) {
      props = next;
      render();
    },
    unmount() {
      alive = false;
      for (const c of cells) c.cleanup?.();
    },
  };
}

// ── The false gateway ───────────────────────────────────────────────────

export interface StoredDraft {
  id: string;
  account: string;
  thread: string | null;
  to: string[];
  cc: string[];
  subject: string;
  body: string;
  files: string[];
}

/** One mail as a person gets it. `draft` is the draft that it left from. */
export interface Delivered {
  account: string;
  to: string[];
  body: string;
  files: string[];
  draft: string | null;
}

interface Wire {
  [key: string]: unknown;
}

const addresses = (list: unknown) => (list ?? []) as string[];
const names = (body: Wire) => [
  ...((body.attachments ?? []) as { filename: string }[]).map((a) => a.filename),
  ...((body.artifacts ?? []) as { path: string }[]).map((a) => a.path),
];

/**
 * A false gateway with drafts in memory. A save ADDS its files to the draft,
 * as each provider does. A send of a draft delivers what the draft holds then.
 */
export function mailServer(threads: Record<string, Wire[]> = {}) {
  const drafts = new Map<string, StoredDraft>();
  const delivered: Delivered[] = [];
  const deleted: string[] = [];
  let made = 0;
  let gate: Promise<void> | null = null;
  let refuse = 0;
  let refuseSends = 0;
  let settings: Promise<void> | null = null;
  const threadOf = (answers: unknown) => Object.keys(threads)
    .find((id) => threads[id].some((m) => m.id === answers)) ?? null;

  const row = (d: StoredDraft): Wire => ({
    id: d.id,
    account_id: d.account,
    thread_id: d.thread,
    folder: "drafts",
    subject: d.subject,
    to: d.to.map((email) => ({ email })),
    cc: d.cc.map((email) => ({ email })),
    body_text: d.body,
    has_attachments: d.files.length > 0,
    received_at: "2026-01-02T00:00:00Z",
  });
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

  const fetch = async (url: string, init?: RequestInit): Promise<Response> => {
    const method = init?.method ?? "GET";
    const body = (init?.body ? JSON.parse(String(init.body)) : {}) as Wire;
    if (method === "PUT" && url === "/api/email/drafts") {
      if (refuse > 0) {
        refuse -= 1;
        await gate;
        return json({ detail: "The save failed" }, 500);
      }
      const id = (body.draft_id as string | null) ?? `new-${(made += 1)}`;
      const was = drafts.get(id);
      if (body.draft_id && !was) return json({ detail: "Draft not found" }, 404);
      const draft: StoredDraft = {
        id,
        account: String(body.account_id),
        thread: was?.thread ?? threadOf(body.reply_to_message_id),
        to: addresses(body.to),
        cc: addresses(body.cc),
        subject: String(body.subject),
        body: String(body.body),
        files: [...(was?.files ?? []), ...names(body)],
      };
      drafts.set(id, draft);
      await gate;
      return json(row(draft));
    }
    if (method === "POST" && url === "/api/email/drafts/send") {
      if (refuseSends > 0) {
        refuseSends -= 1;
        return json({ detail: "The send failed" }, 500);
      }
      const draft = drafts.get(String(body.draft_id));
      if (!draft) return json({ detail: "Draft not found" }, 404);
      drafts.delete(draft.id);
      delivered.push({
        account: String(body.account_id), to: draft.to, body: draft.body, files: draft.files, draft: draft.id,
      });
      return json({ sent: true });
    }
    if (method === "POST" && (url === "/api/email/send" || url === "/api/email/forward")) {
      delivered.push({
        account: String(body.account_id),
        to: addresses(body.to),
        body: String(body.body_text ?? body.body ?? body.note ?? ""),
        files: names(body),
        draft: null,
      });
      return json({ id: "sent" });
    }
    if (method === "DELETE" && url.startsWith("/api/email/messages/")) {
      const id = url.slice("/api/email/messages/".length);
      deleted.push(id);
      drafts.delete(id);
      return json({});
    }
    if (method === "GET" && url.includes("settings")) await settings;
    const thread = new URL(url, "http://x.test").searchParams.get("thread_id");
    if (url.startsWith("/api/email/messages?") && thread) {
      return json({ emails: [...(threads[thread] ?? []), ...[...drafts.values()].filter((d) => d.thread === thread).map(row)] });
    }
    return json({ emails: [] });
  };

  return {
    fetch,
    drafts,
    delivered,
    deleted,
    /** The next save answers with a 500. */
    refuseSave() {
      refuse += 1;
    },
    /** The next send of a draft answers with a 500. */
    refuseSend() {
      refuseSends += 1;
    },
    /** Each read of the settings answers only after the returned call. */
    slowSettings(): () => void {
      let release = () => {};
      settings = new Promise<void>((resolve) => {
        release = resolve;
      });
      return release;
    },
    /** Each save that starts now answers only after the returned call. */
    slowSaves(): () => void {
      let release = () => {};
      const mine = new Promise<void>((resolve) => {
        release = resolve;
      });
      gate = mine;
      return () => {
        if (gate === mine) gate = null;
        release();
      };
    },
  };
}
