// "Leads by month" and "Which source pays": a new question closes the open list of records (review of
// PR 4437, P1). The harness runs the two cards with a stand-in for the hooks of React, so no DOM is necessary.
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

const hooks = vi.hoisted(() => ({ slots: [] as unknown[], at: 0, effects: [] as (() => void)[] }));

vi.mock("react", async (actual) => ({
  ...(await actual<typeof import("react")>()),
  useState: (initial: unknown) => {
    const i = hooks.at++;
    if (!(i in hooks.slots)) hooks.slots[i] = initial;
    return [hooks.slots[i], (next: unknown) => (hooks.slots[i] = next)];
  },
  useRef: (current: unknown) => ({ current }),
  useEffect: (run: () => void) => void hooks.effects.push(run),
}));
// Both answers are in the cache, so no read ever shows a skeleton between two questions.
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: () => ({ data: { touch: "first", rows: [], months: [], undated: 0 }, error: null, refresh: () => {} }),
}));

import { ModeSwitch } from "@/components/ModeSwitch";

import { MonthsCard, MonthsView, SourcesCard, SourcesView } from "./LeadReports";

type El = ReactElement<Record<string, unknown>>;

function find(node: unknown, test: (el: El) => boolean): El | undefined {
  if (Array.isArray(node)) return node.map((n) => find(n, test)).find(Boolean);
  if (!isValidElement(node)) return undefined;
  const el = node as El;
  if (test(el)) return el;
  return find(el.props.children, test) ?? find(el.props.controls as ReactNode, test);
}

/** One draw of a card: its effects run, and then it draws again. */
function draw(card: (props: { reloadToken: number }) => ReactNode, reloadToken = 0): ReactNode {
  for (let i = 0; i < 2; i++) {
    hooks.at = 0;
    hooks.effects = [];
    card({ reloadToken });
    hooks.effects.forEach((run) => run());
  }
  hooks.at = 0;
  return card({ reloadToken });
}

beforeEach(() => {
  hooks.slots = [];
});

const key = (card: typeof SourcesCard, view: unknown, reloadToken = 0) => find(draw(card, reloadToken), (el) => el.type === view)?.key;
const pickDates = (card: typeof SourcesCard, range: string) =>
  (find(draw(card), (el) => typeof el.props.onPick === "function" && "value" in el.props)!.props.onPick as (v: string) => void)(range);

it("the other source, or other dates, mounts the sources again", () => {
  const first = key(SourcesCard, SourcesView);
  expect(first).toBeTruthy();
  expect(key(SourcesCard, SourcesView)).toBe(first);
  const choice = find(draw(SourcesCard), (el) => el.type === ModeSwitch)!;
  expect((choice.props.modes as { label: string }[]).map((m) => m.label)).toEqual(["Source", "Last form"]);
  (choice.props.onPick as (id: string) => void)("latest");
  const latest = key(SourcesCard, SourcesView);
  pickDates(SourcesCard, "30");
  expect(new Set([first, latest, key(SourcesCard, SourcesView)]).size).toBe(3);
});

it("a Refresh mounts both again, so an open list never keeps old records", () => {
  for (const [card, view] of [[SourcesCard, SourcesView], [MonthsCard, MonthsView]] as const) {
    hooks.slots = [];
    const before = key(card, view);
    expect(before).toBeTruthy();
    expect(key(card, view, 1)).not.toBe(before);
  }
});

it("other dates mount the months again", () => {
  const before = key(MonthsCard, MonthsView);
  pickDates(MonthsCard, "30");
  expect(before).toBeTruthy();
  expect(key(MonthsCard, MonthsView)).not.toBe(before);
});
