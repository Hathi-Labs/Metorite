import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
// The pure rules of the box UI (WS-55 EA-19d). No DOM: the runner is node.
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  BOX_OFF_MESSAGE,
  DAY_MS,
  EMPTY_BOX_FORM,
  NEW_ADDRESS_HINT,
  NEW_ADDRESS_HINT_OTHER,
  BOX_GONE,
  BOX_SIGNED_OUT,
  BOX_UNREACHABLE,
  probeBoxTokens,
  boxBody,
  boxConnectCommand,
  boxMcpUrl,
  boxScopeRows,
  boxSteps,
  buildBoxCommand,
  daysProblem,
  expiryView,
  formProblem,
  isBox,
  lastUsedLabel,
  mintBoxToken,
  nameProblem,
  newAddress,
  revokeAllBoxTokens,
  showRevokeAll,
  revokedText,
  rotateBoxToken,
  toggleBoxScope,
  RUNNER_SCOPE,
  buildMachineCommands,
  machineHealthCommand,
  machineLabel,
  setRunner,
  probeMachineReporter,
  runnerAvailable,
} from "./box";
import { brandFor } from "@/lib/brand";

const NOW = Date.parse("2026-11-07T12:00:00Z");
const inDays = (d: number) => new Date(NOW + d * DAY_MS - 1000).toISOString();

afterEach(() => vi.unstubAllGlobals());

describe("the scope switches", () => {
  it("come from the consent copy, with no offline_access", () => {
    expect(boxScopeRows().map((r) => r.scope)).toEqual(["projects:read", "projects:write", "context:read"]);
    expect(boxScopeRows()[0].label).toBe("Read your projects and tasks");
  });

  it("start on projects read and write", () => {
    expect(EMPTY_BOX_FORM.scopes).toEqual(["projects:read", "projects:write"]);
    expect(EMPTY_BOX_FORM.days).toBe(90);
    expect(EMPTY_BOX_FORM.includePersonal).toBe(false);
  });

  it("turn read off and the others go, turn another on and read comes on", () => {
    expect(toggleBoxScope(["projects:read", "projects:write"], "projects:read")).toEqual([]);
    expect(toggleBoxScope([], "context:read")).toEqual(["projects:read", "context:read"]);
  });
});

describe("the form rules", () => {
  it("wants a name of 1 to 100 characters", () => {
    expect(nameProblem("")).not.toBeNull();
    expect(nameProblem("   ")).not.toBeNull();
    expect(nameProblem("a")).toBeNull();
    expect(nameProblem("a".repeat(100))).toBeNull();
    expect(nameProblem("a".repeat(101))).not.toBeNull();
  });

  it("wants days from 1 to 365", () => {
    for (const bad of [0, 366, 1.5, NaN]) expect(daysProblem(bad)).not.toBeNull();
    for (const good of [1, 90, 365]) expect(daysProblem(good)).toBeNull();
  });

  it("refuses a form with no read scope", () => {
    expect(formProblem({ ...EMPTY_BOX_FORM, name: "box", scopes: [] })).toBe("Choose a scope.");
    expect(formProblem({ ...EMPTY_BOX_FORM, name: "box" })).toBeNull();
  });

  it("sends only the fields of the act", () => {
    expect(boxBody({ ...EMPTY_BOX_FORM, name: "  home  " })).toEqual({
      name: "home",
      scopes: ["projects:read", "projects:write"],
      days: 90,
      include_personal: false,
    });
  });
});

describe("the row", () => {
  it("knows a box and names its last-use label", () => {
    expect(isBox({ credential: "box" })).toBe(true);
    expect(isBox({ credential: "oauth" })).toBe(false);
    expect(isBox({})).toBe(false);
    expect(lastUsedLabel({ credential: "box" })).toBe("Last used");
    expect(lastUsedLabel({ credential: "oauth" })).toBe("Last token refresh");
    expect(lastUsedLabel({})).toBe("Last token refresh");
  });

  it("colours the expiry: quiet, amber from 14 days, red from 3", () => {
    expect(expiryView(inDays(60), NOW)).toEqual({ color: null, text: "Expires in 60 days" });
    expect(expiryView(inDays(15), NOW).color).toBeNull();
    expect(expiryView(inDays(14), NOW)).toEqual({ color: "amber", text: "Expires in 14 days" });
    expect(expiryView(inDays(4), NOW).color).toBe("amber");
    expect(expiryView(inDays(3), NOW)).toEqual({ color: "red", text: "Expires in 3 days" });
    expect(expiryView(inDays(1), NOW)).toEqual({ color: "red", text: "Expires in 1 day" });
    expect(expiryView(new Date(NOW - 1).toISOString(), NOW)).toEqual({ color: "red", text: "Expired" });
    expect(expiryView("nonsense", NOW).text).toBe("");
  });

  it("marks a new address within 24 hours, for a box only", () => {
    const at = (ms: number) => new Date(NOW - ms).toISOString();
    const row = { credential: "box", last_seen_addr: "203.0.113.7", addr_changed_at: at(3600_000) };
    expect(newAddress(row, NOW)).toEqual({ addr: "203.0.113.7", hint: NEW_ADDRESS_HINT });
    expect(newAddress({ ...row, addr_changed_at: at(DAY_MS + 1000) }, NOW)).toBeNull();
    expect(newAddress({ ...row, addr_changed_at: null }, NOW)).toBeNull();
    expect(newAddress({ ...row, credential: "oauth" }, NOW)).toBeNull();
  });

  it("shows revoke all to an admin when the org holds a box", () => {
    expect(showRevokeAll(true, [{ credential: "box" } as never])).toBe(true);
    expect(showRevokeAll(false, [{ credential: "box" } as never])).toBe(false);
    expect(showRevokeAll(true, [{ credential: "oauth" } as never])).toBe(false);
    expect(showRevokeAll(true, null)).toBe(false);
  });

  it("says the revoke-all count", () => {
    expect(revokedText(0)).toBe("No box tokens to revoke");
    expect(revokedText(1)).toBe("1 box token revoked");
    expect(revokedText(4)).toBe("4 box tokens revoked");
  });
});

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const ISSUED = {
  token: "mbt_" + "A".repeat(43),
  connection_id: "c1",
  name: "home",
  scopes: ["projects:read"],
  expires_at: "2027-02-05T00:00:00Z",
};

describe("the requests", () => {
  it("mints with check first and the ticket second", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(reply(200, { ticket: "T1" }))
      .mockResolvedValueOnce(reply(200, ISSUED));
    vi.stubGlobal("fetch", fetchMock);
    const out = await mintBoxToken({ ...EMPTY_BOX_FORM, name: "home" });
    expect(out).toEqual({ ok: true, value: ISSUED });
    const [first, second] = fetchMock.mock.calls;
    expect(first[0]).toBe("/api/agent-access/box-tokens/check");
    expect(second[0]).toBe("/api/agent-access/box-tokens");
    expect(JSON.parse(second[1].body).ticket).toBe("T1");
    expect(JSON.parse(first[1].body).ticket).toBeUndefined();
    for (const [url] of fetchMock.mock.calls) expect(String(url)).not.toContain("mbt_");
  });

  it("answers off on a 404 of the check, and does not mint", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply(404, { error: "not_found" }));
    vi.stubGlobal("fetch", fetchMock);
    const out = await mintBoxToken({ ...EMPTY_BOX_FORM, name: "home" });
    expect(out).toEqual({ ok: false, off: true, message: BOX_OFF_MESSAGE });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("answers off on a 404 of the mint", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(reply(200, { ticket: "T" })).mockResolvedValueOnce(reply(404, {})),
    );
    expect(await mintBoxToken({ ...EMPTY_BOX_FORM, name: "home" })).toMatchObject({ ok: false, off: true });
  });

  it("gives the words of another refusal, and survives a network error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(reply(422, { detail: { error: "no_scope", error_description: "Choose one scope or more." } })),
    );
    expect(await mintBoxToken({ ...EMPTY_BOX_FORM, name: "home" })).toEqual({
      ok: false,
      off: false,
      message: "Choose one scope or more.",
    });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    expect(await mintBoxToken({ ...EMPTY_BOX_FORM, name: "home" })).toMatchObject({ ok: false, off: false });
  });

  it("rotates with check, then the rotate route, with days and now", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(reply(200, { ticket: "T2", connection_id: "c1" }))
      .mockResolvedValueOnce(reply(200, ISSUED));
    vi.stubGlobal("fetch", fetchMock);
    const out = await rotateBoxToken("c1", { now: true });
    expect(out.ok).toBe(true);
    const [first, second] = fetchMock.mock.calls;
    expect(JSON.parse(first[1].body)).toEqual({ days: 90, now: true, connection_id: "c1" });
    expect(second[0]).toBe("/api/agent-access/box-tokens/c1/rotate");
    expect(JSON.parse(second[1].body)).toEqual({ days: 90, now: true, ticket: "T2" });
  });

  it("revokes all and reads the count, and a 403 is a refusal", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(200, { revoked: 3 })));
    expect(await revokeAllBoxTokens()).toEqual({ ok: true, value: 3 });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(403, { error: "forbidden" })));
    expect(await revokeAllBoxTokens()).toMatchObject({ ok: false });
  });
});

describe("failure copy explains", () => {
  const form = { ...EMPTY_BOX_FORM, name: "home" };

  it("turns the BFF codes into a sentence that says what to do", async () => {
    for (const code of ["unavailable", "bad_gateway"]) {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(502, { error: code })));
      expect(await mintBoxToken(form)).toEqual({ ok: false, off: false, message: BOX_UNREACHABLE });
    }
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(401, { error: "unauthenticated" })));
    expect(await rotateBoxToken("c1", { now: false })).toEqual({ ok: false, off: false, message: BOX_SIGNED_OUT });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(502, { error: "unavailable" })));
    expect(await revokeAllBoxTokens()).toEqual({ ok: false, off: false, message: BOX_UNREACHABLE });
    expect(BOX_UNREACHABLE).not.toMatch(/unavailable|bad_gateway/);
  });

  it("says a network error in words too", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    expect(await rotateBoxToken("c1", { now: false })).toMatchObject({ message: BOX_UNREACHABLE });
  });

  it("reads a 404 of a rotate as a gone row, not as the flag off", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(404, { detail: "No such agent connection." })));
    expect(await rotateBoxToken("c1", { now: false })).toEqual({ ok: false, off: false, message: BOX_GONE });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(reply(200, { ticket: "T" })).mockResolvedValueOnce(reply(404, {})),
    );
    expect(await rotateBoxToken("c1", { now: false })).toMatchObject({ off: false, message: BOX_GONE });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(404, {})));
    expect(await revokeAllBoxTokens()).toMatchObject({ off: false, message: BOX_GONE });
  });

  it("names the hint of another member's row without Rotate now", () => {
    const row = { credential: "box", last_seen_addr: "1.2.3.4", addr_changed_at: new Date(NOW - 1000).toISOString() };
    expect(newAddress(row, NOW, false)?.hint).toBe(NEW_ADDRESS_HINT_OTHER);
    expect(NEW_ADDRESS_HINT_OTHER).not.toContain("Rotate now");
  });
});

describe("the flag probe", () => {
  it("posts an empty check once, and hides on a 404 only", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply(404, {}));
    vi.stubGlobal("fetch", fetchMock);
    expect(await probeBoxTokens()).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/agent-access/box-tokens/check");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({});
  });

  it("shows on a 422, on another status and on a network error", async () => {
    for (const status of [422, 401, 500, 502]) {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(status, {})));
      expect(await probeBoxTokens()).toBe(true);
    }
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    expect(await probeBoxTokens()).toBe(true);
  });
});

// ── BOX-ON-0 (task 4779) ──────────────────────────────────────────────────

describe("the connect command", () => {
  it("takes the host of the brand, and --replace for a rotation", () => {
    expect(boxConnectCommand("app.metorite.com")).toBe(
      "bash <(curl -fsSL https://app.metorite.com/connect-box.sh)",
    );
    expect(boxConnectCommand("app.metorite.com", true)).toBe(
      "bash <(curl -fsSL https://app.metorite.com/connect-box.sh) --replace",
    );
  });

  it("holds no pipe into the shell, so the hidden prompt reads the terminal", () => {
    expect(boxConnectCommand("app.metorite.com", true)).not.toContain("|");
  });

  it("exists for each brand with an app host and an MCP host, from that brand", () => {
    const aroh = brandFor("aroh");
    expect(buildBoxCommand(false, brandFor("metorite"))).toBe("bash <(curl -fsSL https://app.metorite.com/connect-box.sh)");
    expect(boxMcpUrl(brandFor("metorite"))).toBe("https://mcp.metorite.com/mcp");
    expect(buildBoxCommand(false, aroh)).toBe("bash <(curl -fsSL https://app.aroh.si/connect-box.sh)");
    expect(buildBoxCommand(true, aroh)).toBe("bash <(curl -fsSL https://app.aroh.si/connect-box.sh) --replace");
    expect(boxMcpUrl(aroh)).toBe("https://mcp.aroh.si/mcp");
    // The address comes from the brand it gets, not from the build.
    expect(boxMcpUrl({ ...aroh, mcp_host: "mcp.aroh.example" })).toBe("https://mcp.aroh.example/mcp");
  });

  it("gives no command to a brand with no app host or no MCP host", () => {
    const aroh = brandFor("aroh");
    expect(boxMcpUrl({ ...aroh, app_host: "" })).toBeNull();
    expect(boxMcpUrl({ ...aroh, mcp_host: "" })).toBeNull();
    expect(buildBoxCommand(false, { ...aroh, mcp_host: "" })).toBeNull();
    expect(boxMcpUrl({ ...brandFor("metorite"), app_host: "" })).toBeNull();
    expect(boxMcpUrl({ ...brandFor("metorite"), mcp_host: "" })).toBeNull();
  });

  it("keeps the other four steps when there is no command", () => {
    const steps = boxSteps(null);
    expect(steps.map((s) => s.id)).toEqual(["sign-in", "tools", "connect", "paste", "check"]);
    expect(steps[2].commands).toEqual([]);
    expect(steps[2].note).toContain("no connect command yet");
  });
});


// ── MCAP-5a: the machine reporter ──────────────────────────────────────────

const METORITE = brandFor("metorite");
const RTOKEN = "mbt_" + "R".repeat(43);
const RINPUT = {
  mcpUrl: "https://mcp.metorite.com/mcp",
  token: RTOKEN,
  label: "build-1",
  sourceBase: "https://app.metorite.com/machine-health",
};

describe("the runner choice", () => {
  it("is off by default", () => {
    expect(EMPTY_BOX_FORM.runner).toBe(false);
  });

  it("sends box:runner and nothing else, whatever the other state holds", () => {
    const form = { ...EMPTY_BOX_FORM, name: "m", scopes: ["projects:read", "projects:write"], includePersonal: true };
    expect(boxBody({ ...form, runner: true }).scopes).toEqual([RUNNER_SCOPE]);
    expect(boxBody({ ...form, runner: true }).include_personal).toBe(false);
    expect(boxBody(form).scopes).toEqual(["projects:read", "projects:write"]);
  });

  it("clears the other scopes when on, and restores the start when off", () => {
    const on = setRunner({ ...EMPTY_BOX_FORM, includePersonal: true }, true);
    expect(on).toMatchObject({ runner: true, scopes: [], includePersonal: false });
    expect(formProblem({ ...on, name: "m" })).toBeNull();
    expect(setRunner(on, false)).toMatchObject({ runner: false, scopes: ["projects:read", "projects:write"] });
  });

  it("puts back what the member had chosen before the switch went on", () => {
    const mine = { ...EMPTY_BOX_FORM, scopes: ["projects:read"], includePersonal: true };
    const off = setRunner(setRunner(mine, true), false);
    expect(off).toMatchObject({ runner: false, scopes: ["projects:read"], includePersonal: true });
  });

  it("is offered only with the flag on and an MCP address for the brand", () => {
    expect(runnerAvailable(true, brandFor("metorite"))).toBe(true);
    expect(runnerAvailable(false, brandFor("metorite"))).toBe(false);
    expect(runnerAvailable(true, brandFor("aroh"))).toBe(true);
    expect(runnerAvailable(false, brandFor("aroh"))).toBe(false);
    expect(runnerAvailable(true, { ...brandFor("aroh"), mcp_host: "" })).toBe(false);
  });

  it("reads the flag from the machines route: 200 on, 404 and others off", async () => {
    const f = (status: number) => vi.fn().mockResolvedValue(new Response("{}", { status }));
    expect(await probeMachineReporter(f(200))).toBe(true);
    expect(await probeMachineReporter(f(404))).toBe(false);
    expect(await probeMachineReporter(f(502))).toBe(false);
    expect(await probeMachineReporter(vi.fn().mockRejectedValue(new Error("down")))).toBe(false);
    const g = f(200);
    await probeMachineReporter(g);
    expect(g.mock.calls[0][0]).toBe("/api/agent-machines");
  });

  it("mints with scopes exactly [box:runner]", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ ticket: "T" }), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ token: RTOKEN, connection_id: "c", name: "m", scopes: [RUNNER_SCOPE], expires_at: "x" }), {
          status: 200,
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    await mintBoxToken(setRunner({ ...EMPTY_BOX_FORM, name: "m" }, true));
    for (const call of fetchMock.mock.calls) expect(JSON.parse(call[1].body).scopes).toEqual([RUNNER_SCOPE]);
  });
});

describe("the machine command", () => {
  it("cleans the label of every shell character", () => {
    expect(machineLabel("x'; rm -rf ~ #$(id)`id`")).toBe("x rm -rf idid");
    expect(machineLabel("$()")).toBe("this-machine");
    expect(machineLabel("VJ PC")).toBe("VJ PC");
  });

  it("makes the Linux command: umask 077, env file, script, timer, one report", () => {
    const c = machineHealthCommand("linux", RINPUT, METORITE)!;
    expect(c.indexOf("umask 077")).toBeLessThan(c.indexOf("machine-health.env"));
    expect(c).toContain("METORITE_MCP_URL=https://mcp.metorite.com/mcp");
    expect(c).toContain("METORITE_BOX_TOKEN=" + RTOKEN);
    expect(c).toContain("MACHINE_LABEL=build-1");
    expect(c).toContain("<<'METORITE_ENV'");
    expect(c).toContain("machine_health_report.py");
    expect(c).toContain("loginctl enable-linger");
    expect(c.indexOf("enable-linger")).toBeLessThan(c.indexOf("systemctl --user enable --now"));
    expect(c).toContain("systemctl --user enable --now metorite-machine-health.timer");
    expect(c.trimEnd().split("\n").slice(-2)[0]).toContain('python3 "$b/machine_health_report.py"');
    // The token is in the here-document only, never in an argument.
    expect(c.split(RTOKEN).length - 1).toBe(1);
  });

  it("makes the macOS and Windows commands", () => {
    const mac = machineHealthCommand("macos", RINPUT, METORITE)!;
    expect(mac).toContain("com.metorite.machine-health.plist");
    expect(mac).toContain("launchctl load");
    expect(mac.indexOf("launchctl unload")).toBeLessThan(mac.indexOf("launchctl load"));
    expect(mac).toMatch(/launchctl unload [^\n]*\|\| true/);
    expect(mac).not.toContain("systemctl");
    const win = machineHealthCommand("windows", RINPUT, METORITE)!;
    expect(win.indexOf("icacls")).toBeLessThan(win.indexOf("WriteAllText"));
    expect(win).toContain("metorite-machine-health.xml");
    expect(win).toContain("Register-ScheduledTask");
    expect(win.split(RTOKEN).length - 1).toBe(1);
  });

  // The command of main, before task 6277. A Metorite build stays byte-equal.
  const METORITE_COMMANDS: Record<"linux" | "macos" | "windows", string> = {
    "linux": "(\nset -e; umask 077\ne=\"$HOME/.config/metorite\"; b=\"$HOME/.local/lib/metorite\"\nmkdir -p \"$e\" \"$b\"\ncat > \"$e/machine-health.env\" <<'METORITE_ENV'\nMETORITE_MCP_URL=https://mcp.metorite.com/mcp\nMETORITE_BOX_TOKEN=mbt_RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR\nMACHINE_LABEL=build-1\nMETORITE_ENV\ncurl -fsSL https://app.metorite.com/machine-health/machine_health_report.py -o \"$b/machine_health_report.py\"\nu=\"$HOME/.config/systemd/user\"; mkdir -p \"$u\"\ncurl -fsSL https://app.metorite.com/machine-health/metorite-machine-health.service -o \"$u/metorite-machine-health.service\"\ncurl -fsSL https://app.metorite.com/machine-health/metorite-machine-health.timer -o \"$u/metorite-machine-health.timer\"\nsystemctl --user daemon-reload\nloginctl enable-linger \"$USER\" 2>/dev/null || echo \"Run: sudo loginctl enable-linger $USER, so the reporter runs after you log out.\"\nsystemctl --user enable --now metorite-machine-health.timer\npython3 \"$b/machine_health_report.py\"\n)",
    "macos": "(\nset -e; umask 077\ne=\"$HOME/.config/metorite\"; b=\"$HOME/.local/lib/metorite\"\nmkdir -p \"$e\" \"$b\"\ncat > \"$e/machine-health.env\" <<'METORITE_ENV'\nMETORITE_MCP_URL=https://mcp.metorite.com/mcp\nMETORITE_BOX_TOKEN=mbt_RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR\nMACHINE_LABEL=build-1\nMETORITE_ENV\ncurl -fsSL https://app.metorite.com/machine-health/machine_health_report.py -o \"$b/machine_health_report.py\"\nPIP_USER=1 /usr/bin/python3 -m pip install psutil\nmkdir -p \"$HOME/Library/Logs/Metorite\" \"$HOME/Library/LaunchAgents\"\ncurl -fsSL https://app.metorite.com/machine-health/com.metorite.machine-health.plist | sed \"s#METORITE_HOME#$HOME#g\" > \"$HOME/Library/LaunchAgents/com.metorite.machine-health.plist\"\nlaunchctl unload \"$HOME/Library/LaunchAgents/com.metorite.machine-health.plist\" 2>/dev/null || true\nlaunchctl load \"$HOME/Library/LaunchAgents/com.metorite.machine-health.plist\"\n/usr/bin/python3 \"$b/machine_health_report.py\"\n)",
    "windows": "$d=\"$env:APPDATA\\Metorite\"; $l=\"$env:LOCALAPPDATA\\Metorite\"\nNew-Item -ItemType Directory -Force $d,$l | Out-Null\nicacls $d /inheritance:r /grant:r \"${env:USERDOMAIN}\\${env:USERNAME}:(OI)(CI)F\" | Out-Null\n[IO.File]::WriteAllText(\"$d\\machine-health.env\", ('METORITE_MCP_URL=https://mcp.metorite.com/mcp','METORITE_BOX_TOKEN=mbt_RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRR','MACHINE_LABEL=build-1') -join \"`n\", (New-Object Text.UTF8Encoding $false))\n$env:PIP_USER=1; py -3 -m pip install psutil\nInvoke-WebRequest https://app.metorite.com/machine-health/machine_health_report.py -OutFile \"$l\\machine_health_report.py\"\n$x=(Invoke-WebRequest https://app.metorite.com/machine-health/metorite-machine-health.xml).Content.Replace('METORITE_CURRENT_USER',\"$env:USERDOMAIN\\$env:USERNAME\")\nRegister-ScheduledTask -TaskName \"Metorite machine health\" -Xml $x -Force\npy -3 \"$l\\machine_health_report.py\""
  };

  it("keeps the Metorite command byte-equal for every OS", () => {
    for (const os of ["linux", "macos", "windows"] as const) {
      expect(machineHealthCommand(os, RINPUT, METORITE)).toBe(METORITE_COMMANDS[os]);
      expect(machineHealthCommand(os, RINPUT, METORITE)).toBe(METORITE_COMMANDS[os]);
    }
  });

  describe("under the Aroh brand (AROH-11, task 6277)", () => {
    const AINPUT = { ...RINPUT, mcpUrl: "https://mcp.aroh.si/mcp", sourceBase: "https://app.aroh.si/machine-health" };
    const aroh = brandFor("aroh");
    const sedOf = (c: string) => /sed '([^']*)'/.exec(c)![1];
    // What stays Metorite on both brands: the env folder that
    // machine_health_report.py reads, and the names of the served files.
    const KEPT = [
      /\.config\/metorite/g,
      /\$env:APPDATA\\Metorite/g,
      /\/metorite-machine-health\.(service|timer|xml)/g,
      /\/com\.metorite\.machine-health\.plist/g,
    ];
    const visible = (c: string) => {
      let t = c.replace(/sed '[^']*'/g, "sed ''").replace(".Replace('Metorite','Aroh')", "");
      for (const k of KEPT) t = t.replace(k, "");
      return t;
    };

    it("names Aroh, and not Metorite, in every folder, file, label and task name", () => {
      for (const os of ["linux", "macos", "windows"] as const) {
        const c = machineHealthCommand(os, AINPUT, aroh)!;
        expect(visible(c)).not.toMatch(/metorite/);
        expect(visible(c)).not.toMatch(/Metorite/);
        expect(c).toContain("METORITE_MCP_URL=https://mcp.aroh.si/mcp");
        expect(c).toContain("METORITE_BOX_TOKEN=" + RTOKEN);
      }
      const linux = machineHealthCommand("linux", AINPUT, aroh)!;
      expect(linux).toContain('b="$HOME/.local/lib/aroh"');
      expect(linux).toContain("<<'AROH_ENV'");
      expect(linux).toContain('> "$u/aroh-machine-health.service"');
      expect(linux).toContain("systemctl --user enable --now aroh-machine-health.timer");
      const mac = machineHealthCommand("macos", AINPUT, aroh)!;
      expect(mac).toContain("com.aroh.machine-health.plist");
      expect(mac).toContain('"$HOME/Library/Logs/Aroh"');
      expect(mac).toContain("s#METORITE_HOME#$HOME#g");
      const win = machineHealthCommand("windows", AINPUT, aroh)!;
      expect(win).toContain('$l="$env:LOCALAPPDATA\\Aroh"');
      expect(win).toContain('-TaskName "Aroh machine health"');
      expect(win).toContain(".Replace('Metorite','Aroh').Replace('METORITE_CURRENT_USER'");
    });

    it("rewrites the real served files with the real sed and leaves the env keys alone", () => {
      const dir = resolve(__dirname, "../../../../../../scripts/machine_health");
      const run = (expr: string, file: string) =>
        execFileSync("sed", [expr], { input: readFileSync(resolve(dir, file), "utf-8") }).toString();
      const expr = sedOf(machineHealthCommand("linux", AINPUT, aroh)!);
      const service = run(expr, "metorite-machine-health.service");
      expect(service).toContain("Description=Aroh machine health report");
      expect(service).toContain("%h/.local/lib/aroh/machine_health_report.py");
      expect(service).toContain("aroh-machine-health.timer");
      expect(service).not.toMatch(/\.local\/lib\/metorite/);
      expect(run(expr, "metorite-machine-health.timer")).toContain("Description=Aroh machine health report");
      const plist = run(sedOf(machineHealthCommand("macos", AINPUT, aroh)!), "com.metorite.machine-health.plist");
      expect(plist).toContain("<string>com.aroh.machine-health</string>");
      expect(plist).toContain("$HOME/.local/lib/aroh/machine_health_report.py");
      expect(plist).toContain("Library/Logs/Aroh/machine-health.log");
      expect(plist).toContain("METORITE_HOME/Library/Logs/Aroh");
      const xml = readFileSync(resolve(dir, "metorite-machine-health.xml"), "utf-8").replaceAll("Metorite", "Aroh");
      expect(xml).toContain("%LOCALAPPDATA%\\Aroh\\machine_health_report.py");
      // The sed touches no upper-case name: the env keys and placeholders stay.
      const keys = "METORITE_MCP_URL=a\nMETORITE_BOX_TOKEN=b\nMETORITE_HOME METORITE_CURRENT_USER\n";
      expect(execFileSync("sed", [expr], { input: keys }).toString()).toBe(keys);
    });
  });

  it("refuses a token or an address that is not safe in a shell line", () => {
    for (const os of ["linux", "macos", "windows"] as const) {
      expect(machineHealthCommand(os, { ...RINPUT, token: "a'; id #aaaaaaaaaaaaaaaa" }, METORITE)).toBeNull();
      expect(machineHealthCommand(os, { ...RINPUT, mcpUrl: "http://x" }, METORITE)).toBeNull();
      expect(machineHealthCommand(os, { ...RINPUT, sourceBase: "https://x/$(id)" }, METORITE)).toBeNull();
    }
  });

  it("builds all three for each brand with an MCP address, and none without one", () => {
    const all = buildMachineCommands(RTOKEN, "m", brandFor("metorite"));
    expect(all && Object.values(all).every((c) => c && c.includes("https://app.metorite.com/machine-health/"))).toBe(true);
    const aroh = buildMachineCommands(RTOKEN, "m", brandFor("aroh"));
    expect(aroh && Object.values(aroh).every((c) => c && c.includes("https://app.aroh.si/machine-health/"))).toBe(true);
    expect(aroh && Object.values(aroh).every((c) => c && c.includes("https://mcp.aroh.si/mcp"))).toBe(true);
    expect(aroh && Object.values(aroh).some((c) => c && c.includes("mcp.metorite.com"))).toBe(false);
    expect(buildMachineCommands(RTOKEN, "m", { ...brandFor("aroh"), mcp_host: "" })).toBeNull();
  });
});
