/**
 * The WIRING of the seat tiers on the customer page (PLN-5b): which control
 * calls which route, with which body, and what the page then shows.
 *
 * This suite is node-env and has no renderer, so a small driver stands in. It
 * calls the real `PeopleActions` and each component below it, keeps the state of
 * each hook by its place in the tree, and hands back the tree. A press calls the
 * real `onClick`. `fetch` and the focus of the page are the only other fakes.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactElement, ReactNode } from "react";

const hooks = vi.hoisted(() => {
  const state = new Map<string, unknown>();
  return {
    state,
    at: "",
    n: 0,
    useState(first: unknown) {
      const key = `${hooks.at}#${hooks.n++}`;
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
  useState: hooks.useState, useRef: hooks.useRef, useEffect: hooks.useEffect,
}));

import type { MemberRow, SeatRow } from "@/lib/format";
import type { SeatPicture } from "@/lib/seatTiers";
import { PeopleActions } from "./Actions";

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

/** The place of the focus: `body`, or the act and the row of a control. */
let focus = "body";
const BODY = {};

/** The few DOM reads that the focus rule makes, over a drawn element. */
function dom(node: Node): object {
  const own = (n: Node) => String(n.props["data-seat-act"] ?? "row");
  const row = String(node.props["data-seat-row"] ?? "");
  return {
    querySelectorAll: (q: string) =>
      flat(node.kids).filter((n) => n.props[q.slice(1, -1)] !== undefined).map((n) => ({
        dataset: { seatRow: n.props["data-seat-row"], seatAct: n.props["data-seat-act"] },
        disabled: n.props.disabled === true,
        focus: () => void (focus = n.props["data-seat-step"] !== undefined ? `step ${n.props.value}` : `${own(n)} ${row || String(n.props["data-seat-row"])}`),
        ...("data-seat-row" in n.props ? dom(n) : {}),
      })),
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

let props: Parameters<typeof PeopleActions>[0];
const show = () => draw({ type: PeopleActions, props, key: null } as unknown as ReactElement, "");
const row = (name: string) => flat(show()).find((n) => n.type === "tr" && words(n.kids).startsWith(at(name)))!;
const buttons = (nodes: (Node | string)[]) => flat(nodes).filter((n) => n.type === "button");
const button = (nodes: (Node | string)[], label: string) => buttons(nodes).find((b) => words(b.kids) === label);
/** Press a control as a browser does: a disabled one does nothing. */
const press = async (b: Node | undefined) => {
  if (!b) throw new Error("no such control");
  if (!b.props.disabled) await (b.props.onClick as () => unknown)();
};

/** What `fetch` answers, by path. A function runs while the request is open. */
let answers: Record<string, () => { status: number; body: unknown } | null>;
let sent: { path: string; body: unknown }[];
const reload = vi.fn();

beforeEach(() => {
  hooks.state.clear();
  focus = "body";
  vi.stubGlobal("document", { body: BODY, get activeElement() { return focus === "body" ? BODY : {}; } });
  sent = [];
  answers = { "/api/operator/seats/summary?org_slug=kite": () => ({ status: 200, body: summary(PICTURE) }) };
  props = {
    slug: "kite", plans: PLANS, members: PICTURE.members, membersError: null,
    seats: PICTURE.seats, picture: PICTURE,
  };
  vi.stubGlobal("window", { location: { reload } });
  reload.mockReset();
  vi.stubGlobal("fetch", async (path: string, init?: { body?: string }) => {
    sent.push({ path, body: init?.body ? JSON.parse(init.body) : null });
    const said = answers[path]?.() ?? null;
    if (!said) throw new Error("the network dropped");
    return new Response(JSON.stringify(said.body), { status: said.status });
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("what the page shows with two tiers", () => {
  it("names the tier of each member and keeps Unassigned", () => {
    const cell = (name: string) => words([row(name).kids[2]]);
    expect(cell("ana")).toBe("Standard");
    expect(cell("bo")).toBe("ProMoves to Standard on 2031-03-01.Cancel change");
    expect(cell("dev")).toBe("Unassigned");
  });
  it("shows a blocked change in the warning tone, and a change ahead without it", () => {
    const line = (name: string) => flat([row(name)]).find((n) => String(n.props.className).startsWith("seatwait"))!;
    expect(words(line("cara").kids)).toBe("Moves to Standard, due since 2026-12-20. Waits for a free seat.");
    expect(line("cara").props.className).toContain("warn-t");
    expect(line("bo").props.className).not.toContain("warn-t");
  });
  it("shows the Console's own counts by name, and adds nothing up", () => {
    const table = flat(show()).find((n) => n.type === "table")!;
    const lines = flat([table]).filter((n) => n.type === "tr").map((r) =>
      flat(r.kids).map((c) => words(c.kids)));
    expect(lines).toEqual([
      ["Plan", "Bought", "Seated", "Free"],
      ["Standard", "9", "8", "1"],
      ["Pro", "7", "6", "0"],
    ]);
  });
  it("offers a move only to a member who holds a tier, and a cancel only where a change waits", () => {
    const labels = (name: string) => buttons([row(name)]).map((b) => words(b.kids));
    expect(labels("ana")).toContain("Change tier");
    expect(labels("ana")).not.toContain("Cancel change");
    // Standard already waits for bo, so no other tier is left to move to.
    expect(labels("bo")).toEqual(expect.arrayContaining(["Release", "Cancel change"]));
    expect(labels("bo")).not.toContain("Change tier");
    expect(labels("dev")).toEqual(expect.arrayContaining(["Assign seat"]));
    expect(labels("dev")).not.toContain("Change tier");
  });
});

describe("a member with an app seat only", () => {
  beforeEach(() => {
    const members = [...PICTURE.members, person("eve", ["aroh"])];
    props = { ...props, members, picture: { ...PICTURE, members } };
  });
  it("is Unassigned with the app named, and is not counted as seated", () => {
    expect(words([row("eve").kids[2]])).toBe("Unassigned · Aroh");
    expect(words(show())).toContain("3 of 5 people seated · 2 unassigned");
  });
  it("offers Assign and no Release, and never posts the app plan", async () => {
    const labels = buttons([row("eve")]).map((b) => words(b.kids));
    expect(labels).toContain("Assign seat");
    expect(labels).not.toContain("Release");
    answers["/api/operator/seats"] = () => ({ status: 200, body: { assigned: true, seat: "allocated" } });
    await press(button([row("eve")], "Assign seat"));
    expect(sent[0]).toEqual({ path: "/api/operator/seats",
      body: { org_slug: "kite", plan_slug: "core", email: at("eve") } });
  });
});

describe("Seat a person by email", () => {
  const form = () => flat(show()).find((n) => n.type === "form" && words(n.kids).startsWith("Seat a person"))!;
  const type = (value: string) =>
    (flat([form()]).find((n) => n.type === "input")!.props.onChange as (e: object) => void)({ target: { value } });
  const summaryPath = "/api/operator/seats/summary?org_slug=kite";

  it("reads the rows again after a write, with no reload", async () => {
    type(at("dev"));
    answers["/api/operator/seats"] = () => ({ status: 200, body: { assigned: true, seat: "allocated" } });
    answers[summaryPath] = () => ({ status: 200, body: { ...summary(PICTURE),
      members: PICTURE.members.map((m) => (m.email === at("dev") ? { ...m, seats: ["core"] } : m)) } });
    await press(button([form()], "Assign seat"));
    expect(sent.map((s) => s.path)).toEqual(["/api/operator/seats", summaryPath]);
    expect(words([row("dev").kids[2]])).toBe("Standard");
    expect(words([form()])).not.toContain("Reload");
    expect(reload).not.toHaveBeenCalled();
  });
  it("shows the answer before the read ends, and a read that hangs ends", async () => {
    type(at("bo"));
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: false } });
    const clock = new AbortController();
    const limit = vi.spyOn(AbortSignal, "timeout").mockReturnValue(clock.signal);
    const plain = fetch;
    let reading = () => {};
    const started = new Promise<void>((go) => (reading = go));
    vi.stubGlobal("fetch", (path: string, init: RequestInit) => {
      if (path !== summaryPath) return plain(path, init);
      reading();
      return new Promise((_, fail) => init.signal?.addEventListener("abort", () => fail(new Error("too slow"))));
    });
    const write = press(button([form()], "Release seat"));
    await started;
    const first = `${at("bo")} held no Standard seat, so nothing changed.`;
    expect(words([form()])).toContain(first);
    expect(words([form()])).not.toContain("They hold");
    expect(limit).toHaveBeenCalledWith(15_000);
    clock.abort();
    await write;
    limit.mockRestore();
    // The rows of before stay, and say what the person holds.
    expect(words([form()])).toContain(`${first} They hold: Pro.`);
    expect(words(show())).toContain("Could not refresh");
    expect(button([form()], "Release seat")!.props.disabled).toBe(false);
  });
  it("does not say that a seat is free when nothing was released", async () => {
    type("BO@kite.example");
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: false } });
    await press(button([form()], "Release seat"));
    expect(words([form()])).toContain("BO@kite.example held no Standard seat, so nothing changed. They hold: Pro.");
    expect(words([form()])).not.toContain("free again");
  });
});

describe("with one tier, or with an older Console", () => {
  const plain = (tiers: SeatPicture["tiers"]) => {
    const members = [person("ana", ["core"]), person("dev", [])];
    const seats = [count("core", 3, 1, 2)];
    props = { ...props, members, seats, picture: { ...PICTURE, seats, members, tiers, changes: [] } };
  };
  for (const [name, tiers] of [["one tier", TIERS.slice(0, 1)], ["no list", []]] as const) {
    it(`looks as before (${name})`, async () => {
      plain([...tiers]);
      const page = show();
      expect(words([row("ana").kids[2]])).toBe("Seated");
      expect(words(page)).not.toMatch(/Seats by plan|Change tier|Cancel change|Standard/);
      expect(words(page)).toContain("Plan: Metorite");
      expect(flat(page).filter((n) => n.props.role === "status")).toEqual([]);
    });
  }
  it("reloads the page after a write, and reads nothing by itself", async () => {
    plain(TIERS.slice(0, 1));
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    await press(button([row("ana")], "Release"));
    expect(sent).toEqual([
      { path: "/api/operator/seats/release", body: { org_slug: "kite", plan_slug: "core", email: at("ana") } },
    ]);
    expect(reload).toHaveBeenCalledOnce();
  });
  it("shows no tier when the summary did not arrive", () => {
    props = { ...props, picture: null };
    expect(words([row("bo").kids[2]])).toBe("Seated");
  });
});

describe("the list of Seat count", () => {
  const select = () => flat(show()).find((n) => n.type === "select")!;
  const options = () => flat(select().kids).map((o) => [o.props.value, words(o.kids)]);
  const pick = (value: string) =>
    (select().props.onChange as (e: object) => void)({ target: { value } });
  const oneTier = () => {
    const members = [person("ana", ["core"])];
    const seats = [count("core", 3, 1, 2)];
    props = { ...props, members, seats, picture: { ...PICTURE, seats, members, tiers: TIERS.slice(0, 1), changes: [] } };
  };

  it("offers each tier and marks the ones that are not on sale", () => {
    expect(options()).toEqual([
      ["core", "Standard"], ["pro", "Pro (not on sale)"], ["max", "Max (not on sale)"],
    ]);
    // The form below assigns a seat, so it keeps the plans of the catalog.
    expect(flat(show()).filter((n) => n.type === "select")).toHaveLength(1);
  });
  it("offers them with one tier too, where Core keeps its name", () => {
    oneTier();
    expect(options()).toEqual([
      ["core", "Metorite"], ["pro", "Pro (not on sale)"], ["max", "Max (not on sale)"],
    ]);
  });
  it("is the catalog alone with an older Console, and empty with no catalog", () => {
    oneTier();
    props.picture = { ...props.picture!, offers: [] };
    expect(options()).toEqual([["core", "Metorite"]]);
    props = { ...props, plans: [], picture: PICTURE };
    expect(words(show())).toContain("No plans loaded");
  });
  it("shows the seats of the pick, says what the count is, and posts it", async () => {
    oneTier();
    expect(words(show())).not.toContain("not on sale yet");
    pick("pro");
    expect(words(show())).toContain("Now: no seats on this plan.");
    expect(words(show())).toContain("This tier is not on sale yet.");
    expect(words(show())).toContain("It records no payment.");
    const input = (hint: string) =>
      flat(show()).find((n) => n.type === "input" && String(n.props.placeholder).startsWith(hint))!;
    (input("e.g. 10").props.onChange as (e: object) => void)({ target: { value: "2" } });
    (input("e.g. pilot").props.onChange as (e: object) => void)({ target: { value: "pilot of Pro" } });
    answers["/api/operator/seats/count"] = () => ({ status: 200, body: { changed: true } });
    const form = flat(show()).find((n) => n.type === "form" && words(n.kids).startsWith("Seat count"))!;
    await (form.props.onSubmit as (e: object) => Promise<void>)({ preventDefault() {} });
    expect(sent).toEqual([{ path: "/api/operator/seats/count",
      body: { org_slug: "kite", plan_slug: "pro", seats: 2, reason: "pilot of Pro" } }]);
  });
});

describe("the focus after a write", () => {
  const cancel = async (name: string) => {
    answers["/api/operator/seats/tier/cancel"] = () => ({ status: 200, body: { cancelled: true } });
    answers["/api/operator/seats/summary?org_slug=kite"] = () => ({
      status: 200, body: { ...summary(PICTURE), tier_changes: [] } });
    settle();
    expect(focus).toBe("body");
    await press(button([row(name)], "Cancel change"));
  };
  it("goes to Change tier of the row", async () => {
    await cancel("cara");
    settle();
    expect(focus).toBe(`move ${at("cara")}`);
    // Once only: a later draw does not take the focus again.
    focus = "body";
    settle();
    expect(focus).toBe("body");
  });
  it("goes to the next seat control when the row offers no move", async () => {
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    answers["/api/operator/seats/summary?org_slug=kite"] = () => ({ status: 200, body: { ...summary(PICTURE),
      members: PICTURE.members.map((m) => (m.email === at("ana") ? { ...m, seats: [] } : m)) } });
    await press(button([row("ana")], "Release"));
    settle();
    expect(focus).toBe(`assign ${at("ana")}`);
  });
  it("goes to the row, and never to Delete, when no seat control is left", async () => {
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    answers["/api/operator/seats/summary?org_slug=kite"] = () => ({ status: 200, body: { ...summary(PICTURE),
      members: PICTURE.members.map((m) => (m.email === at("ana") ? { ...m, seats: [], status: "removed" } : m)) } });
    await press(button([row("ana")], "Release"));
    settle();
    expect(focus).toBe(`row ${at("ana")}`);
  });
  it("goes to the first choice when the step opens, and back to the row on Keep", async () => {
    settle();
    await press(button([row("ana")], "Change tier"));
    settle();
    expect(focus).toBe("step pro");
    // The browser drops the focus when the pressed control goes away.
    focus = "body";
    await press(button(show(), "Keep Standard"));
    settle();
    expect(focus).toBe(`move ${at("ana")}`);
  });
  it("moves to the step of the next row, with no Keep between", async () => {
    props = { ...props, picture: { ...PICTURE, changes: [] } };
    await press(button([row("ana")], "Change tier"));
    settle();
    expect(focus).toBe("step pro");
    focus = "elsewhere";
    await press(button([row("cara")], "Change tier"));
    settle();
    expect(focus).toBe("step core");
  });
  it("stays where the operator moved it", async () => {
    await cancel("cara");
    focus = "elsewhere";
    settle();
    expect(focus).toBe("elsewhere");
  });
});

/** Open the step of ana, pick Pro, and give back its confirm button. */
async function pickPro() {
  await press(button([row("ana")], "Change tier"));
  const step = () => flat(show()).find((n) => n.props.className === "confirmrow")!;
  const radio = flat([step()]).filter((n) => n.type === "input");
  expect(radio.map((r) => r.props.value)).toEqual(["pro"]);
  expect(button([step()], "Move")!.props.disabled).toBe(true);
  (radio[0].props.onChange as () => void)();
  return button([step()], "Move to Pro");
}
const MOVED = { changed: true, from_tier: "core", seat_tier: "pro", effective_at: null, blocked: false };
const after: SeatPicture = {
  ...PICTURE,
  seats: [count("core", 9, 7, 2), count("pro", 7, 7, 0)],
  members: PICTURE.members.map((m) => (m.email === at("ana") ? { ...m, seats: ["pro"] } : m)),
};
const said = () => {
  const page = flat(show());
  const of = (role: string) => words(page.filter((n) => n.props.role === role));
  return { status: of("status"), alert: of("alert") };
};

describe("a move", () => {
  it("says when it applies before the write, and posts nothing until the confirm", async () => {
    await pickPro();
    const step = words(flat(show()).find((n) => n.props.className === "confirmrow")!.kids);
    expect(step).toContain(`Move ${at("ana")} from Standard to another tier.`);
    expect(step).toContain("No free seat now. The move works only when a seat is free.");
    expect(sent).toEqual([]);
  });
  it("posts the pick to the tier door for the org of the page, then reads again", async () => {
    const go = await pickPro();
    answers["/api/operator/seats/tier"] = () => ({ status: 200, body: MOVED });
    answers["/api/operator/seats/summary?org_slug=kite"] = () => ({ status: 200, body: summary(after) });
    await press(go);
    expect(sent).toEqual([
      { path: "/api/operator/seats/tier", body: { org_slug: "kite", member_email: at("ana"), seat_tier: "pro" } },
      { path: "/api/operator/seats/summary?org_slug=kite", body: null },
    ]);
    expect(reload).not.toHaveBeenCalled();
    expect(said()).toEqual({ status: `✓ ${at("ana")} is now on Pro.`, alert: "" });
    expect(words([row("ana").kids[2]])).toBe("Pro");
    // The counts panel follows the same read.
    expect(words(show())).toContain("Standard972");
    expect(flat(show()).some((n) => n.props.className === "confirmrow")).toBe(false);
  });
  it("keeps the rows and the result when the read fails, and reads again on a press", async () => {
    const go = await pickPro();
    answers["/api/operator/seats/tier"] = () => ({ status: 200, body: MOVED });
    const good = answers["/api/operator/seats/summary?org_slug=kite"];
    answers["/api/operator/seats/summary?org_slug=kite"] = () => ({ status: 502, body: {} });
    await press(go);
    expect(said().status).toContain(`${at("ana")} is now on Pro.`);
    expect(said().status).toContain("Could not refresh. This list can be out of date.");
    expect(row("bo")).toBeDefined();
    answers["/api/operator/seats/summary?org_slug=kite"] = good;
    await press(button(show(), "Try again"));
    expect(said().status).not.toContain("Could not refresh");
    expect(said().status).toContain("is now on Pro");
  });
  it("shows a full tier as an alert, in the Console's numbers, and reads again", async () => {
    const go = await pickPro();
    answers["/api/operator/seats/tier"] = () => ({ status: 409, body: { detail: {
      reason: "seat_cap_exceeded", buy_more: { plan_slug: "pro", plan_name: "Pro", purchased: 7, assigned: 7 } } } });
    await press(go);
    expect(said()).toEqual({ status: "", alert:
      "Not done (409): every Pro seat is in use (7 of 7). Raise the seat count first. " +
      `This request changed nothing for ${at("ana")}.` });
    expect(sent).toHaveLength(2);
  });
  it("does not claim that nothing changed when no answer came", async () => {
    await press(await pickPro());
    expect(said().alert).toBe(
      `The Console did not confirm the change for ${at("ana")}. Check the row, then try again.`);
  });
});

describe("the other acts", () => {
  it("a cancel posts to the cancel door, for this member", async () => {
    answers["/api/operator/seats/tier/cancel"] = () => ({ status: 200, body: { cancelled: true } });
    await press(button([row("cara")], "Cancel change"));
    expect(sent[0]).toEqual({
      path: "/api/operator/seats/tier/cancel", body: { org_slug: "kite", member_email: at("cara") },
    });
    expect(said().status).toBe(`✓ The change is cancelled. ${at("cara")} keeps the present tier.`);
  });
  it("a release names the tier that the member holds", async () => {
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    await press(button([row("bo")], "Release"));
    expect(sent[0].body).toEqual({ org_slug: "kite", plan_slug: "pro", email: at("bo") });
    expect(said().status).toContain("The move to Standard no longer waits.");
  });
  it("an assign keeps the page too", async () => {
    answers["/api/operator/seats"] = () => ({ status: 200, body: { assigned: true, seat: "allocated" } });
    await press(button([row("dev")], "Assign seat"));
    expect(sent[0]).toEqual({
      path: "/api/operator/seats", body: { org_slug: "kite", plan_slug: "core", email: at("dev") },
    });
    expect(said().status).toBe(`✓ ${at("dev")} now holds a seat.`);
  });
  it("one write runs at a time: every write control of the tab is off meanwhile", async () => {
    let open: string[] = [];
    const look = () => {
      open = buttons(show()).filter((b) => !b.props.disabled).map((b) => words(b.kids));
      return { status: 200, body: { cancelled: true } };
    };
    answers["/api/operator/seats/tier/cancel"] = look;
    await press(button([row("cara")], "Cancel change"));
    expect(open).toEqual([]);
    expect(button([row("cara")], "Cancel change")!.props.disabled).toBe(false);
  });
});

describe("one write at a time", () => {
  const summaryPath = "/api/operator/seats/summary?org_slug=kite";
  const working = () => buttons(show()).filter((b) => !b.props.disabled).map((b) => words(b.kids));
  const field = (hint: string) =>
    flat(show()).find((n) => n.type === "input" && String(n.props.placeholder).startsWith(hint))!;
  const type = (hint: string, value: string) =>
    (field(hint).props.onChange as (e: object) => void)({ target: { value } });
  /** Make both forms ready, so only the lock can hold their buttons. */
  const fillForms = () => {
    type("e.g. 10", "12");
    type("e.g. pilot", "pilot of Standard");
    type("person@", at("dev"));
    expect(working()).toEqual(expect.arrayContaining(["Set seat count", "Assign seat", "Release seat"]));
  };
  /** Hold a write open. It gives back the way to end it. */
  const hold = (path: string, body: unknown = {}) => {
    let end = () => {};
    const wait = new Promise<void>((done) => (end = done));
    const plain = fetch;
    vi.stubGlobal("fetch", async (to: string, init?: { body?: string }) => {
      const answer = await plain(to, init);
      if (to === path) await wait;
      return answer;
    });
    answers[path] = () => ({ status: 200, body });
    return end;
  };
  const step = () => flat(show()).find((n) => n.props.className === "confirmrow")!;

  it.each([
    ["Remove", () => {}, "Remove now"],
    ["Delete permanently", () => type(at("ana"), at("ana")), "Delete for good"],
    ["Make owner", () => {}, "Make owner now"],
  ])("holds the open %s step while a write of another row runs", async (open, ready, go) => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    const members = [person("zed", ["core"], { role: "owner" }), ...PICTURE.members];
    props = { ...props, members, picture: { ...PICTURE, members } };
    fillForms();
    await press(button([row("ana")], open));
    ready();
    const old = button([step()], go)!;
    expect(old.props.disabled).toBe(false);
    const end = hold("/api/operator/seats/tier/cancel", { cancelled: true });
    const write = press(button([row("cara")], "Cancel change"));
    expect(working()).toEqual([]);
    // Its words stay: this step is not the write that runs.
    expect(button([step()], go)).toBeDefined();
    // A press on the page as it was before starts nothing, and frees nothing.
    await (old.props.onClick as () => unknown)();
    expect(sent.map((s) => s.path)).toEqual(["/api/operator/seats/tier/cancel"]);
    expect(working()).toEqual([]);
    end();
    await write;
    expect(button([step()], go)!.props.disabled).toBe(false);
    vi.unstubAllEnvs();
  });
  it("holds every control while a form writes, and while a step writes", async () => {
    fillForms();
    await press(button([row("ana")], "Remove"));
    let end = hold("/api/operator/seats", { assigned: true, seat: "allocated" });
    const form = flat(show()).find((n) => n.type === "form" && words(n.kids).startsWith("Seat a person"))!;
    let write = press(button([form], "Assign seat"));
    expect(working()).toEqual([]);
    end();
    await write;
    end = hold("/api/operator/members/remove");
    write = press(button([step()], "Remove now"));
    expect(working()).toEqual([]);
    expect(button([step()], "…")).toBeDefined();
    end();
    await write;
    expect(reload).toHaveBeenCalledOnce();
  });
  it("holds every control while the seat count writes", async () => {
    fillForms();
    const end = hold("/api/operator/seats/count", { changed: true });
    const form = flat(show()).find((n) => n.type === "form" && words(n.kids).startsWith("Seat count"))!;
    const write = (form.props.onSubmit as (e: object) => Promise<void>)({ preventDefault() {} });
    expect(working()).toEqual([]);
    end();
    await write;
  });
  it("clears the result of the last act before the next one", async () => {
    answers["/api/operator/seats/tier/cancel"] = () => ({ status: 200, body: { cancelled: true } });
    await press(button([row("cara")], "Cancel change"));
    expect(said().status).toContain("The change is cancelled");
    answers["/api/operator/seats/release"] = () => ({ status: 200, body: { released: true } });
    const end = hold("/api/operator/seats/release", { released: true });
    const write = press(button([row("bo")], "Release"));
    expect(said()).toEqual({ status: "", alert: "" });
    end();
    await write;
    expect(said().status).toContain("holds no Pro seat now");
    await press(button([row("ana")], "Change tier"));
    expect(said()).toEqual({ status: "", alert: "" });
    expect(sent.filter((s) => s.path === summaryPath)).toHaveLength(2);
  });
  it.each(["Remove", "Delete permanently"])("%s closes the tier step", async (open) => {
    await press(button([row("ana")], "Change tier"));
    await press(button([row("bo")], open));
    expect(flat(show()).filter((n) => n.props.className === "confirmrow")).toHaveLength(1);
    expect(flat(show()).some((n) => n.props["data-seat-step"] !== undefined)).toBe(false);
  });
});
