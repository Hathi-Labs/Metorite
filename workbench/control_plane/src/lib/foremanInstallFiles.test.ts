// The public `/foreman/<name>` (FORGE-8b, task 6829). A member RUNS these texts.
// `tests/unit/test_foreman_install_served.py` runs the Linux one on a terminal.
// This file fences, with the mutation that turns it red:
//
// 1. No drift: the bundle holds the repo files that `npm pack` ships, byte for
//    byte. Mutation: keep a copy, or skip a file.
// 2. Both installers hold the sha256 of the served bundle. Mutation: a hash of
//    another text.
// 3. The body of each installer is in one block, and the trace is off before the
//    call. Mutation: a line outside the block.
// 4. A brand whose server is not the one of the program gets 404. Mutation: drop
//    the check of METORITE_URL.
// 5. No value of a request reaches a text. Mutation: read the Host header.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import * as route from "@/app/foreman/[name]/route";
import { brandFor, type Brand } from "@/lib/brand";

import { buildForemanInstall, readForemanSources } from "./foremanInstallBuild.mjs";
import { foremanInstallResponse, foremanInstallText } from "./foremanInstallFiles";
import { FOREMAN_INSTALL_NAMES, FOREMAN_INSTALL_TYPES } from "./foremanInstallNames";

const FOREMAN = join(process.cwd(), "..", "..", "apps", "connectors", "foreman");
const get = (name: string, request = new Request(`http://x/foreman/${name}`)) =>
  route.GET(request, { params: Promise.resolve({ name }) });
const text = async (name: string) => (await get(name)).text();
const BUILD = { ...readForemanSources(FOREMAN), appHost: "app.metorite.com" };

describe("the served files are the repo files", () => {
  it("bundles the program byte for byte, with no test and no installer", async () => {
    const { files } = JSON.parse(await text("bundle.json")) as { files: Record<string, string> };
    const names = Object.keys(files);
    for (const n of ["foreman.mjs", "package.json", "README.md", "src/setup.mjs", "src/screen/web/index.html"]) expect(names).toContain(n);
    expect(names.filter((n) => !/^(foreman\.mjs|package\.json|README\.md|src\/.+)$/.test(n))).toEqual([]);
    for (const n of names) expect(Buffer.from(files[n]).equals(readFileSync(join(FOREMAN, n))), n).toBe(true);
  });

  it.each(["install.sh", "install.ps1"])("puts the sha256 and the address of that bundle in %s", async (name) => {
    const served = await text(name);
    const sha = createHash("sha256").update(await text("bundle.json")).digest("hex");
    expect(served).toContain(`'https://app.metorite.com/foreman/bundle.json' '${sha}'`);
    expect(served).toContain("parseInt(process.versions.node)>=20?0:1");
    expect(served).not.toContain("@@");
  });

  it("answers with the type of each file, and no cache keeps it", async () => {
    for (const name of FOREMAN_INSTALL_NAMES) {
      const res = await get(name);
      expect(res.status).toBe(200);
      expect(res.headers.get("content-type")).toBe(FOREMAN_INSTALL_TYPES[name]);
      expect(res.headers.get("x-content-type-options")).toBe("nosniff");
      expect(res.headers.get("cache-control")).toBe("no-store");
    }
  });
});

describe("a download that stops early runs nothing", () => {
  it("holds the whole bash body in one function, and turns the trace off before the call", async () => {
    const lines = (await text("install.sh")).split("\n");
    expect(lines[0]).toBe("#!/usr/bin/env bash");
    expect(lines[1]).toMatch(/^# bash <\(curl --proto '=https' -fsSL https:\/\/app\.metorite\.com\/foreman\/install\.sh\)$/);
    expect(lines[2]).toBe("foreman_install_main() {");
    expect(lines.slice(-4)).toEqual(["}", "{ set +x; } 2>/dev/null", '{ foreman_install_main "$@"; }', ""]);
  });

  // PowerShell reads the whole text before it runs a line, so an open block is an error of the reader.
  it("holds the whole PowerShell body in one block", async () => {
    const lines = (await text("install.ps1")).split("\n");
    expect(lines[0]).toBe("# irm https://app.metorite.com/foreman/install.ps1 | iex");
    expect(lines[1]).toBe("& {");
    expect(lines.slice(-2)).toEqual(["}", ""]);
    const body = lines.slice(2, -2).join("\n");
    expect(body).not.toMatch(/^\s*exit\b/m); // it closes the window of the person
    expect(body.indexOf("IsInRole")).toBeGreaterThan(0);
    expect(body.indexOf("IsInRole")).toBeLessThan(body.indexOf("Get-Command"));
    expect(body.indexOf("if (-not $good)")).toBeLessThan(body.indexOf("$boot ="));
    // It downloads and runs one time only: with the checked program.
    expect(body.match(/--input-type=module -e \$boot/g)).toHaveLength(1);
    expect(body).not.toMatch(/Invoke-|\biex\b|\birm\b|Start-Process/);
  });

  it("asks no token in a shell", async () => {
    for (const name of ["install.sh", "install.ps1"]) {
      expect(await text(name), name).not.toMatch(/mbt_|Read-Host|\bread -|BOX_TOKEN/);
    }
  });
});

describe("the build stops on a bad source", () => {
  it.each([
    ["a quote in boot.mjs", { boot: "const a = 'x';" }, /no quote/],
    ["a slot that is gone", { sh: BUILD.sh.replace("@@SHA256@@", "").replace("@@SHA256@@", "") }, /SHA256/],
    ["a slot that nobody fills", { sh: `${BUILD.sh}\necho '@@NEW@@'` }, /a slot is left/],
    ["a character that is not ASCII", { ps1: `${BUILD.ps1}\nWrite-Host '\u2013'` }, /ASCII/],
    ["a host with a quote", { appHost: "app.x.com';id" }, /wrong shape/],
    ["a file name that leaves the folder", { files: { ...BUILD.files, "src/../../x": "" } }, /not plain/],
  ])("%s", (_name, change, why) => {
    expect(() => buildForemanInstall({ ...BUILD, ...change })).toThrow(why);
  });
});

describe("only the allow-list, and only a brand of this server", () => {
  it("lists the allow-list as the static params, and no dynamic params", () => {
    expect(route.generateStaticParams().map((p) => p.name)).toEqual(["install.sh", "install.ps1", "bundle.json"]);
    expect(route.dynamicParams).toBe(false);
    expect(route.dynamic).toBe("force-static");
  });

  it.each(["../install.sh", "foreman.mjs", "boot.mjs", "", "install.sh/", "__proto__", "constructor"])(
    "answers 404 for the name %j",
    (name) => {
      expect(foremanInstallText(name)).toBeNull();
      expect(foremanInstallResponse(name).status).toBe(404);
    },
  );

  it("answers 404 for Aroh, and names no product there", async () => {
    for (const name of FOREMAN_INSTALL_NAMES) {
      const res = foremanInstallResponse(name, brandFor("aroh"));
      expect(res.status).toBe(404);
      expect(await res.text()).toBe("Not found.\n");
    }
  });

  it("answers 404 for a brand with no app host or no MCP host", () => {
    const b = brandFor("metorite");
    for (const other of [{ ...b, app_host: "" }, { ...b, mcp_host: "" }] as Brand[]) {
      expect(foremanInstallText("install.sh", other)).toBeNull();
    }
  });

  it("answers the same text for a hostile request", async () => {
    for (const name of FOREMAN_INSTALL_NAMES) {
      const hostile = new Request(`https://evil.example/foreman/${name}?url=https://evil.example/x`, {
        headers: { host: "evil.example", "x-forwarded-host": "evil.example" },
      });
      const sent = await (await get(name, hostile)).text();
      expect(sent).toBe(await text(name));
      expect(sent).not.toContain("evil.example");
    }
  });
});
