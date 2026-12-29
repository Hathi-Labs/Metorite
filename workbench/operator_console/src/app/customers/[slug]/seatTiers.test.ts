/**
 * The WIRING of the seat tiers on the customer page (PLN-5b): which control
 * calls which route, with which body, and what the page then shows.
 *
 * This suite is node-env and has no renderer, so a small driver stands in. It
 * calls the real `People` and each component below it, keeps the state of each
 * hook by its place in the tree, and hands back the tree. A press calls the real
 * `onClick`. `fetch`, the router and the focus of the page are fakes. The dialog
 * is a plain element here, and `confirm` does what `ui/Dialog.tsx` does.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactElement, ReactNode } from "react";

const hooks = vi.hoisted(() => {
  const state = new Map<string, unknown>();
  return {
    state,
    /** The places that the last draw used. A place that goes loses its state. */
    used: new Set<string>(),
    at: "",
    n: 0,
    useState(first: unknown) {
      const key = `${hooks.at}#${hooks.n++}`;
      hooks.used.add(key);
      if (!state.has(key)) state.set(key, typeof first === "function" ? (first as () => unknown)() : first);
      const set = (next: unknown) =>
        state.set(key, typeof next === "function" ? (next as (v: unknown) => unknown)(state.get(key)) : next);
      return [state.get(key), set];
    },
    useRef(first: unknown) {
      return hooks.useState(() => ({ current: first }))[0];
    },
    /** The effects that wait, as after a commit. `settle` runs them. */
    effects: [] as (() => void)[],
    useEffect(run: () => void, deps: unknown[]) {
      const [box] = hooks.useState(() => ({ deps: null })) as [{ deps: unknown[] | null }];
      if (box.deps && box.deps.every((d, i) => d === deps[i])) return;
      hooks.effects.push(() => {
        box.deps = deps;
        run();
      });
    },
  };
});

vi.mock("react", async (real) => ({
  ...(await real<object>()),
  useState: hooks.useState, useRef: hooks.useRef, useEffect: hooks.useEffect, useId: () => "id",
}));
vi.mock("../../ui/Dialog", () => ({ Dialog: "dialog" }));
vi.mock("../../ui/Drawer", () => ({ Drawer: "aside" }));
const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

import type { MemberRow, SeatRow } from "@/lib/format";
import { seatCountPlans, type SeatPicture } from "@/lib/seatTiers";
import type { DialogAct } from "../../ui/Dialog";
import People from "./People";
import SeatCount from "./SeatCount";

type Node = { type: string; props: Record<string, unknown>; kids: (Node | string)[] };

/** Call each component in the tree, and keep the host elements. */
function draw(node: ReactNode, at: string): (Node | string)[] {
  if (node === null || node === undefined || typeof node === "boolean") return [];
  if (typeof node === "string" || typeof node === "number") return [String(node)];
  if (Array.isArray(node)) {
    return node.flatMap((n, i) => draw(n, `${at}/${(n as ReactElement | null)?.key ?? i}`));
  }
  const el = node as ReactElement<{ children?: ReactNode }>;
  if (typeof el.type === "function") {
    const here = `${at}/${el.type.name}`;
    hooks.at = here;
    hooks.n = 0;
    return draw((el.type as (p: unknown) => ReactNode)(el.props), here);
  }
  const kids = draw(el.props.children, `${at}/${String(el.type)}`);
  if (typeof el.type !== "string") return kids;
  const ref = (el.props as { ref?: { current: unknown } }).ref;
  if (ref) ref.current = dom({ type: el.type, props: el.props, kids });
  return [{ type: el.type, props: el.props, kids }];
}

/** The place of the focus: `body`, or the words of a control, or a row. */
let focus = "body";
const BODY = {};

/** The few DOM reads that the focus rule makes, over a drawn element. */
function dom(node: Node): object {
  return {
    querySelectorAll: () =>
      flat(node.kids).filter((n) => n.props["data-seat-of"] !== undefined).map((n) => {
        const b = flat(n.kids).find((k) => k.type === "button");
        return {
          dataset: { seatOf: n.props["data-seat-of"] },
          querySelector: () => (b ? { focus: () => void (focus = label(b)) } : null),
          focus: () => void (focus = `row ${String(n.props["data-seat-of"])}`),
        };
      }),
  };
}

const flat = (nodes: (Node | string)[]): Node[] =>
  nodes.flatMap((n) => (typeof n === "string" ? [] : [n, ...flat(n.kids)]));
const words = (nodes: (Node | string)[]): string =>
  nodes.map((n) => (typeof n === "string" ? n : words(n.kids))).join("");

const at = (name: string) => `${name}@kite.example`;
/** Draw once more and run the effects, as React does after a write. */
const settle = () => {
  hooks.effects.length = 0;
  show();
  hooks.effects.splice(0).forEach((run) => run());
};
const person = (name: string, seats: string[], over: Partial<MemberRow> = {}): MemberRow => ({
  email: at(name), role: "member", status: "active", seats, ...over,
});
const count = (plan_slug: string, purchased: number, assigned: number, available: number): SeatRow => ({
  plan_slug, purchased, assigned, available, oversubscribed: false,
});
const TIERS = [
  { plan_slug: "core", display_name: "Standard", rank: 1 },
  { plan_slug: "pro", display_name: "Pro", rank: 2 },
];
const PLANS = [{ slug: "core", name: "Metorite", kind: "core", price_paise: 50000, sort_order: 1 }];

/** The counts are not the sum of the rows, on purpose: the page must not add up. */
const PICTURE: SeatPicture = {
  seats: [count("core", 9, 8, 1), count("pro", 7, 6, 0)],
  members: [person("ana", ["core"]), person("bo", ["pro"]), person("cara", ["pro"]), person("dev", [])],
  tiers: TIERS,
  changes: [
    { member_email: at("bo"), to_tier: "core", to_name: "Standard", effective_at: "2031-03-01T00:00:00Z", blocked: false },
    { member_email: at("cara"), to_tier: "core", to_name: "Standard", effective_at: "2026-12-20T00:00:00Z", blocked: true },
  ],
  offers: [
    { ...TIERS[0], on_sale: true },
    { ...TIERS[1], on_sale: false },
    { plan_slug: "max", display_name: "Max", rank: 3, on_sale: false },
  ],
  readAt: Date.parse("2026-12-25T00:00:00Z"),
};
const summary = (p: SeatPicture) => ({
  seats: p.seats, members: p.members, tiers: p.tiers, tier_changes: p.changes,
});

let props: Parameters<typeof People>[0];
let screen: ReactElement;
/** Draw the page. A place that the draw does not reach has gone, with its state. */
const show = () => {
  hooks.used.clear();
  const tree = draw(screen ?? el(People, props), "");
  for (const key of hooks.state.keys()) if (!hooks.used.has(key)) hooks.state.delete(key);
  return tree;
};
const el = (type: unknown, p: unknown) => ({ type, props: p, key: null }) as unknown as ReactElement;
const row = (name: string) => flat(show()).find((n) => n.type === "tr" && words(n.kids).startsWith(at(name)))!;
/** What a control says: its words, or the name of its icon. */
const label = (b: Node) => String(b.props["aria-label"] ?? words(b.kids));
const buttons = (nodes: (Node | string)[]) => flat(nodes).filter((n) => n.type === "button");
/** The acts of one row, without the address that each one ends with. */
// The first control is the address, which opens the person.
const acts = (name: string) => buttons([row(name)]).slice(1).map((b) => label(b).replace(`, ${at(name)}`, ""));
const seatCell = (name: string) => flat([row(name)]).filter((n) => n.type === "td")[3];

/** Press a control of the page. */
const press = async (name: string) => {
  const b = buttons(show()).find((n) => label(n) === name);
  if (!b) throw new Error(`no such control: ${name}`);
  await (b.props.onClick as () => unknown)();
};
const pressOn = (act: string, name: string) => press(`${act}, ${at(name)}`);

/** Open the person, and press an act at the bottom. */
const pressInside = async (act: string, name: string) => {
  await press(at(name));
  await pressOn(act, name);
};

const dialog = () => flat(show()).find((n) => n.type === "dialog");
const act = () => dialog()!.props.act as DialogAct;
/** Press the button of the open dialog, as `ui/Dialog.tsx` does. */
const confirm = async (): Promise<string | null> => {
  const d = dialog()!;
  if (act().blocked) throw new Error(`the button is off: ${act().blocked}`);
  const said = await act().run();
  if (said === null) (d.props.onClose as () => void)();
  return said;
};
const field = (type: string, nth = 0) => flat(dialog()!.kids).filter((n) => n.type === type)[nth];
const fill = (n: Node, value: string) => (n.props.onChange as (e: object) => void)({ target: { value } });

const SUMMARY = "/api/operator/seats/summary?org_slug=kite";
/** What `fetch` answers, by path. A function runs while the request is open. */
let answers: Record<string, () => { status: number; body: unknown } | null>;
let sent: { path: string; body: unknown }[];

beforeEach(() => {
  hooks.state.clear();
  focus = "body";
  vi.stubGlobal("document", { body: BODY, get activeElement() { return focus === "body" ? BODY : {}; } });
  sent = [];
  answers = { [SUMMARY]: () => ({ status: 200, body: summary(PICTURE) }) };
  props = {
    slug: "kite", plans: PLANS, members: PICTURE.members, membersError: null,
    seats: PICTURE.seats, picture: PICTURE, sight: { remove: true, purge: true, account: true },
  };
  screen = undefined as unknown as ReactElement;
  refresh.mockReset();
  vi.stubGlobal("fetch", async (path: string, init?: { body?: string }) => {
    sent.push({ path, body: init?.body ? JSON.parse(init.body) : null });
    const said = answers[path]?.() ?? null;
    if (!said) throw new Error("the network dropped");
    return new Response(JSON.stringify(said.body), { status: said.status });
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const status = () => words(flat(show()).filter((n) => n.props.role === "status"));

describe("what the page shows with two tiers", () => {
  it("names the tier of each member, and says who has none", () => {
    expect(words([seatCell("ana")])).toBe("Standard");
    expect(words([seatCell("bo")])).toBe("ProMoves to Standard on 1 Mar 2031.");
    expect(words([seatCell("dev")])).toBe("None");
  });
  it("shows a blocked change in the warning tone, and a change ahead without it", () => {
    const line = (name: string) =>
      flat([row(name)]).find((n) => /^Moves/.test(words(n.kids)) && n.type === "span")!;
    expect(words(line("cara").kids)).toBe("Moves to Standard, due since 20 Dec 2026. Waits for a free seat.");
    expect(line("cara").props.className).toContain("waitBlocked");
    expect(line("bo").props.className).not.toContain("waitBlocked");
  });
  it("shows the Console's own counts by name, and adds nothing up", () => {
    const page = words(show());
    expect(page).toContain("Standard 8 / 9");
    expect(page).toContain("Pro 6 / 7");
  });
  it("offers a move only to a member who holds a tier, and a cancel only where a change waits", () => {
    expect(acts("ana")).toEqual(["Change tier", "Release seat"]);
    // Standard already waits for bo, so no other tier is left to move to.
    expect(acts("bo")).toEqual(["Release seat", "Cancel the tier change"]);
    expect(acts("dev")).toEqual(["Give a seat"]);
  });
});

describe("a member with an app seat only", () => {
  beforeEach(() => {
    const members = [...PICTURE.members, person("eve", ["aroh"])];
    props = { ...props, members, picture: { ...PICTURE, members } };
  });
  it("has no seat, with the app named, and is not counted as seated", () => {
    expect(words([seatCell("eve")])).toContain("None");
    expect(words([seatCell("eve")])).toContain("Aroh");
    expect(words(show())).toContain("2 with no seat");
  });
  it("offers a seat and no release, and never posts the app plan", async () => {
    expect(acts("eve")).toContain("Give a seat");
    expect(acts("eve")).not.toContain("Release seat");
    answers["/api/operator/seats"] = () => ({ status: 200, body: { assigned: true, seat: "allocated" } });
    await pressOn("Give a seat", "eve");
    await confirm();
    expect(sent[0]).toEqual({ path: "/api/operator/seats",
      body: { org_slug: "kite", plan_slug: "core", email: at("eve") } });
  });
});

describe("Release a seat by email", () => {
  const type = (value: string) => fill(field("input"), value);
  const release = "/api/operator/seats/release";
  /** The list as the Console gives it when each seat has a person. */
  const whole = () => {
    const seats = [count("core", 9, 1, 8), count("pro", 7, 2, 5)];
    props = { ...props, seats, picture: { ...PICTURE, seats } };
  };

  it.each(["metorite", "aroh"])("🔴 frees the seat of an address with no row, on %s", async (brand) => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", brand);
    await press("Release a seat by email");
    expect(act().blocked).toBe("Type the email");
    type(" ghost@kite.example ");
    expect(dialog()!.props.target).toBe("ghost@kite.example");
    answers[release] = () => ({ status: 200, body: { released: true } });
    expect(await confirm()).toBeNull();
    expect(sent).toEqual([
      { path: release, body: { org_slug: "kite", plan_slug: "core", email: "ghost@kite.example" } },
      { path: SUMMARY, body: null },
    ]);
    expect(status()).toMatch(/^ghost@kite\.example's \w+ seat is free again\.$/);
  });
  it("does not say that a seat is free when nothing was released", async () => {
    await press("Release a seat by email");
    type("BO@kite.example");
    answers[release] = () => ({ status: 200, body: { released: false } });
    expect(await confirm()).toBe("BO@kite.example held no Standard seat, so nothing changed. They hold: Pro.");
    expect(dialog()).toBeDefined();
    expect(status()).toBe("");
    // The rows of before still answer when the new read fails.
    answers[SUMMARY] = () => ({ status: 502, body: {} });
    expect(await confirm()).toContain("They hold: Pro.");
    expect(status()).toContain("Could not refresh");
  });
  it("does not claim an answer that never came", async () => {
    await press("Release a seat by email");
    type("ghost@kite.example");
    expect(await confirm()).toContain("did not confirm the change for ghost@kite.example");
  });
  it("🔴 says how many seats have no person, and is there without one too", async () => {
    // 8 and 6 are in use, and the list shows 1 and 2.
    expect(words(show())).toContain("11 seats have no person");
    whole();
    expect(words(show())).not.toContain("no person");
    expect(buttons(show()).map(label)).toContain("Release a seat by email");
    // With no read of the seats, nothing is known, so nothing is said.
    hooks.state.clear();
    props = { ...props, seats: PICTURE.seats, picture: null };
    expect(words(show())).not.toContain("no person");
  });
  it("picks the plan of the lost seat", async () => {
    const seats = [count("core", 9, 1, 8), count("pro", 7, 3, 4)];
    props = { ...props, seats, picture: { ...PICTURE, seats } };
    expect(words(show())).toContain("1 seat has no person");
    await press("Release a seat by email");
    expect(field("select").props.value).toBe("pro");
  });
});

describe("with one tier, or with an older Console", () => {
  const plain = (tiers: SeatPicture["tiers"]) => {
    const members = [person("ana", ["core"]), person("dev", [])];
    const seats = [count("core", 3, 1, 2)];
    props = { ...props, members, seats, picture: { ...PICTURE, seats, members, tiers, changes: [] } };
  };
  for (const [name, tiers] of [["one tier", TIERS.slice(0, 1)], ["no list", []]] as const) {
    it(`names no tier (${name})`, () => {
      plain([...tiers]);
      expect(words([seatCell("ana")])).toBe("Seated");
      expect(acts("ana")).not.toContain("Change tier");
      expect(words(show())).not.toMatch(/Standard|Pro\b/);
      expect(status()).toBe("");
    });
  }
  it("a release names no tier in its answer", async () => {
    plain(TIERS.slice(0, 1));
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    await pressOn("Release seat", "ana");
    await confirm();
    expect(sent[0]).toEqual(
      { path: "/api/operator/seats/release", body: { org_slug: "kite", plan_slug: "core", email: at("ana") } });
    expect(status()).toContain(`${at("ana")} holds no seat now.`);
  });
  it("shows no tier when the summary did not arrive", () => {
    props = { ...props, picture: null };
    expect(words([seatCell("bo")])).toBe("Seated");
  });
});

describe("the list of the seat count", () => {
  const open = async (plans = PLANS, picture: SeatPicture | null = PICTURE, seats = PICTURE.seats) => {
    screen = el(SeatCount, {
      slug: "kite", seats, plans: seatCountPlans(plans, picture), plansError: plans.length ? null : "The price list is empty.",
    });
    await press("Change the seats");
  };
  const options = () => flat(field("select").kids).map((o) => [o.props.value, words(o.kids)]);
  const oneTier = (offers = PICTURE.offers): SeatPicture => ({ ...PICTURE, tiers: TIERS.slice(0, 1), offers });

  it("offers each tier and marks the ones that are not on sale", async () => {
    await open();
    expect(options()).toEqual([["core", "Standard"], ["pro", "Pro (not on sale)"], ["max", "Max (not on sale)"]]);
  });
  it("offers them with one tier too, where Core keeps its name", async () => {
    await open(PLANS, oneTier());
    expect(options()).toEqual([["core", "Metorite"], ["pro", "Pro (not on sale)"], ["max", "Max (not on sale)"]]);
  });
  it("is the catalog alone with an older Console, and the base plan with no catalog", async () => {
    await open(PLANS, oneTier([]));
    // One plan is no choice, so no list shows.
    expect(field("select")).toBeUndefined();
    hooks.state.clear();
    await open([]);
    // 🔴 A price list that does not load must not take the act away.
    expect(words(dialog()!.kids)).toContain("The price list is empty. This sets the core plan.");
    fill(field("input"), "9");
    fill(field("input", 1), "growth");
    answers["/api/operator/seats/count"] = () => ({ status: 200, body: { changed: true } });
    expect(await confirm()).toBeNull();
    expect(sent.at(-1)!.body).toEqual({ org_slug: "kite", plan_slug: "core", seats: 9, reason: "growth" });
  });
  it("shows the seats of the pick, says what the count is, and posts it", async () => {
    await open(PLANS, oneTier(), [count("core", 3, 1, 2)]);
    expect(words(dialog()!.kids)).toContain("1 in use");
    fill(field("select"), "pro");
    expect(words(dialog()!.kids)).toContain("None now");
    expect(dialog()!.props.line).toBe("This records no payment.");
    fill(field("input"), "2");
    expect(act().blocked).not.toBeNull();
    fill(field("input", 1), "pilot of Pro");
    answers["/api/operator/seats/count"] = () => ({ status: 200, body: { changed: true } });
    expect(await confirm()).toBeNull();
    expect(sent).toEqual([{ path: "/api/operator/seats/count",
      body: { org_slug: "kite", plan_slug: "pro", seats: 2, reason: "pilot of Pro" } }]);
    expect(refresh).toHaveBeenCalledOnce();
  });
});

describe("the focus after a write", () => {
  const release = async (over: Partial<MemberRow>) => {
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    answers[SUMMARY] = () => ({ status: 200, body: { ...summary(PICTURE),
      members: PICTURE.members.map((m) => (m.email === at("ana") ? { ...m, seats: [], ...over } : m)) } });
    settle();
    expect(focus).toBe("body");
    await pressOn("Release seat", "ana");
    await confirm();
  };
  it("goes to Change tier of the row", async () => {
    answers["/api/operator/seats/tier/cancel"] = () => ({ status: 200, body: { cancelled: true } });
    answers[SUMMARY] = () => ({ status: 200, body: { ...summary(PICTURE), tier_changes: [] } });
    await pressOn("Cancel the tier change", "cara");
    await confirm();
    settle();
    expect(focus).toBe(`Change tier, ${at("cara")}`);
    // Once only: a later draw does not take the focus again.
    focus = "body";
    settle();
    expect(focus).toBe("body");
  });
  it("goes to the next seat control when the row offers no move", async () => {
    await release({});
    settle();
    expect(focus).toBe(`Give a seat, ${at("ana")}`);
  });
  it("goes to the row, and never to Delete, when no seat control is left", async () => {
    await release({ status: "removed" });
    settle();
    expect(focus).toBe(`row ${at("ana")}`);
  });
  it("stays where the operator moved it", async () => {
    await release({});
    focus = "elsewhere";
    settle();
    expect(focus).toBe("elsewhere");
  });
});

/** Open the dialog of ana and pick Pro. */
async function pickPro() {
  await pressOn("Change tier", "ana");
  const radio = flat(dialog()!.kids).filter((n) => n.type === "input");
  expect(radio.map((r) => r.props.value)).toEqual(["pro"]);
  expect(act()).toMatchObject({ label: "Move", blocked: "Choose a tier" });
  (radio[0].props.onChange as () => void)();
  expect(act()).toMatchObject({ label: "Move to Pro", blocked: null });
}
const MOVED = { changed: true, from_tier: "core", seat_tier: "pro", effective_at: null, blocked: false };
const after: SeatPicture = {
  ...PICTURE,
  seats: [count("core", 9, 7, 2), count("pro", 7, 7, 0)],
  members: PICTURE.members.map((m) => (m.email === at("ana") ? { ...m, seats: ["pro"] } : m)),
};

describe("a move", () => {
  it("says when it applies before the write, and posts nothing until the confirm", async () => {
    await pickPro();
    expect(dialog()!.props.target).toBe(`${at("ana")}, Standard now`);
    expect(words(dialog()!.kids)).toContain("No free seat now.");
    expect(sent).toEqual([]);
  });
  it("posts the pick to the tier door for the org of the page, then reads again", async () => {
    await pickPro();
    answers["/api/operator/seats/tier"] = () => ({ status: 200, body: MOVED });
    answers[SUMMARY] = () => ({ status: 200, body: summary(after) });
    expect(await confirm()).toBeNull();
    expect(sent).toEqual([
      { path: "/api/operator/seats/tier", body: { org_slug: "kite", member_email: at("ana"), seat_tier: "pro" } },
      { path: SUMMARY, body: null },
    ]);
    // The head of the page reads again in place.
    expect(refresh).toHaveBeenCalledOnce();
    expect(status()).toBe(`${at("ana")} is now on Pro.`);
    expect(words([seatCell("ana")])).toBe("Pro");
    // The counts follow the same read.
    expect(words(show())).toContain("Standard 7 / 9");
    expect(dialog()).toBeUndefined();
  });
  it("shows the answer before the read ends, and a read that hangs ends", async () => {
    await pickPro();
    answers["/api/operator/seats/tier"] = () => ({ status: 200, body: MOVED });
    const clock = new AbortController();
    const limit = vi.spyOn(AbortSignal, "timeout").mockReturnValue(clock.signal);
    const plain = fetch;
    let reading = () => {};
    const started = new Promise<void>((go) => (reading = go));
    vi.stubGlobal("fetch", (path: string, init: RequestInit) => {
      if (path !== SUMMARY) return plain(path, init);
      reading();
      return new Promise((_, fail) => init.signal?.addEventListener("abort", () => fail(new Error("too slow"))));
    });
    const write = confirm();
    await started;
    expect(status()).toBe(`${at("ana")} is now on Pro.`);
    expect(limit).toHaveBeenCalledWith(15_000);
    clock.abort();
    await write;
    limit.mockRestore();
    expect(status()).toContain("Could not refresh");
  });
  it("keeps the rows and the result when the read fails, and reads again on a press", async () => {
    await pickPro();
    answers["/api/operator/seats/tier"] = () => ({ status: 200, body: MOVED });
    const good = answers[SUMMARY];
    answers[SUMMARY] = () => ({ status: 502, body: {} });
    await confirm();
    expect(status()).toContain(`${at("ana")} is now on Pro.`);
    expect(status()).toContain("Could not refresh. This list can be out of date.");
    expect(row("bo")).toBeDefined();
    answers[SUMMARY] = good;
    await press("Read again");
    await vi.waitFor(() => expect(status()).not.toContain("Could not refresh"));
    expect(status()).toContain("is now on Pro");
  });
  it("shows a full tier in the dialog, in the Console's numbers, and reads again", async () => {
    await pickPro();
    answers["/api/operator/seats/tier"] = () => ({ status: 409, body: { detail: {
      reason: "seat_cap_exceeded", buy_more: { plan_slug: "pro", plan_name: "Pro", purchased: 7, assigned: 7 } } } });
    expect(await confirm()).toBe(
      "Not done (409): every Pro seat is in use (7 of 7). Raise the seat count first. " +
      `This request changed nothing for ${at("ana")}.`);
    // The dialog stays open on the refusal, and the page claims nothing.
    expect(dialog()).toBeDefined();
    expect(status()).toBe("");
    await vi.waitFor(() => expect(sent).toHaveLength(2));
  });
  it("does not claim that nothing changed when no answer came", async () => {
    await pickPro();
    expect(await confirm()).toBe(
      `The Console did not confirm the change for ${at("ana")}. Check the row, then try again.`);
  });
});

describe("the other seat acts", () => {
  it("a cancel posts to the cancel door, for this member", async () => {
    answers["/api/operator/seats/tier/cancel"] = () => ({ status: 200, body: { cancelled: true } });
    await pressOn("Cancel the tier change", "cara");
    await confirm();
    expect(sent[0]).toEqual({
      path: "/api/operator/seats/tier/cancel", body: { org_slug: "kite", member_email: at("cara") },
    });
    expect(status()).toBe(`The change is cancelled. ${at("cara")} keeps the present tier.`);
  });
  it("a release names the tier that the member holds", async () => {
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    await pressOn("Release seat", "bo");
    await confirm();
    expect(sent[0].body).toEqual({ org_slug: "kite", plan_slug: "pro", email: at("bo") });
    expect(status()).toContain("The move to Standard no longer waits.");
  });
  it("a give keeps the page too", async () => {
    answers["/api/operator/seats"] = () => ({ status: 200, body: { assigned: true, seat: "allocated" } });
    await pressOn("Give a seat", "dev");
    await confirm();
    expect(sent[0]).toEqual({
      path: "/api/operator/seats", body: { org_slug: "kite", plan_slug: "core", email: at("dev") },
    });
    expect(status()).toContain(`${at("dev")} now holds a seat.`);
  });
  it("clears the result of the last act before the next one", async () => {
    answers["/api/operator/seats/tier/cancel"] = () => ({ status: 200, body: { cancelled: true } });
    await pressOn("Cancel the tier change", "cara");
    await confirm();
    expect(status()).toContain("The change is cancelled");
    await pressOn("Release seat", "bo");
    expect(status()).toBe("");
  });
});

describe("the acts on a person", () => {
  const withOwner = () => {
    const members = [person("zed", ["core"], { role: "owner" }), ...PICTURE.members];
    props = { ...props, members, picture: { ...PICTURE, members } };
  };
  const route = "/api/operator/members/remove";

  it("a remove posts the mode and the address, and a refusal names who refused", async () => {
    withOwner();
    await pressInside("Remove", "ana");
    expect(dialog()!.props.typed).toBeUndefined();
    answers[route] = () => ({ status: 200, body: {} });
    expect(await confirm()).toBeNull();
    expect(sent[0]).toEqual({ path: route,
      body: { org_slug: "kite", email: at("ana"), mode: "remove", confirm: at("ana") } });
    expect(status()).toContain(`${at("ana")} has no access now.`);
    answers[route] = () => ({ status: 409, body: { detail: "They own the bill." } });
    await pressInside("Remove", "bo");
    expect(await confirm()).toMatch(/refused: .*They own the bill\./);
  });
  it("a delete takes the typed address", async () => {
    withOwner();
    await pressInside("Delete for good", "ana");
    expect(dialog()!.props.typed).toBe(at("ana"));
    answers[route] = () => ({ status: 200, body: {} });
    await confirm();
    expect(sent[0].body).toEqual({ org_slug: "kite", email: at("ana"), mode: "purge", confirm: at("ana") });
  });
  it("the only owner cannot go with no new billing owner", async () => {
    withOwner();
    await pressInside("Remove", "zed");
    expect(act().blocked).toBe("Choose the new owner");
    fill(field("select"), at("bo"));
    answers[route] = () => ({ status: 200, body: {} });
    await confirm();
    expect(sent[0].body).toMatchObject({ email: at("zed"), new_owner_email: at("bo") });
    // Nobody can take it: the button stays off and says why.
    const members = [person("zed", ["core"], { role: "owner" })];
    hooks.state.clear();
    props = { ...props, members, picture: { ...PICTURE, members } };
    await pressInside("Remove", "zed");
    expect(act().blocked).toContain("The only owner");
  });
  it("makes an owner on Aroh only, and a split answer keeps the act", async () => {
    withOwner();
    expect(acts("ana")).not.toContain("Make owner");
    expect(buttons(show()).map(label)).not.toContain("Add a person");
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    expect(acts("ana")).toContain("Make owner");
    expect(acts("zed")).not.toContain("Make owner");
    answers["/api/operator/members/make-owner"] = () => ({ status: 200, body: {} });
    await pressOn("Make owner", "ana");
    await confirm();
    expect(sent[0]).toEqual({ path: "/api/operator/members/make-owner",
      body: { org_slug: "kite", email: at("ana"), confirm: at("ana") } });
    expect(acts("ana")).not.toContain("Make owner");
  });
  it("gives a seat to a new address on Aroh", async () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    await press("Add a person");
    expect(act().blocked).toBe("Type the email");
    fill(field("input"), " new@kite.example ");
    answers["/api/operator/seats"] = () => ({ status: 200, body: { assigned: true, seat: "allocated" } });
    await confirm();
    expect(sent[0]).toEqual({ path: "/api/operator/seats",
      body: { org_slug: "kite", plan_slug: "core", email: "new@kite.example" } });
  });
});
