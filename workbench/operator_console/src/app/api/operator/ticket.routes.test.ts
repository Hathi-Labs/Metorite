/**
 * Each write of the gateway door goes with a ticket (OPC-ID-6, task 6975,
 * part C). `operator_signin_and_record.md` §4.3 and §7.1: done-when 41c, and
 * the console half of 31, 41, 41a and 41b.
 *
 * Only `fetch` and the sign-in gate are fake. So the test reads the real order,
 * the real headers and the real bodies of both clients.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const gate = vi.fn();
vi.mock("@/lib/route", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/route")>()),
  gate: () => gate(),
}));

import { POST as closeForm } from "./forms/close/route";
import { POST as makeOwner } from "./members/make-owner/route";
import { POST as remove } from "./members/remove/route";
import { POST as rename } from "./orgs/rename/route";
import { POST as provision } from "./provision/route";
import { POST as purge } from "./purge/route";
import { POST as seat } from "./seats/route";

const EMAIL = "ana@acme.test";
const FORM = "0b2f6a52-6f0d-4f0f-9d36-2f6f3f6f1a11";
const D = `/internal/operator/organizations/acme`;
const ASK = "POST /orgs/tickets";
const CLOSE = "POST /orgs/tickets/close";

type Act = {
  route: (r: Request) => Promise<Response>;
  body: Record<string, unknown>;
  ask: Record<string, unknown>;
  door: string;
  /** The first write on the Console, when it comes before the door. */
  firstWrite?: string;
};

const ACTS: Record<string, Act> = {
  purge: {
    route: purge,
    body: { org_slug: "acme", confirm: "acme" },
    ask: { org_slug: "acme", act: "purge" },
    door: `DELETE ${D}`,
  },
  rename: {
    route: rename,
    body: { org_slug: "acme", name: "Acme Two" },
    ask: { org_slug: "acme", act: "rename", value: "Acme Two" },
    door: `PATCH ${D}`,
  },
  form_close: {
    route: closeForm,
    body: { org_slug: "acme", form_id: FORM, reason: "a fake bank page" },
    ask: { org_slug: "acme", act: "form_close", target: FORM, value: "a fake bank page", label: "Launch" },
    door: `POST ${D}/forms/${FORM}/close`,
  },
  member_add: {
    route: seat,
    body: { org_slug: "acme", plan_slug: "core", email: EMAIL },
    ask: { org_slug: "acme", act: "member_add", target: EMAIL },
    door: `POST ${D}/members`,
    firstWrite: "POST /billing/seats",
  },
  member_remove: {
    route: remove,
    body: { org_slug: "acme", email: EMAIL, confirm: EMAIL, mode: "remove" },
    ask: { org_slug: "acme", act: "member_remove", target: EMAIL, value: "remove" },
    door: `DELETE ${D}/members/ana%40acme.test`,
  },
  member_make_owner: {
    route: makeOwner,
    body: { org_slug: "acme", email: EMAIL, confirm: EMAIL },
    ask: { org_slug: "acme", act: "member_make_owner", target: EMAIL },
    door: `POST ${D}/members/ana%40acme.test/make-owner`,
    firstWrite: "POST /registry/members/make-owner",
  },
  organization_provision: {
    route: provision,
    body: { slug: "acme", name: "Acme", owner_email: EMAIL, deployment_label: "box" },
    ask: { org_slug: "acme", act: "organization_provision" },
    door: `POST ${D}/provision`,
  },
};

type Answer = { status: number; body: unknown } | "lost";
type Sent = { key: string; headers: Record<string, string>; body: Record<string, unknown> | null };

let sent: Sent[];
let tickets: number;
/** The answers of one test, by key. A list gives one answer for each call. */
let says: Record<string, Answer | Answer[]>;

const ok = (body: unknown): Answer => ({ status: 200, body });
const keys = () => sent.map((s) => s.key);
const of = (key: string) => sent.filter((s) => s.key === key);
const closes = () => of(CLOSE).map((s) => s.body);
const doors = (act: string) => of(ACTS[act].door).map((s) => s.headers["X-Operator-Ticket"]);

const ALWAYS: Record<string, Answer> = {
  "GET /operators/session": ok({ method: "session", actor: "op@hathilabs.com", role: "admin" }),
  "GET /operators/elevate": ok({ required: true, elevated: true }),
  "GET /orgs": ok({ organizations: [{ slug: "acme", status: "deleted" }] }),
  "GET /billing/summary": ok({
    members: [
      { email: "own@acme.test", role: "owner", status: "active" },
      { email: EMAIL, role: "member", status: "active" },
    ],
  }),
  "POST /billing/seats": ok({ assigned: true, seat: "allocated" }),
  "POST /orgs/provision": ok({ organization_id: "o", key: { prefix: "p", token: "the-only-copy" } }),
  [`GET ${D}/forms/${FORM}`]: ok({ slug: "acme", form_id: FORM, form: "Launch", status: "live", up: true }),
  [`POST ${D}/provision`]: ok({ created: true, eligible: true }),
  [`PATCH ${D}`]: ok({ display_name: "Acme Two" }),
};

beforeEach(() => {
  sent = [];
  tickets = 0;
  says = {};
  gate.mockResolvedValue({ ok: true, authToken: "cc_sess_x" });
  for (const [name, value] of Object.entries({
    CUSTOMER_CONSOLE_URL: "http://console.test",
    CUSTOMER_CONSOLE_OPERATOR_TOKEN: "shared",
    GATEWAY_INTERNAL_URL: "http://gateway.test",
    GATEWAY_INTERNAL_TOKEN: "internal",
    GATEWAY_OPERATOR_TOKEN: "door",
    OPERATOR_PROVISION_BOTH_PLANES: "1",
    OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL: "box",
    NEXT_PUBLIC_BRAND: "aroh",
  })) vi.stubEnv(name, value);
  vi.spyOn(console, "warn").mockImplementation(() => {});
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const { pathname, search } = new URL(url);
    const check = search.includes("check=true") ? "?check" : "";
    const key = `${init.method} ${pathname}${check}`;
    sent.push({
      key,
      headers: init.headers as Record<string, string>,
      body: init.body ? JSON.parse(String(init.body)) : null,
    });
    const said = says[key];
    let answer = Array.isArray(said) ? said.shift() : said;
    if (answer === undefined && key === ASK) {
      tickets += 1;
      answer = ok({ record: `rec-${tickets}`, ticket: `tick-${tickets}`, expires_in: 300 });
    }
    answer ??= ALWAYS[key.replace("?check", "")] ?? ok({});
    if (answer === "lost") throw new Error("socket hang up");
    const { status, body } = answer;
    return { status, text: async () => JSON.stringify(body) };
  });
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const run = (act: string) =>
  ACTS[act].route(
    new Request("http://operator.test/x", { method: "POST", body: JSON.stringify(ACTS[act].body) }),
  );
const flag = (mode: string) => vi.stubEnv("GATEWAY_OPERATOR_TICKET", mode);

describe.each(Object.keys(ACTS))("%s", (act) => {
  it.each(["", "off"])("with the flag %j, sends no ask, no header and no close", async (mode) => {
    flag(mode);
    expect((await run(act)).status).toBe(200);
    expect(keys().filter((k) => k.includes("tickets"))).toEqual([]);
    expect(doors(act)).toEqual([undefined]);
  });

  it("asks with the person's session, acts with the ticket, and says done", async () => {
    flag("require");
    expect((await run(act)).status).toBe(200);
    expect(of(ASK).map((s) => s.body)).toEqual([ACTS[act].ask]);
    for (const key of [ASK, CLOSE]) {
      expect(of(key)[0].headers.Authorization).toBe("Bearer cc_sess_x");
    }
    expect(doors(act)).toEqual(["tick-1"]);
    expect(closes()).toEqual([{ record: "rec-1", result: "done" }]);
    // The ask is before the first write on each side. Only the create of a
    // company comes earlier, because before it there is no customer.
    const order = keys();
    const first = ACTS[act].firstWrite ?? ACTS[act].door;
    expect(order.indexOf(ASK)).toBeLessThan(order.indexOf(first));
    // The Console takes the ticket away in the registry purge.
    if (act === "purge") expect(order.indexOf(CLOSE)).toBeLessThan(order.indexOf("POST /orgs/purge"));
    // The ticket goes to the gateway, and to nobody else.
    for (const s of sent.filter((x) => x.key !== ACTS[act].door)) {
      expect(JSON.stringify(s)).not.toContain("tick-");
    }
  });

  it.each<[string, Answer]>([
    ["a refusal", { status: 403, body: { detail: "Forbidden" } }],
    ["no answer", "lost"],
    ["a 500", { status: 500, body: "x" }],
    ["a 200 with no ticket", ok({ record: "r" })],
  ])("after %s of the ask, require stops and report goes on", async (_why, answer) => {
    says[ASK] = answer;
    flag("require");
    const res = await run(act);
    expect(doors(act)).toEqual([]);
    const text = await res.text();
    if (act === "organization_provision") {
      // The body holds the only copy of the key, so this is never an error.
      expect(res.status).toBe(200);
      expect(text).toContain("the-only-copy");
      expect(JSON.parse(text).tenant).toMatchObject({ state: "pending" });
    } else {
      expect(res.status).toBe(_why === "a refusal" ? 403 : 502);
      expect(text).toContain("Nothing was changed.");
      if (ACTS[act].firstWrite) expect(keys()).not.toContain(ACTS[act].firstWrite);
    }
    sent = [];
    flag("report");
    expect((await run(act)).status).toBe(200);
    expect(doors(act)).toEqual([undefined]);
    expect(closes()).toEqual([]);
    expect(console.warn).toHaveBeenCalledWith(
      expect.stringMatching(new RegExp(`operator_ticket.not_asked act=${act} mode=report`)),
    );
  });

  it("a clear refusal of the gateway closes the ticket as failed", async () => {
    flag("require");
    // The form read and the checks answer as before.
    says[ACTS[act].door] = { status: 409, body: { detail: "no" } };
    await run(act);
    expect(closes()).toEqual([{ record: "rec-1", result: "failed" }]);
  });

  it("a flag with an unknown word stops the act", async () => {
    flag("requird");
    const res = await run(act);
    expect(doors(act)).toEqual([]);
    if (act !== "organization_provision") expect(res.status).toBe(503);
  });
});

describe("a lost answer of the gateway", () => {
  beforeEach(() => flag("require"));

  it.each(["purge", "rename", "member_remove", "member_make_owner"])(
    "%s closes its ticket as unconfirmed",
    async (act) => {
      says[ACTS[act].door] = "lost";
      await run(act).catch(() => undefined);
      expect(closes()).toEqual([{ record: "rec-1", result: "unconfirmed" }]);
    },
  );

  it.each(["member_add", "organization_provision"])("%s tries again with a NEW ticket", async (act) => {
    says[ACTS[act].door] = ["lost", ALWAYS[ACTS[act].door] ?? ok({ status: "active" })];
    expect((await run(act)).status).toBe(200);
    expect(doors(act)).toEqual(["tick-1", "tick-2"]);
    expect(closes()).toEqual([
      { record: "rec-1", result: "unconfirmed" },
      { record: "rec-2", result: "done" },
    ]);
  });

  // Done-when 41c.
  it.each<[string, () => void]>([
    ["the gateway refuses the second ticket", () => {
      says[ACTS.member_add.door] = ["lost", { status: 403, body: { detail: { reason: "ticket_used" } } }];
    }],
    ["the Console refuses the second ask", () => {
      says[ACTS.member_add.door] = "lost";
      says[ASK] = [ok({ record: "rec-1", ticket: "tick-1" }), { status: 403, body: {} }];
    }],
  ])("a seat stays when %s", async (_why, arrange) => {
    arrange();
    const res = await run("member_add");
    expect(res.status).toBe(502);
    expect(await res.text()).toContain("The seat stays");
    expect(keys()).not.toContain("POST /billing/seats/release");
  });

  it("a seat goes back when the gateway refused each ticket before the act", async () => {
    const no = { status: 503, body: { detail: { reason: "ticket_no_capability", message: "No." } } };
    says[ACTS.member_add.door] = [no, no];
    const res = await run("member_add");
    expect(res.status).toBe(502);
    expect(await res.text()).toContain("The seat was given back");
    // Not "unconfirmed": the gateway said that it did nothing.
    expect(closes().map((c) => c?.result)).toEqual(["failed", "failed"]);
  });

  it("says that the seat is still taken when the Console is down for the give-back", async () => {
    says[ACTS.member_add.door] = { status: 503, body: { detail: { reason: "ticket_no_answer" } } };
    says[ASK] = [ok({ record: "rec-1", ticket: "tick-1" }), "lost"];
    says["POST /billing/seats/release"] = "lost";
    const res = await run("member_add");
    expect(res.status).toBe(502);
    expect(await res.text()).toContain("could not be given back (no answer). Release it below.");
  });

  it("a seat stays when the second try is lost after a refused ticket", async () => {
    says[ACTS.member_add.door] = [
      { status: 503, body: { detail: { reason: "ticket_no_answer" } } },
      "lost",
    ];
    expect(await (await run("member_add")).text()).toContain("The seat stays");
    expect(keys()).not.toContain("POST /billing/seats/release");
  });

  it("a real refusal at the second try still gives the seat back", async () => {
    says[ACTS.member_add.door] = ["lost", { status: 409, body: { detail: { reason: "member_removed" } } }];
    expect((await run("member_add")).status).toBe(409);
    expect(keys()).toContain("POST /billing/seats/release");
  });

  it("a form that is still up closes as failed, and one that nobody can read as unconfirmed", async () => {
    says[ACTS.form_close.door] = "lost";
    await run("form_close");
    expect(closes()).toEqual([{ record: "rec-1", result: "failed" }]);
    sent = [];
    says[`GET ${D}/forms/${FORM}`] = [ALWAYS[`GET ${D}/forms/${FORM}`], "lost"];
    await run("form_close");
    expect(closes()).toEqual([{ record: "rec-2", result: "unconfirmed" }]);
  });
});

it.each(["member_add", "member_make_owner"])(
  "%s closes its ticket as failed when the Console write is refused",
  async (act) => {
    flag("require");
    const write = ACTS[act].firstWrite as string;
    for (const answer of [{ status: 409, body: {} }, "lost"] as Answer[]) {
      sent = [];
      says[write] = answer;
      await run(act).catch(() => undefined);
      expect(doors(act)).toEqual([]);
      expect(closes().map((c) => c?.result)).toEqual(["failed"]);
    }
  },
);

it("a takedown writes its rows by the ticket, and in report with no ticket by the old route", async () => {
  flag("require");
  await run("form_close");
  expect(keys()).not.toContain("POST /orgs/forms/takedown");
  flag("report");
  says[ASK] = "lost";
  sent = [];
  await run("form_close");
  expect(of("POST /orgs/forms/takedown").map((s) => s.body?.step)).toEqual(["asked", "closed"]);
});

it("a form that another operator closed a moment ago still ends the ticket", async () => {
  flag("require");
  says[ACTS.form_close.door] = ok({ already_closed: true });
  expect(await (await run("form_close")).json()).toMatchObject({ already_closed: true });
  expect(closes()).toEqual([{ record: "rec-1", result: "done" }]);
});

it("a name that the Console does not accept gets words that fit", async () => {
  flag("require");
  says[ASK] = { status: 422, body: { detail: "this act needs a value" } };
  const res = await run("rename");
  expect(res.status).toBe(422);
  expect(await res.text()).toContain("did not accept the name");
});

it("a Console that is busy answers 503, and nothing starts", async () => {
  flag("require");
  says[ASK] = { status: 503, body: { detail: "another act runs now. Try again" } };
  const res = await run("rename");
  expect(res.status).toBe(503);
  expect(await res.text()).toContain("The Console is busy. Nothing was changed. Try again.");
  expect(of(ACTS.rename.door)).toEqual([]);
});

it.each(Object.keys(ACTS))("%s: a Console that never answers the ask stops nothing in report", async (act) => {
  flag("report");
  vi.useFakeTimers();
  try {
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", (url: string, init: RequestInit) =>
      url.endsWith("/orgs/tickets") ? new Promise(() => {}) : real(url, init));
    const done = run(act);
    await vi.advanceTimersByTimeAsync(5_000);
    expect((await done).status).toBe(200);
    expect(doors(act)).toEqual([undefined]);
  } finally {
    vi.useRealTimers();
  }
});

it("a Console that never answers the close does not hold the act", async () => {
  flag("require");
  vi.useFakeTimers();
  try {
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", (url: string, init: RequestInit) =>
      url.endsWith("/tickets/close") ? new Promise(() => {}) : real(url, init));
    const done = run("rename");
    await vi.advanceTimersByTimeAsync(5_000);
    expect((await done).status).toBe(200);
    expect(console.warn).toHaveBeenCalledWith(expect.stringContaining("operator_ticket.not_closed"));
  } finally {
    vi.useRealTimers();
  }
});

it("a Console that never answers the give-back does not hold the answer", async () => {
  flag("require");
  vi.useFakeTimers();
  try {
    says[ACTS.member_add.door] = { status: 409, body: { detail: { reason: "member_removed" } } };
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", (url: string, init: RequestInit) =>
      url.endsWith("/billing/seats/release") ? new Promise(() => {}) : real(url, init));
    const done = run("member_add");
    await vi.advanceTimersByTimeAsync(5_000);
    expect(await (await done).text()).toContain("could not be given back (no answer)");
  } finally {
    vi.useRealTimers();
  }
});
