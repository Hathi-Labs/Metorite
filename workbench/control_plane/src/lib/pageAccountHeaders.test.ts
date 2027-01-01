/**
 * MT-1k: what the web server passes on for a page, and what it never does.
 *
 * Spec: `project-docs/specs/saas_multitenancy.md` §11 MT-1k, "The page names
 * its organization". A save names the organization that its page was opened for.
 *
 * Mutations. Each one turns this file red:
 * - `pageHeaders` copies the mark of the incoming request;
 * - `pageHeaders` drops `oneId` and passes each value on;
 * - `pageHeaders` fills a missing value in;
 * - `pageHeaders` answers the mark with no incoming request;
 * - `gatewayHeaders` drops `withoutPageNames`;
 * - `pageHeaders` drops the `try` of a value;
 * - a second file names the mark.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

/** The incoming request. Null: the code runs with none, and `headers()` throws, as in Next. */
const incoming = vi.hoisted(() => ({ value: null as Record<string, string> | null }));
/** The names whose read throws. */
const unreadable = vi.hoisted(() => ({ names: [] as string[] }));
const upstream = vi.hoisted(() => ({ calls: [] as { url: string; headers: Record<string, string> }[] }));

vi.mock("next/headers", () => ({
  headers: async () => {
    const all = incoming.value;
    if (!all) throw new Error("`headers` was called outside a request scope");
    // Not a `Headers`: it refuses some of the values that this file sends.
    return {
      get: (name: string) => {
        if (unreadable.names.includes(name.toLowerCase())) throw new Error("unreadable");
        return all[name.toLowerCase()] ?? null;
      },
    };
  },
}));
vi.mock("@/auth", () => ({
  auth: async () => ({ user: { email: "member@acme.test" }, organization: { id: "from-the-session" } }),
  isAuthEnabled: true,
}));
vi.mock("@/lib/gatewayFetch", () => ({
  gatewayFetch: async (url: string, init: { headers: Record<string, string> }) => {
    upstream.calls.push({ url, headers: init.headers });
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  },
}));

import { gatewayHeaders, headersActingAs, serviceHeaders } from "@/lib/gateway";
import { oneId, OTHER_ORGANIZATION_TEXT, otherOrganizationText, PAGE_MARK_HEADER, PAGE_MEMBER_HEADER, PAGE_ORG_HEADER } from "./pageAccountHeaders";

const ORG = "11111111-1111-4111-8111-111111111111";
const MEMBER = "22222222-2222-4222-8222-222222222222";
const ORG_IN = PAGE_ORG_HEADER.toLowerCase();
const MEMBER_IN = PAGE_MEMBER_HEADER.toLowerCase();
const PAGE_NAMES = [PAGE_MARK_HEADER, PAGE_ORG_HEADER, PAGE_MEMBER_HEADER];
/** The three page headers of `sent`, in any case of the name. */
const pageOf = (sent: Record<string, string>) =>
  Object.fromEntries(Object.entries(sent).filter(([n]) => PAGE_NAMES.some((p) => p.toLowerCase() === n.toLowerCase())));

const STRANGE: [string, string][] = [
  ["empty", ""],
  ["spaces", " ".repeat(36)],
  ["a space at the end", `${ORG} `],
  ["two values", `${ORG}, ${ORG}`],
  ["a comma", `${ORG.slice(0, 35)},`],
  ["not a UUID", "acme"],
  ["other characters", "é".repeat(36)],
  ["a control character", `${ORG.slice(0, 35)}\u0007`],
  ["a line break", `${ORG.slice(0, 34)}\r\n`],
  ["a very long value", "1".repeat(200_000)],
];

beforeEach(() => {
  incoming.value = {};
  unreadable.names = [];
  upstream.calls = [];
});

describe("the page headers of the web server", () => {
  it("passes on the two values that the page sent, and adds the mark", async () => {
    incoming.value = { [ORG_IN]: ORG.toUpperCase(), [MEMBER_IN]: MEMBER };
    expect(pageOf(await gatewayHeaders())).toEqual({
      [PAGE_MARK_HEADER]: "1", [PAGE_ORG_HEADER]: ORG, [PAGE_MEMBER_HEADER]: MEMBER,
    });
  });

  it("fills nothing in for a page that sent no value", async () => {
    expect(pageOf(await gatewayHeaders())).toEqual({ [PAGE_MARK_HEADER]: "1" });
    incoming.value = { [ORG_IN]: ORG };
    expect(pageOf(await gatewayHeaders())).toEqual({ [PAGE_MARK_HEADER]: "1", [PAGE_ORG_HEADER]: ORG });
  });

  it.each(["0", "", "agent", "x".repeat(5_000)])("sends its own mark for a browser that sends %j", async (mark) => {
    incoming.value = { [PAGE_MARK_HEADER.toLowerCase()]: mark };
    const sent = await gatewayHeaders();
    expect(pageOf(sent)).toEqual({ [PAGE_MARK_HEADER]: "1" });
    expect(sent["X-User-Email"]).toBe("member@acme.test");
  });

  it.each(STRANGE)("drops %s, and the call still goes", async (_name, value) => {
    incoming.value = { [ORG_IN]: value, [MEMBER_IN]: value };
    const sent = await gatewayHeaders();
    expect(pageOf(sent)).toEqual({ [PAGE_MARK_HEADER]: "1" });
    // `fetch` builds a `Headers` of them, and that throws on a bad value.
    expect(() => new Headers(sent)).not.toThrow();
  });

  it("leaves out a value that it cannot read, and the call still goes", async () => {
    incoming.value = { [ORG_IN]: ORG, [MEMBER_IN]: MEMBER };
    unreadable.names = [ORG_IN];
    expect(pageOf(await gatewayHeaders())).toEqual({ [PAGE_MARK_HEADER]: "1", [PAGE_MEMBER_HEADER]: MEMBER });
    unreadable.names = [ORG_IN, MEMBER_IN];
    const sent = await gatewayHeaders();
    expect(pageOf(sent)).toEqual({ [PAGE_MARK_HEADER]: "1" });
    expect(sent["X-User-Email"]).toBe("member@acme.test");
  });

  it("takes no page header from the `extra` of a route", async () => {
    const sent = await gatewayHeaders({ "x-page-call": "9", [PAGE_ORG_HEADER]: ORG, Accept: "text/plain" });
    expect(pageOf(sent)).toEqual({ [PAGE_MARK_HEADER]: "1" });
    expect(sent.Accept).toBe("text/plain");
  });

  it("sends none with no incoming request, and none from the other two doors", async () => {
    incoming.value = null;
    expect(pageOf(await gatewayHeaders({ "x-page-call": "1" }))).toEqual({});
    incoming.value = { [ORG_IN]: ORG, [MEMBER_IN]: MEMBER };
    expect(pageOf(headersActingAs("member@acme.test"))).toEqual({});
    expect(pageOf(serviceHeaders("a test"))).toEqual({});
  });
});

describe("the four saves, through their real routes", () => {
  const ask = (body: object) =>
    new NextRequest("http://localhost/api/x", { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
  const at = (...path: string[]) => ({ params: Promise.resolve({ path }) });
  const SAVES: [string, () => Promise<unknown>][] = [
    ["/crm/forms", async () => (await import("@/app/api/crm/[...path]/route")).POST(ask({ name: "x" }), at("forms"))],
    ["/knowledge/pages", async () => (await import("@/app/api/knowledge/[...path]/route")).POST(ask({ title: "x" }), at("pages"))],
    ["/agent-guidance", async () => (await import("@/app/api/agent-guidance/route")).POST(ask({ project_id: null, body: "x" }))],
    ["/chat/sessions", async () => (await import("@/app/api/chat/sessions/route")).POST(ask({ id: "x" }))],
  ];

  it.each(SAVES)("%s carries the mark and the two values", async (path, save) => {
    incoming.value = { [ORG_IN]: ORG, [MEMBER_IN]: MEMBER };
    await save();
    expect(upstream.calls).toHaveLength(1);
    expect(new URL(upstream.calls[0].url).pathname).toBe(path);
    expect(pageOf(upstream.calls[0].headers)).toEqual({
      [PAGE_MARK_HEADER]: "1", [PAGE_ORG_HEADER]: ORG, [PAGE_MEMBER_HEADER]: MEMBER,
    });
  });
});

describe("the shape and the sentence", () => {
  it("reads one UUID only", () => {
    expect(oneId(ORG)).toBe(ORG);
    for (const [name, value] of STRANGE) expect(oneId(value), name).toBeNull();
    for (const value of [null, undefined, 7, [ORG]]) expect(oneId(value)).toBeNull();
  });

  it("reads the sentence of this refusal, and of no other", () => {
    expect(otherOrganizationText({ code: "other_organization", message: "Load the page." })).toBe("Load the page.");
    for (const detail of [null, undefined, "text", [], { code: "x", message: "y" }, { code: "other_organization" }])
      expect(otherOrganizationText(detail)).toBeNull();
  });
});

describe("the sources", () => {
  const SRC = join(process.cwd(), "src");
  const files = (dir: string): string[] =>
    readdirSync(dir).flatMap((name) => {
      const full = join(dir, name);
      if (statSync(full).isDirectory()) return files(full);
      return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [full] : [];
    });
  const naming = (word: RegExp) =>
    files(SRC).filter((f) => word.test(readFileSync(f, "utf8"))).map((f) => relative(SRC, f).replaceAll("\\", "/")).sort();

  it("name the mark in the web server only", () => {
    expect(naming(/x-page-call|PAGE_MARK/i)).toEqual(["lib/gateway.ts", "lib/pageAccountHeaders.ts"]);
  });

  it("keep the values of a page out of each server file", () => {
    const users = naming(/from "@\/lib\/pageAccount"/);
    expect(users).toContain("components/AccessProvider.tsx");
    expect(users.filter((f) => f.startsWith("app/api/") || ["auth.ts", "proxy.ts", "lib/gateway.ts"].includes(f))).toEqual([]);
  });
});

describe("the sentence of a 409", () => {
  it("is the sentence of the gateway", () => {
    const py = readFileSync(join(process.cwd(), "../../packages/acb_auth/acb_auth/page_org_check.py"), "utf8");
    const m = /OTHER_ORGANIZATION_TEXT = \(\s*"([^"]*)"\s*"([^"]*)"\s*\)/.exec(py);
    expect(m && `${m[1]}${m[2]}`).toBe(OTHER_ORGANIZATION_TEXT);
  });
});
