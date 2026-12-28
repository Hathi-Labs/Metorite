/**
 * 🔴 Every act of the customer pages and of the staff list, pressed by its
 * button (task 6963,
 * `operator_console_redesign.md` §5). A button that somebody removes, a wrong
 * path, a wrong body, a lost danger tone and a second request all fail here.
 *
 * The real screens run, the real `Dialog` too. Only the browser modal, the
 * router and `fetch` are fakes.
 */
import { createElement as h, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("@/lib/draw.testkit")).hooks }));
vi.mock("./ui/modal", async () => {
  const { hooks } = await import("@/lib/draw.testkit");
  return {
    useModal: (f: () => void) => {
      modal.escape = f;
      // The number stays while the same dialog stays on screen.
      modal.shown = hooks.useState(() => ++modal.opened)[0] as number;
      return { current: null };
    },
  };
});
vi.mock("next/navigation", () => ({ useRouter: () => router }));
const modal = vi.hoisted(() => ({ escape: () => {}, opened: 0, shown: 0 }));
const router = vi.hoisted(() => ({ refresh: vi.fn(), push: vi.fn() }));

import { flat, mount, nameOf, words, type Drawn } from "@/lib/draw.testkit";
import { ABSENT, ERASES } from "@/lib/customerForms";
import { UNCONFIRMED } from "@/lib/formClose";
import { dangerSight, type DangerSight } from "@/lib/dangerActs";
import { headActs } from "@/lib/lifecycle";
import type { SeatPicture } from "@/lib/seatTiers";
import { files, code, rel } from "@/lib/walk.testkit";
import { AccountDanger, HeadActs, RenameAct } from "./customers/[slug]/HeadActs";
import Keys from "./customers/[slug]/Keys";
import People from "./customers/[slug]/People";
import SeatCount from "./customers/[slug]/SeatCount";
import CloseForm from "./forms/CloseForm";
import NewCustomer from "./NewCustomer";
import Staff from "./team/Staff";

// ── The Console, as the test wants it ──────────────────────────────────────

type Reply = { status: number; body: unknown };
let replies: Record<string, Reply[]>;
let sent: { path: string; body: unknown }[];
/** While it is set, no answer comes, as on a slow line. */
let hold: Promise<void> | null;
const store = { setItem: vi.fn(), getItem: vi.fn() };

/** The next answers of a path. The last one repeats. No answer: a good one. */
const says = (path: string, ...list: (Reply | [number, unknown])[]) => {
  replies[path] = list.map((r) => (Array.isArray(r) ? { status: r[0], body: r[1] } : r));
};
const tick = async () => {
  for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0));
};

beforeEach(() => {
  replies = {};
  sent = [];
  hold = null;
  router.refresh.mockReset();
  router.push.mockReset();
  store.setItem.mockReset();
  vi.stubGlobal("document", { activeElement: null, body: null });
  vi.stubGlobal("localStorage", store);
  vi.stubGlobal("sessionStorage", store);
  vi.stubGlobal("window", { localStorage: store, sessionStorage: store });
  vi.stubGlobal("fetch", async (path: string, init?: { method?: string; body?: string }) => {
    if (init?.method === "POST" || init?.method === "PATCH") sent.push({ path, body: JSON.parse(init.body ?? "null") });
    if (hold) await hold;
    const list = replies[path.split("?")[0]] ?? [{ status: 200, body: { ok: true } }];
    const r = list.length > 1 ? list.shift()! : list[0];
    const text = typeof r.body === "string" ? r.body : JSON.stringify(r.body);
    return { ok: r.status < 300, status: r.status, text: async () => text, json: async () => JSON.parse(text) };
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

// ── The screen, as a person uses it ────────────────────────────────────────

function open(make: () => ReactNode) {
  const p = mount(make);
  const submits = () => p.all().filter((d) => d.type === "button" && d.props.type === "submit");
  return {
    ...p,
    async press(name: string) {
      await p.press(name);
      await tick();
    },
    /** Type in the field under a label, as a person does. */
    async fill(label: string, value: string) {
      const box = p.all().find((d) => d.type === "div" && d.kids.some((k) => typeof k !== "string" && k.type === "label" && words(k.kids) === label));
      const field = box && flat(box.kids).find((d) => d.type === "input" || d.type === "select");
      if (!field) throw new Error(`No field ${label}`);
      (field.props.onChange as (e: unknown) => void)({ target: { value }, currentTarget: { value } });
      await tick();
    },
    /** The confirm button: the last submit of the screen. It must say `label`. */
    button(label: string): Drawn {
      const b = submits().at(-1);
      if (!b || nameOf(b) !== label) throw new Error(`The confirm button is ${b ? nameOf(b) : "gone"}, not ${label}`);
      return b;
    },
    async confirm(label: string) {
      if (this.button(label).props.disabled) return;
      await p.submit();
      await tick();
    },
    dialog: () => p.all().find((d) => d.type === "dialog"),
  };
}
type Screen = ReturnType<typeof open>;

const PLANS = [{ slug: "core", name: "Core", kind: "core", price_paise: 50_000, sort_order: 1 }];
const org = (over: object = {}) => ({ slug: "kite", name: "Kite", status: "active", subscription: "active" as string | null, ...over });
const role = (r: string) => dangerSight({ method: "session", actor: "sam@example.com", role: r });
const top = (over: object = {}, sight = role("admin")) =>
  h(HeadActs, { org: org(over), plans: PLANS, plansError: null, price: { inrPerCredit: 1, inrPerUsd: 85 }, canMove: sight.account });
const bottom = (over: object = {}, sight = role("admin")) => h(AccountDanger, { org: org(over), canMove: sight.account });
/** The head of the customer page, and the danger zone at its end. */
const head = (over: object = {}) => () => [top(over), bottom(over)];
const KEY = { prefix: "cc_live_fixture", token: "cc_live_fixture_notarealsecret" };
const keys = () => h(Keys, { slug: "kite", keys: [{ prefix: KEY.prefix, label: null, created_at: "", revoked: false }], error: null, now: new Date() });
const staff = () => h(Staff, { rows: [
  { id: "7", email: "sam@example.com", role: "viewer", status: "active", has_signed_in: true, live_sessions: 1 },
  { id: "8", email: "old@example.com", role: "editor", status: "deactivated", has_signed_in: true, live_sessions: 0 },
] });
const seat = (assigned: number) => ({ plan_slug: "core", purchased: 9, assigned, available: 9 - assigned, oversubscribed: false });
const who = (name: string, seats: string[], over: object = {}) => ({ email: `${name}@kite.example`, role: "member", status: "active", seats, ...over });
const MEMBERS = [who("zed", ["core"], { role: "owner" }), who("ana", ["core"]), who("dev", []), who("ivy", [], { status: "invited" })];
const picture = (over: Partial<SeatPicture> = {}): SeatPicture => ({ seats: [seat(2)], members: MEMBERS, tiers: [], changes: [], offers: [], readAt: 1, ...over });
const people = (over: Partial<SeatPicture> = {}, sight: DangerSight = role("admin")) => () =>
  h(People, { slug: "kite", plans: PLANS, members: MEMBERS, membersError: null, seats: [seat(2)], picture: picture(over), sight });
const tiered = people({
  seats: [seat(2), { ...seat(1), plan_slug: "pro" }],
  tiers: [{ plan_slug: "core", display_name: "Standard", rank: 1 }, { plan_slug: "pro", display_name: "Pro", rank: 2 }],
  members: [...MEMBERS, who("bo", ["pro"])],
  changes: [{ member_email: "bo@kite.example", to_tier: "core", to_name: "Standard", effective_at: "2031-03-01T00:00:00Z", blocked: false }],
});

type Row = {
  act: string;
  screen: () => ReactNode;
  /** The controls to press first: the person that holds the act. */
  via?: string[];
  /** The control that opens the dialog, by its name. */
  opener: string;
  fields?: Record<string, string>;
  confirm: string;
  /** The words that the person must type first. */
  typed?: string;
  danger?: true;
  path: string;
  body: object;
  brand?: "aroh";
};
const life = (act: string, status: string, target: string, over: Partial<Row> = {}): Row => ({
  act: `${act} (${status})`,
  screen: head({ status }),
  opener: act,
  fields: { Reason: " late " },
  confirm: act,
  path: "/api/operator/lifecycle",
  body: { org_slug: "kite", target, reason: "late" },
  ...over,
});
const member = (act: string, name: string, over: Partial<Row>): Row => ({
  act,
  screen: people(),
  opener: `${act}, ${name}@kite.example`,
  confirm: act,
  path: "/api/operator/members/remove",
  body: { org_slug: "kite", email: `${name}@kite.example`, mode: "remove", confirm: `${name}@kite.example` },
  ...over,
});

const ACTS: Row[] = [
  { act: "Add credits", screen: head(), opener: "Credits", fields: { Credits: "500", Kind: "grant", Reference: "gift" }, confirm: "Add", path: "/api/operator/credits", body: { org_slug: "kite", credits: "500", reason: "grant", ref: "gift" } },
  { act: "Start a paid plan", screen: head({ subscription: null }), opener: "Start a paid plan", fields: { Seats: "7", "Payment reference": "N1" }, confirm: "Start", path: "/api/operator/activate", body: { org_slug: "kite", plan_slug: "core", seats: 7, reference: "N1" } },
  { act: "Rename", screen: () => h(RenameAct, { slug: "kite", name: "Kite" }), opener: "Rename", fields: { Name: "Kite Ltd" }, confirm: "Rename", path: "/api/operator/orgs/rename", body: { org_slug: "kite", name: "Kite Ltd" } },
  life("Suspend", "active", "suspended", { danger: true }),
  life("Cancel account", "active", "cancelled", { danger: true }),
  life("End trial", "trial", "active"),
  life("Mark active", "past_due", "active"),
  life("Resume", "suspended", "active"),
  life("Reinstate", "cancelled", "active"),
  life("Mark deleted", "cancelled", "deleted", { danger: true, typed: "kite" }),
  { act: "Purge", screen: head({ status: "deleted" }), opener: "Purge data", fields: { Reason: " asked by mail " }, confirm: "Purge", typed: "kite", danger: true, path: "/api/operator/purge", body: { org_slug: "kite", confirm: "kite", reason: "asked by mail" } },
  { act: "Change the seats", screen: () => h(SeatCount, { slug: "kite", seats: [seat(2)], plans: [{ slug: "core", label: "Core", offSale: false }], plansError: null }), opener: "Change the seats", fields: { Seats: "12", Reason: "growth" }, confirm: "Save", path: "/api/operator/seats/count", body: { org_slug: "kite", plan_slug: "core", seats: 12, reason: "growth" } },
  { act: "New API key", screen: keys, opener: "New API key", fields: { Label: " box " }, confirm: "Create", path: "/api/operator/keys", body: { org_slug: "kite", label: "box" } },
  { act: "Revoke a key", screen: keys, opener: `Revoke ${KEY.prefix}`, fields: { Reason: " leaked " }, confirm: "Revoke", danger: true, path: "/api/operator/keys/revoke", body: { org_slug: "kite", prefix: KEY.prefix, reason: "leaked" } },
  { act: "Revoke a key, with no reason", screen: keys, opener: `Revoke ${KEY.prefix}`, fields: { Reason: "  " }, confirm: "Revoke", danger: true, path: "/api/operator/keys/revoke", body: { org_slug: "kite", prefix: KEY.prefix } },
  { act: "Change a role", screen: staff, opener: "Change role, sam@example.com", fields: { Role: "editor", Reason: " new job " }, confirm: "Save", path: "/api/operator/operators/7", body: { role: "editor", reason: "new job" } },
  { act: "Change a role, with no reason", screen: staff, opener: "Change role, sam@example.com", fields: { Role: "editor" }, confirm: "Save", path: "/api/operator/operators/7", body: { role: "editor" } },
  { act: "Deactivate", screen: staff, opener: "Deactivate, sam@example.com", fields: { Reason: " left " }, confirm: "Deactivate", danger: true, path: "/api/operator/operators/7", body: { status: "deactivated", reason: "left" } },
  { act: "Deactivate, with no reason", screen: staff, opener: "Deactivate, sam@example.com", confirm: "Deactivate", danger: true, path: "/api/operator/operators/7", body: { status: "deactivated" } },
  { act: "Reactivate", screen: staff, opener: "Reactivate, old@example.com", fields: { Reason: " back " }, confirm: "Reactivate", path: "/api/operator/operators/8", body: { status: "active", reason: "back" } },
  { act: "Reactivate, with no reason", screen: staff, opener: "Reactivate, old@example.com", confirm: "Reactivate", path: "/api/operator/operators/8", body: { status: "active" } },
  member("Give a seat", "dev", { confirm: "Give", path: "/api/operator/seats", body: { org_slug: "kite", plan_slug: "core", email: "dev@kite.example" } }),
  member("Release seat", "ana", { confirm: "Release", danger: true, path: "/api/operator/seats/release", body: { org_slug: "kite", plan_slug: "core", email: "ana@kite.example" } }),
  { act: "Release a seat by email", screen: people(), opener: "Release a seat by email", fields: { Email: "ghost@kite.example" }, confirm: "Release", danger: true, path: "/api/operator/seats/release", body: { org_slug: "kite", plan_slug: "core", email: "ghost@kite.example" } },
  member("Remove", "ana", { via: ["ana@kite.example"], danger: true }),
  member("Revoke invite", "ivy", { via: ["ivy@kite.example"], danger: true }),
  member("Delete for good", "ana", { via: ["ana@kite.example"], confirm: "Delete", danger: true, typed: "ana@kite.example", body: { org_slug: "kite", email: "ana@kite.example", mode: "purge", confirm: "ana@kite.example" } }),
  member("Cancel the tier change", "bo", { screen: tiered, confirm: "Cancel change", path: "/api/operator/seats/tier/cancel", body: { org_slug: "kite", member_email: "bo@kite.example" } }),
  member("Make owner", "ana", { brand: "aroh", path: "/api/operator/members/make-owner", body: { org_slug: "kite", email: "ana@kite.example", confirm: "ana@kite.example" } }),
  { act: "Add a person", screen: people(), opener: "Add a person", brand: "aroh", fields: { Email: "new@kite.example" }, confirm: "Add", path: "/api/operator/seats", body: { org_slug: "kite", plan_slug: "core", email: "new@kite.example" } },
  { act: "New customer", screen: () => h(NewCustomer, { defaultDeploymentLabel: "gateway" }), opener: "Customer", fields: { Company: "Rig Co", "Owner email": "a@rig.example" }, confirm: "Create", path: "/api/operator/provision", body: { slug: "rig-co", name: "Rig Co", owner_email: "a@rig.example", deployment_label: "gateway", core_seats: 5 } },
];

async function ready(r: Row): Promise<Screen> {
  if (r.brand) vi.stubEnv("NEXT_PUBLIC_BRAND", r.brand);
  const p = open(r.screen);
  for (const v of r.via ?? []) await p.press(v);
  await p.press(r.opener);
  for (const [k, v] of Object.entries(r.fields ?? {})) await p.fill(k, v);
  return p;
}

describe("every act of §5", () => {
  it.each(ACTS.map((r) => [r.act, r] as const))("🔴 %s", async (_, r) => {
    const p = await ready(r);
    expect(sent, "an act must wait for its confirm").toEqual([]);
    if (r.typed) {
      expect(p.button(r.confirm).props.disabled, "the typed name is the lock").toBe(true);
      await p.confirm(r.confirm);
      expect(sent).toEqual([]);
      await p.fill(`Type ${r.typed}`, r.typed);
    }
    // The red button says that the act takes something away.
    expect(/fill/.test(String(p.button(r.confirm).props.className)), "the danger tone").toBe(r.danger === true);
    // Two presses on a slow line are one request.
    let answer = () => {};
    hold = new Promise<void>((go) => (answer = go));
    await p.confirm(r.confirm);
    await p.confirm(r.confirm);
    expect(sent).toEqual([{ path: r.path, body: r.body }]);
    hold = null;
    answer();
    await tick();
    expect(sent.filter((s) => s.path === r.path)).toHaveLength(1);
  });

  it("🔴 moves a person to another tier", async () => {
    const p = open(tiered);
    await p.press("Change tier, ana@kite.example");
    expect(p.button("Move").props.disabled).toBe(true);
    (p.all().find((d) => d.type === "input" && d.props.type === "radio" && d.props.value === "pro")!.props.onChange as () => void)();
    await p.confirm("Move to Pro");
    expect(sent).toEqual([{ path: "/api/operator/seats/tier", body: { org_slug: "kite", member_email: "ana@kite.example", seat_tier: "pro" } }]);
  });

  it("🔴 the only owner goes with a new billing owner only", async () => {
    const p = open(people());
    await p.press("zed@kite.example");
    await p.press("Remove, zed@kite.example");
    expect(p.button("Remove").props.disabled).toBe(true);
    await p.fill("New billing owner", "ana@kite.example");
    await p.confirm("Remove");
    expect(sent[0].body).toMatchObject({ email: "zed@kite.example", new_owner_email: "ana@kite.example" });
  });

  it("🔴 a bank payment carries its reference and its amount", async () => {
    const p = open(head());
    await p.press("Credits");
    await p.fill("Credits", "500");
    await p.fill("Kind", "manual");
    expect(p.button("Add").props.disabled).toBe(true);
    await p.fill("Paid, ₹", "600");
    await p.fill("Bank reference", "UTR1");
    await p.confirm("Add");
    expect(sent[0].body).toEqual({ org_slug: "kite", credits: "500", reason: "manual", ref: "UTR1", price_paid_inr: "600" });
  });

  it("🔴 a refusal shows word for word, and the dialog stays", async () => {
    says("/api/operator/lifecycle", [403, { detail: "Only an admin can suspend." }]);
    const p = open(head());
    await p.press("Suspend");
    await p.fill("Reason", "late");
    await p.confirm("Suspend");
    expect(p.text()).toContain("Only an admin can suspend.");
    expect(p.dialog()).toBeDefined();
    expect(router.refresh).not.toHaveBeenCalled();
  });

  it.each([
    ["Suspend", "active", ""], ["Cancel account", "active", ""], ["Resume", "suspended", ""], ["Mark deleted", "cancelled", "kite"],
  ] as const)("🔴 %s waits for a reason", async (act, status, typed) => {
    const p = open(head({ status }));
    await p.press(act);
    if (typed) await p.fill(`Type ${typed}`, typed);
    for (const blank of ["", "   "]) {
      await p.fill("Reason", blank);
      expect(p.button(act).props.disabled).toBe(true);
      expect(p.text()).toContain("Say why");
      await p.confirm(act);
    }
    expect(sent).toEqual([]);
    await p.fill("Reason", "late");
    expect(p.button(act).props.disabled).toBe(false);
  });

  it("a person who was just made an owner is one in the drawer too", async () => {
    vi.stubEnv("NEXT_PUBLIC_BRAND", "aroh");
    says("/api/operator/seats/summary", [500, {}]);
    const p = open(people());
    await p.press("Make owner, ana@kite.example");
    await p.confirm("Make owner");
    await p.press("ana@kite.example");
    expect(words(p.dialog()!.kids)).toContain("RoleOwner");
  });
  it("offers no owner act and no seat for a new address on Metorite", () => {
    const p = open(people());
    expect(p.has(/Make owner|Add a person/)).toBe(false);
  });
});

const STATES = ["trial", "active", "past_due", "suspended", "cancelled", "deleted"];
const TAKES_AWAY = /suspend|cancel account|delete|purge|remove|revoke/i;

describe("🔴 an act that takes something away is hard to reach (task 7049)", () => {
  it.each(STATES)("the head of a %s customer holds none", (status) => {
    const p = open(() => top({ status }));
    expect(p.has("Credits")).toBe(true);
    expect(p.has(TAKES_AWAY)).toBe(false);
  });
  it.each(STATES)("the danger zone of a %s customer holds them all, and is closed", (status) => {
    const p = open(() => bottom({ status }));
    const zone = p.all().filter((d) => d.type === "details");
    expect(zone).toHaveLength(1);
    expect(zone[0].props.open).toBeUndefined();
    expect(flat(zone[0].kids).filter((d) => d.type === "button").map(nameOf)).toEqual(
      headActs(org({ status })).filter((a) => a.danger).map((a) => a.label),
    );
  });
  it("a row of the people holds none, until the person opens", async () => {
    const p = open(people());
    expect(p.has("Release seat, ana@kite.example")).toBe(true);
    expect(p.has(TAKES_AWAY)).toBe(false);
    await p.press("ana@kite.example");
    const zone = p.all().find((d) => d.type === "details")!;
    expect(zone.props.open).toBeUndefined();
    expect(flat(zone.kids).filter((d) => d.type === "button").map(nameOf)).toEqual([
      "Remove, ana@kite.example",
      "Delete for good, ana@kite.example",
    ]);
  });
  it("a person who is removed can only be deleted", async () => {
    const p = open(people({ members: [who("gone", [], { status: "removed" })] }));
    await p.press("gone@kite.example");
    expect(p.has(/^Remove|^Revoke/)).toBe(false);
    expect(p.has("Delete for good, gone@kite.example")).toBe(true);
  });
});

describe("🔴 a staff role sees only the acts that it may do", () => {
  it.each([["viewer", false, false], ["editor", true, false], ["admin", true, true], ["nobody", false, false]] as const)(
    "%s", async (r, remove, purge) => {
      const p = open(people({}, role(r)));
      await p.press("ana@kite.example");
      expect(p.has("Remove, ana@kite.example")).toBe(remove);
      expect(p.has("Delete for good, ana@kite.example")).toBe(purge);
      // No empty box for a role with no act.
      expect(p.all().some((d) => d.type === "details")).toBe(remove || purge);
      for (const status of STATES) {
        expect(open(() => bottom({ status }, role(r))).has(TAKES_AWAY), status).toBe(purge);
      }
      expect(open(() => top({ status: "suspended" }, role(r))).has("Resume")).toBe(purge);
    });
});

describe("the state of the customer", () => {
  it("🔴 a deleted one can still pay, get credits and be purged", () => {
    const p = open(head({ status: "deleted", subscription: null }));
    for (const a of ["Start a paid plan", "Purge data", "Credits"]) expect(p.has(a), a).toBe(true);
  });
  it("🔴 a purged one has no act at all", () => {
    const p = open(head({ slug: "kite-purged-0a1b2c", status: "deleted", subscription: null }));
    expect(p.all().filter((d) => d.type === "button")).toEqual([]);
  });
  it("a paid one is offered no second plan", () => {
    expect(open(head()).has("Start a paid plan")).toBe(false);
  });
});

describe("the paid plan", () => {
  const start = async (status: string) => {
    const p = open(head({ status, subscription: null }));
    await p.press("Start a paid plan");
    await p.confirm("Start");
    return p;
  };
  const ENDS = { path: "/api/operator/lifecycle", body: { org_slug: "kite", target: "active", reason: "paid plan started" } };

  it("🔴 ends the trial too", async () => {
    await start("trial");
    expect(sent).toEqual([{ path: "/api/operator/activate", body: { org_slug: "kite", plan_slug: "core", seats: 5 } }, ENDS]);
  });
  it("ends no trial where there is none", async () => {
    await start("active");
    expect(sent.map((s) => s.path)).toEqual(["/api/operator/activate"]);
  });
  it("🔴 a retry after half a start never starts the plan twice", async () => {
    says(ENDS.path, [403, { detail: "Not now." }], [200, {}]);
    const p = await start("trial");
    expect(p.text()).toContain("The plan started.");
    expect(p.text()).toContain("Not now.");
    await p.confirm("End trial");
    expect(sent.map((s) => s.path)).toEqual(["/api/operator/activate", ENDS.path, ENDS.path]);
    expect(p.dialog()).toBeUndefined();
  });
  it("🔴 a refused start ends no trial, and can be tried again", async () => {
    says("/api/operator/activate", [409, { detail: "No." }]);
    const p = await start("trial");
    expect(sent.map((s) => s.path)).toEqual(["/api/operator/activate"]);
    expect(p.button("Start")).toBeDefined();
  });
});

describe("the credits", () => {
  it("🔴 are never free by default: a person chooses the kind first", async () => {
    const p = open(head());
    await p.press("Credits");
    await p.fill("Credits", "500");
    expect(p.button("Add").props.disabled).toBe(true);
    expect(p.text()).toContain("Choose the kind");
    await p.fill("Kind", "manual");
    expect(p.text()).toContain("Type the bank reference");
  });
});

describe("the purge", () => {
  const PATH = "/api/operator/purge";
  const purge = async (reason = "") => {
    const p = open(head({ status: "deleted" }));
    await p.press("Purge data");
    await p.fill("Reason", reason);
    await p.fill("Type kite", "kite");
    await p.confirm("Purge");
    return p;
  };
  it("🔴 accepts a missing company only after a second typed name", async () => {
    says(PATH, [409, { detail: "absent", needs_accept_absent: true }], [200, { rows: 12 }]);
    const p = await purge("asked");
    expect(sent).toEqual([{ path: PATH, body: { org_slug: "kite", confirm: "kite", reason: "asked" } }]);
    expect(p.text()).toContain(ABSENT);
    expect(p.text()).toContain(ERASES);
    expect(p.button("Finish").props.disabled).toBe(true);
    await p.fill("Type kite", "kite");
    await p.confirm("Finish");
    expect(sent[1]).toEqual({ path: PATH, body: { org_slug: "kite", confirm: "kite", reason: "asked", accept_absent: true } });
  });
  it("a blank reason sends no field", async () => {
    await purge("  ");
    expect(sent).toEqual([{ path: PATH, body: { org_slug: "kite", confirm: "kite" } }]);
  });
  it("any other refusal asks no second question", async () => {
    says(PATH, [409, { detail: "Not cancelled first." }]);
    const p = await purge();
    expect(p.text()).toContain("Not cancelled first.");
    expect(p.text()).not.toContain(ERASES);
  });
  it("🔴 the receipt shows, and neither the X nor Escape drops it", async () => {
    says(PATH, [200, { rows: 12 }]);
    const before = modal.opened;
    const p = await purge();
    expect(p.text()).toContain('"rows": 12');
    // 🔴 A dialog of its own. In the old one the focus is on the button, and
    // the next Enter closed the receipt.
    expect(modal.shown).toBe(modal.opened);
    expect(modal.opened).toBe(before + 2);
    await p.press("Close");
    expect(p.text()).toContain("Discard?");
    await p.press("Keep");
    modal.escape();
    expect(p.text()).toContain("Discard?");
    expect(router.push).not.toHaveBeenCalled();
    await p.press("Keep");
    await p.press("I saved it");
    expect(router.push).toHaveBeenCalledWith("/");
  });
});

describe("a new key", () => {
  const mint = async () => {
    says("/api/operator/keys", [200, KEY]);
    const p = open(keys);
    await p.press("New API key");
    await p.confirm("Create");
    return p;
  };
  const create = async () => {
    says("/api/operator/provision", [200, { created: true, key: KEY }]);
    const p = open(() => h(NewCustomer, { defaultDeploymentLabel: "gateway" }));
    await p.press("Customer");
    await p.fill("Company", "Rig Co");
    await p.fill("Owner email", "a@rig.example");
    await p.confirm("Create");
    return p;
  };
  it.each([["of a customer", mint], ["of a new customer", create]] as const)(
    "🔴 %s shows once, and neither the X nor Escape drops it", async (_, make) => {
      const before = modal.opened;
      const p = await make();
      expect(p.text()).toContain(KEY.token);
      expect(modal.shown).toBe(before + 2);
      await p.press("Close");
      expect(p.text()).toContain("Discard?");
      await p.press("Keep");
      modal.escape();
      expect(p.text()).toContain("Discard?");
      expect(p.text()).toContain(KEY.token);
      await p.press("Keep");
      expect(router.refresh).not.toHaveBeenCalled();
      await p.press("I saved it");
      expect(p.text()).not.toContain(KEY.token);
      expect(router.refresh).toHaveBeenCalled();
      expect(store.setItem).not.toHaveBeenCalled();
    });
  it("🔴 a key that nobody can read is not a plain failure", async () => {
    says("/api/operator/keys", [200, "<html>"]);
    const p = open(keys);
    await p.press("New API key");
    await p.confirm("Create");
    expect(p.text()).toContain("The key exists");
  });
  it("🔴 no file of this app keeps anything in the browser, but the theme", () => {
    // A key in a browser store outlives the dialog. A hook could write it from
    // any file, so the rule is on all of them.
    const STORE = /localStorage|sessionStorage|indexedDB|document\s*\.\s*cookie|\bcaches\b/;
    const all = [...files("app", /\.tsx?$/), ...files("lib", /\.tsx?$/)].filter((f) => !/\.(test|testkit)\./.test(f));
    expect(all.length).toBeGreaterThan(60);
    expect(all.filter((f) => STORE.test(code(f))).map(rel).sort()).toEqual(["app/ui/ThemeToggle.tsx", "lib/theme.ts"]);
  });
});

describe("a public form", () => {
  const FIND = "/api/operator/forms/find";
  const CLOSE = "/api/operator/forms/close";
  const STATE = "/api/operator/forms/state";
  const target = { org_slug: "tern", form_id: "f1" };
  const down = async (reason = "phishing") => {
    says(FIND, [200, { slug: "tern", organization: "Tern", form_id: "f1", form: "Contact", status: "live" }]);
    const p = open(() => h(CloseForm));
    await p.fill("Public link", "https://forms.example/f/x");
    await p.confirm("Find");
    await p.press("Take down");
    expect(p.button("Take down").props.disabled).toBe(true);
    await p.fill("Reason", reason);
    expect(String(p.button("Take down").props.className)).toMatch(/fill/);
    await p.confirm("Take down");
    return p;
  };
  it("🔴 is found by its link, and taken down once, with the reason", async () => {
    says(CLOSE, [200, { closed: true }]);
    const p = await down();
    expect(sent).toEqual([
      { path: FIND, body: { link: "https://forms.example/f/x" } },
      { path: CLOSE, body: { ...target, reason: "phishing" } },
    ]);
    expect(p.text()).toContain("“Contact” of Tern is down.");
  });
  it.each([
    ["down", { form: "Contact", status: "closed", up: false }, "“Contact” of Tern is down.", false],
    ["still up", { form: "Contact", status: "live", up: true }, "is still up. Close it again.", true],
    ["not readable", {}, UNCONFIRMED, true],
  ] as const)("🔴 a lost answer reads the state: %s", async (_, state, text, stays) => {
    says(CLOSE, [504, "<html>"]);
    says(STATE, [200, state]);
    const p = await down();
    expect(sent.at(-1)).toEqual({ path: STATE, body: target });
    expect(p.text()).toContain(text);
    expect(p.dialog() !== undefined).toBe(stays);
  });
});

describe("a seat with no person", () => {
  it("🔴 also shows when the list is empty", () => {
    const p = open(people({ members: [], seats: [seat(3)] }));
    expect(p.text()).toContain("3 seats have no person");
  });
});
