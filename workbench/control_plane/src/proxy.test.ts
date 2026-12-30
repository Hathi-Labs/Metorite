/**
 * The doors of `proxy.ts` for the admin-consent return (WS-17 EM-T3c).
 *
 * Spec: `project-docs/specs/email_app_master_plan.md` §10.4.3, "EM-T3c".
 *
 * An IT admin who approves Metorite has no Metorite session. Microsoft sends
 * that admin to the mail callback, and the callback sends the admin to the
 * public page `/oauth/approved`. So two paths pass the proxy signed out: that
 * page, and ONE exact API path. These cases prove that the exemption is that
 * exact path and nothing beside it. `authFailsClosed.test.ts` owns the auth
 * posture, and this file uses the same stand-in request.
 */
import { brandFor } from "@/lib/brand";
import { foremanInstallResponse } from "@/lib/foremanInstallFiles";
import { FOREMAN_INSTALL_PATHS } from "@/lib/foremanInstallNames";
import { MACHINE_HEALTH_PATHS } from "@/lib/machineHealthNames";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const posture = vi.hoisted(() => ({
  session: null as { user?: { email?: string } } | null,
  authCalls: 0,
}));

vi.mock("@/auth", () => ({
  auth: async () => {
    posture.authCalls += 1;
    return posture.session;
  },
  isAuthEnabled: true,
  isAuthConfigured: true,
  isDevBypass: false,
}));

import { BOX_SCRIPT_PATH } from "@/app/integrations/lib/box";
import { proxy } from "@/proxy";

function request(pathname: string, cookies: Record<string, string> = {}) {
  const url = `https://app.example.test${pathname}`;
  return {
    nextUrl: new URL(url),
    url,
    headers: new Headers({ host: "app.example.test" }),
    cookies: { getAll: () => Object.entries(cookies).map(([name, value]) => ({ name, value })) },
  } as unknown as Parameters<typeof proxy>[0];
}

/** The cookies a response deletes (an empty value with Max-Age=0). */
function deleted(res: Response): string[] {
  return res.headers
    .getSetCookie()
    .filter((l) => /Max-Age=0/i.test(l))
    .map((l) => l.slice(0, l.indexOf("=")))
    .sort();
}

/** `NextResponse.next()` carries this header. A refusal does not. */
function passed(res: Response): boolean {
  return res.headers.get("x-middleware-next") === "1";
}

beforeEach(() => {
  posture.session = null;
  posture.authCalls = 0;
});

describe("proxy — the admin-consent return (EM-T3c)", () => {
  it("passes a signed-out GET to the public page /oauth/approved", async () => {
    const res = await proxy(request("/oauth/approved"));
    expect(passed(res)).toBe(true);
    expect(res.status).toBe(200);
  });

  it("passes a signed-out GET to the Microsoft mail callback, with its query", async () => {
    const res = await proxy(
      request("/api/email/oauth/microsoft/callback?admin_consent=True&tenant=t"),
    );
    expect(passed(res)).toBe(true);
    expect(posture.authCalls).toBe(0);
  });

  it("still answers 401 for the authorize leg and the accounts API", async () => {
    for (const path of [
      "/api/email/oauth/microsoft/authorize",
      "/api/email/accounts",
    ]) {
      const res = await proxy(request(path));
      expect(res.status, path).toBe(401);
      expect(passed(res), path).toBe(false);
    }
  });

  it("matches the exact path only, never a prefix or a sibling", async () => {
    for (const path of [
      "/api/email/oauth/microsoft/callback/x",
      "/api/email/oauth/microsoft/callbackx",
      "/api/email/oauth/gmail/callback",
      "/api/email/oauth/microsoft/app",
    ]) {
      const res = await proxy(request(path));
      expect(res.status, path).toBe(401);
    }
  });

  it("passes a signed-out GET to the update probe, and nothing under it", async () => {
    // navigation_shell.md §7.3: the sign-in page must be able to say
    // "Metorite is updating" too. Exact path only.
    const res = await proxy(request("/api/health"));
    expect(passed(res)).toBe(true);
    expect(posture.authCalls).toBe(0);
    for (const path of ["/api/health/x", "/api/healthz", "/api/health-admin"]) {
      expect((await proxy(request(path))).status, path).toBe(401);
    }
  });

  it("passes the app icons and the manifest signed out, and nothing beside them", async () => {
    // The sign-in page shows the icons to a person with no session, and a
    // browser fetches the manifest with no cookie.
    for (const path of [
      "/favicon.ico",
      "/icon.svg",
      "/apple-icon.png",
      "/manifest.webmanifest",
      "/icon-192.png",
      "/icon-512.png",
      "/icon-maskable-512.png",
      "/favicon-needs.png",
      "/favicon-reply.png",
      "/favicon-needs.svg",
      "/favicon-reply.svg",
      "/onboarding/aroh.webp",
      "/onboarding/metorite.webp",
      // AROH-10f (task 6050): the photographs of the Aroh onboarding frame.
      "/onboarding/aroh/sky.webp",
      "/onboarding/aroh/meadow.webp",
      "/onboarding/aroh/aura.webp",
      "/onboarding/aroh/night.webp",
    ]) {
      const res = await proxy(request(path));
      expect(passed(res), path).toBe(true);
    }
    for (const path of ["/icon.svg/x", "/icon-1024.png", "/public/icon-192.png", "/onboarding/", "/onboarding/x.webp", "/onboarding/aroh", "/onboarding/aroh/", "/onboarding/aroh/x.webp", "/onboarding/aroh/sky.webp/x"]) {
      expect(passed(await proxy(request(path))), path).toBe(false);
    }
  });

  it("passes the worker and the address of the share sheet, and nothing beside them (TC-L7)", async () => {
    // A redirect of a POST to /signin would send the chat file there.
    for (const path of ["/share-worker.js", "/team-chats/share"]) {
      const res = await proxy(request(path));
      expect(passed(res), path).toBe(true);
      expect(res.headers.get("location"), path).toBeNull();
    }
    for (const path of ["/team-chats", "/team-chats/share/x", "/team-chats/shared", "/share-worker"]) {
      expect(passed(await proxy(request(path))), path).toBe(false);
    }
  });

  it("passes a signed-out update fetch of the service worker, and no neighbour (WS-66 PN-1)", async () => {
    // A browser checks /sw.js for an update with no cookie. A redirect to
    // /signin would fail the update, so the script must pass signed out.
    const res = await proxy(request("/sw.js"));
    expect(passed(res)).toBe(true);
    expect(res.headers.get("location")).toBeNull();
    expect(posture.authCalls).toBe(0);
    for (const path of ["/sw.js/x", "/sw.json", "/sw", "/public/sw.js", "/api/sw.js"]) {
      expect(passed(await proxy(request(path))), path).toBe(false);
    }
  });

  it("does not open a subpath of the public page", async () => {
    const res = await proxy(request("/oauth/approved/x"));
    expect(res.status).toBe(307);
    expect(res.headers.get("location")).toContain("/signin");
  });

  it("passes a signed-out GET to the MCP CIMD document, and no neighbour (IN-8a)", async () => {
    expect(passed(await proxy(request("/oauth/mcp-client.json")))).toBe(true);
    for (const path of [
      "/oauth/mcp-client.json/x",
      "/oauth/mcp-client",
      "/oauth/other.json",
      "/api/integrations/mcp/oauth/callback",
    ]) {
      expect(passed(await proxy(request(path))), path).toBe(false);
    }
  });
});

describe("proxy — the account switcher's slots end with the session (MT-1k A2, rule 4)", () => {
  const SLOTS = { "__Host-mt-acct-0": "a", "__Host-mt-acct-2": "b", "mt-acct-1": "c", other: "keep" };

  it("deletes every slot when no session is live, on a public page too", async () => {
    // The sign-in page is where a plain signOut() lands, so the sweep must run
    // before the public-page early return.
    for (const path of ["/signin", "/projects", "/api/tasks"]) {
      const res = await proxy(request(path, SLOTS));
      expect(deleted(res)).toEqual(["__Host-mt-acct-0", "__Host-mt-acct-2", "mt-acct-1"]);
    }
  });

  it("keeps the slots while a session is live, on every step of Add another account", async () => {
    // The stashed account A stays in the jar until the callback replaces it.
    posture.session = { user: { email: "a@one.test" } };
    for (const path of ["/projects", "/signin", "/api/auth/signin/google", "/api/auth/callback/google", "/signin/code"]) {
      expect(deleted(await proxy(request(path, SLOTS)))).toEqual([]);
    }
  });

  it("asks for no session when the browser holds no slot", async () => {
    await proxy(request("/signin", { other: "x" }));
    expect(posture.authCalls).toBe(0);
  });
});

describe("proxy — a signed-out link keeps its query (MT-1k, org-aware links)", () => {
  // R7 fence `proxy-callback-keeps-query`. An org-aware link carries `?org=`
  // and a record id in its query. A callback of the path alone signed the
  // member in and then opened the wrong page.
  it("sends the path AND the query to /signin as the callbackUrl", async () => {
    const link = "/projects?task=t1&org=3f2a6c1e-9b7d-4e2a-8c1f-0a1b2c3d4e5f";
    const res = await proxy(request(link));
    expect(res.status).toBe(307);
    const location = new URL(res.headers.get("location") ?? "");
    expect(location.pathname).toBe("/signin");
    expect(location.searchParams.get("callbackUrl")).toBe(link);
  });

  it("brings the link of a WhatsApp message back to its item (WN-4)", async () => {
    const link = "/open?item=0123456789abcdef0123456789abcdef&org=3f2a6c1e-9b7d-4e2a-8c1f-0a1b2c3d4e5f";
    const location = new URL((await proxy(request(link))).headers.get("location") ?? "");
    expect(location.searchParams.get("callbackUrl")).toBe(link);
  });

  it("sends the path alone when the link has no query", async () => {
    const res = await proxy(request("/projects"));
    const location = new URL(res.headers.get("location") ?? "");
    expect(location.searchParams.get("callbackUrl")).toBe("/projects");
  });
});

describe("proxy — the connect script of a fresh box (BOX-ON-0, task 4779)", () => {
  it("passes a signed-out GET to /connect-box.sh, with no session read", async () => {
    const res = await proxy(request(BOX_SCRIPT_PATH));
    expect(BOX_SCRIPT_PATH).toBe("/connect-box.sh");
    expect(passed(res)).toBe(true);
    expect(posture.authCalls).toBe(0);
  });

  // Mutation: a `startsWith("/connect")` in place of the exact path.
  it.each([
    "/connect-box",
    "/connect-box/",
    "/connect-box.sh/",
    "/connect-box.sh/x",
    "/connect-box.shx",
    "/Connect-box.sh",
    "//connect-box.sh",
    "/connect-box.sh%2F..%2Fintegrations",
    "/connect-box/box_connect.sh",
    "/connect-box.sh/../integrations",
    "/connect",
    "/connect/authorize",
    "/integrations",
    "/api/agent-access/box-tokens",
    "/api/connect-box.sh",
  ])("still stops a signed-out %s", async (path) => {
    const res = await proxy(request(path));
    expect(passed(res)).toBe(false);
    expect([307, 401]).toContain(res.status);
  });
});


describe("proxy — the machine health files (MCAP-5a, task 5122)", () => {
  it.each(MACHINE_HEALTH_PATHS)("passes a signed-out GET to %s, with no session read", async (path) => {
    const res = await proxy(request(path));
    expect(passed(res)).toBe(true);
    expect(posture.authCalls).toBe(0);
  });

  it("opens five paths and no more", () => {
    expect(MACHINE_HEALTH_PATHS).toHaveLength(5);
  });

  // Mutation: a `startsWith("/machine-health")` in place of the exact paths.
  it.each([
    "/machine-health",
    "/machine-health/",
    "/machine-health/other.py",
    "/machine-health/machine_health_report.py/",
    "/machine-health/machine_health_report.pyx",
    "/machine-health/../integrations",
    "/machine-health/%2e%2e/integrations",
    "/machine-health/machine_health_report.py/x",
    "/Machine-Health/machine_health_report.py",
  ])("still stops a signed-out %s", async (path) => {
    const res = await proxy(request(path));
    expect(passed(res)).toBe(false);
    expect([307, 401]).toContain(res.status);
  });
});

describe("proxy — the installer of the Foreman (FORGE-8b, task 6829)", () => {
  beforeEach(() => vi.stubEnv("FORGE_INSTALL_ENABLED", "true"));
  afterEach(() => vi.unstubAllEnvs());

  /** What a caller gets: the answer of the proxy, or the baked file when it passes. */
  const answer = async (path: string, brand: "metorite" | "aroh") => {
    const res = await proxy(request(path));
    return passed(res) ? foremanInstallResponse(path.slice("/foreman/".length), brandFor(brand)) : res;
  };

  // Mutation: drop the check in `gate`, or read the variable one time at import.
  it.each(FOREMAN_INSTALL_PATHS)("answers 404 on %s until FORGE_INSTALL_ENABLED is true, at each request", async (path) => {
    for (const off of [undefined, "", "false", "1", "TRUE"]) {
      vi.stubEnv("FORGE_INSTALL_ENABLED", off);
      for (const session of [null, { user: { email: "a@example.test" } }]) {
        posture.session = session;
        const res = await answer(path, "metorite");
        expect(res.status, `${off}`).toBe(404);
        expect(await res.text()).toBe("Not found.\n");
      }
    }
    vi.stubEnv("FORGE_INSTALL_ENABLED", "true");
    expect((await answer(path, "metorite")).status).toBe(200);
    vi.stubEnv("FORGE_INSTALL_ENABLED", undefined);
    expect((await answer(path, "metorite")).status).toBe(404);
  });

  it.each(FOREMAN_INSTALL_PATHS)("answers 404 on %s for Aroh, with the flag on and off", async (path) => {
    expect((await answer(path, "aroh")).status).toBe(404);
    vi.stubEnv("FORGE_INSTALL_ENABLED", undefined);
    expect((await answer(path, "aroh")).status).toBe(404);
  });

  // Next decodes a path before it picks a route. Mutation: compare the raw path.
  it.each(["/foreman/install%2Esh", "/%66oreman/bundle.json", "/foreman%2Finstall.ps1", "/foreman/%zz", "/foreman"])(
    "answers 404 with the flag off on %s, also for a member",
    async (path) => {
      vi.stubEnv("FORGE_INSTALL_ENABLED", undefined);
      posture.session = { user: { email: "a@example.test" } };
      expect((await proxy(request(path))).status).toBe(404);
    },
  );

  it("changes no other path while the flag is off", async () => {
    vi.stubEnv("FORGE_INSTALL_ENABLED", undefined);
    expect(passed(await proxy(request("/connect-box.sh")))).toBe(true);
    expect((await proxy(request("/foremanx"))).status).toBe(307);
  });

  it("opens three paths and no more", () => {
    expect(FOREMAN_INSTALL_PATHS).toEqual(["/foreman/install.sh", "/foreman/install.ps1", "/foreman/bundle.json"]);
  });

  it.each(FOREMAN_INSTALL_PATHS)("passes a signed-out GET to %s, with no session read", async (path) => {
    const res = await proxy(request(path));
    expect(passed(res)).toBe(true);
    expect(posture.authCalls).toBe(0);
  });

  // Mutation: a `startsWith("/foreman")` in place of the exact paths.
  it.each([
    "/foreman",
    "/foreman/",
    "/foreman/sync",
    "/foreman/map",
    "/foreman/other.sh",
    "/foreman/install.sh/",
    "/foreman/install.shx",
    "/foreman/install.sh/x",
    "/foreman/../integrations",
    "/foreman/%2e%2e/integrations",
    "/Foreman/install.sh",
    "/api/foreman/install.sh",
  ])("still stops a signed-out %s", async (path) => {
    const res = await proxy(request(path));
    expect(passed(res)).toBe(false);
    expect([307, 401]).toContain(res.status);
  });
});
