// The public `/connect-box.sh` (BOX-ON-0, task 4779). A member RUNS the text
// that it serves. The behaviour of that text on a terminal is fenced in
// `tests/unit/test_box_connect_served.py`. This file fences:
//
// 1. No drift: the served script is `scripts/box_connect.sh` with the helper
//    inline. Each line of code is a line of the source, except the build slots.
//    Mutation: a build step that adds or edits a line of code.
// 2. No value of a request reaches the text. Mutation: take the host from the
//    Host header.
// 3. The host and the name come from the build brand, and another brand never
//    gets the MCP address of another. Mutation: make `boxMcpUrl` return the
//    build-wide `MCP_URL` and not `mcpUrl(b)`.
// 4. A brand build names its own brand only.
//
// The open path in `proxy.ts` is fenced in `../proxy.test.ts`.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import * as route from "@/app/connect-box.sh/route";
import { BRAND_ATTRIBUTE, brandFor, type Brand } from "@/lib/brand";

import { TARGET_SHAPES, buildConnectScript, type ConnectTarget } from "./connectBoxBuild.mjs";
import { connectBoxScript, connectBoxTarget, scriptResponse } from "./connectBoxScripts";

const ROOT = join(process.cwd(), "..", "..");
const repo = (name: string) => readFileSync(join(ROOT, "scripts", name), "utf8");
const sources = () => ({
  connectSource: repo("box_connect.sh"),
  helperSource: repo("metorite_box_headers.sh"),
});

const AROH: ConnectTarget = {
  product: "Aroh",
  key: "aroh",
  appHost: "app.aroh.example",
  mcpUrl: "https://mcp.aroh.example/mcp",
};

const served = async () => route.GET().text();
/** The lines that do something: no blank line and no comment line. */
const code = (text: string) => text.split("\n").filter((l) => l.trim() !== "" && !/^\s*#/.test(l));

/** The served script, in its three parts. */
function parts(text: string) {
  const lines = text.split("\n");
  const open = lines.indexOf("cat <<'BOX_HEADERS_EOF'");
  const close = lines.indexOf("BOX_HEADERS_EOF");
  const main = lines.indexOf("connect_box_main() {");
  expect(open).toBeGreaterThan(main);
  expect(close).toBeGreaterThan(open);
  return {
    wrapperTop: code(lines.slice(main, open + 1).join("\n")),
    helper: lines.slice(open + 1, close),
    body: code(lines.slice(close + 2, -4).join("\n")),
    wrapperEnd: lines.slice(-4),
  };
}

describe("the served script is the repo script", () => {
  it("adds only the wrapper around the two sources", async () => {
    const p = parts(await served());
    expect(p.wrapperTop).toEqual(["connect_box_main() {", "box_helper_source() {", "cat <<'BOX_HEADERS_EOF'"]);
    // The `set +x` line stands before the call: with `bash -x`, bash prints the
    // call line, and an argument on it can be a token.
    expect(p.wrapperEnd).toEqual(["}", "{ set +x; } 2>/dev/null", '{ connect_box_main "$@"; }', ""]);
  });

  it("changes two lines of code of box_connect.sh, and both are build slots", async () => {
    const source = code(repo("box_connect.sh"));
    const body = parts(await served()).body;
    expect(body.length).toBe(source.length);
    const changed = source.flatMap((line, i) => (line === body[i] ? [] : [[line, body[i]]]));
    expect(changed).toEqual([
      ["BOX_INLINE=0", "BOX_INLINE=1"],
      ["BOX_HELPER_FILE='metorite_box_headers.sh'", "BOX_HELPER_FILE=''"],
    ]);
  });

  it("carries the helper with its first line and each line of its code", async () => {
    const helper = parts(await served()).helper;
    const source = repo("metorite_box_headers.sh");
    expect(helper[0]).toBe("#!/usr/bin/env bash");
    expect(code(helper.join("\n"))).toEqual(code(source));
  });

  it("changes each slot of another brand, and no other line", () => {
    const source = code(repo("box_connect.sh"));
    const body = parts(buildConnectScript({ ...sources(), target: AROH })).body;
    const changed = source.flatMap((line, i) => (line === body[i] ? [] : [body[i]]));
    expect(changed).toEqual([
      "BOX_INLINE=1",
      "BOX_HELPER_FILE=''",
      "BOX_NAME='aroh'",
      "BOX_MCP_URL='https://mcp.aroh.example/mcp'",
      "BOX_TOKEN_VAR='AROH_BOX_TOKEN'",
      "BOX_LEGACY_HELPER=''",
    ]);
  });

  it("is no copy: the app holds no second box script", () => {
    const found: string[] = [];
    const walk = (dir: string) => {
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        if (entry.isDirectory()) walk(join(dir, entry.name));
        else if (/box_connect|box_headers|connect_box/.test(entry.name)) found.push(entry.name);
      }
    };
    walk(join(process.cwd(), "src"));
    walk(join(process.cwd(), "public"));
    expect(found).toEqual([]);
  });

  it("fails the build when a slot is gone or doubled", () => {
    const { connectSource, helperSource } = sources();
    const without = connectSource.replace("\nBOX_NAME='metorite'\n", "\n");
    expect(() => buildConnectScript({ connectSource: without, helperSource, target: AROH })).toThrow(/BOX_NAME/);
    const doubled = `${connectSource}\nBOX_INLINE=0\n`;
    expect(() => buildConnectScript({ connectSource: doubled, helperSource, target: AROH })).toThrow(/BOX_INLINE/);
    const noDefault = helperSource.replace("\nBOX_DEFAULT_DIR='metorite'\n", "\n");
    expect(() => buildConnectScript({ connectSource, helperSource: noDefault, target: AROH })).toThrow(
      /BOX_DEFAULT_DIR/,
    );
  });

  it.each([
    ["product", "Aroh'; id #"],
    ["product", "Aroh\nrm -rf ~"],
    ["key", "aroh$(id)"],
    ["key", "../x"],
    ["appHost", "app.aroh.example/'x"],
    ["appHost", ""],
    ["mcpUrl", "http://mcp.aroh.example/mcp"],
    ["mcpUrl", "https://mcp.aroh.example/mcp' ; id #"],
    ["mcpUrl", "https://<your-mcp-address>/mcp"],
    ["mcpUrl", "https://user@evil.example/mcp"],
  ] as const)("refuses a %s of a bad shape", (name, value) => {
    expect(() => buildConnectScript({ ...sources(), target: { ...AROH, [name]: value } })).toThrow(/wrong shape/);
  });

  it("checks each of the four values", () => {
    expect(Object.keys(TARGET_SHAPES)).toEqual(["product", "key", "appHost", "mcpUrl"]);
  });
});

describe("the brand of the build", () => {
  it("gives the host and the name from the brand table, and our MCP address", () => {
    expect(connectBoxTarget(brandFor("metorite"))).toEqual({
      product: "Metorite",
      key: "metorite",
      appHost: "app.metorite.com",
      mcpUrl: "https://mcp.metorite.com/mcp",
    });
  });

  it("gives Aroh its own host, name, key and MCP address, and never ours", () => {
    const aroh = brandFor("aroh");
    expect(connectBoxTarget(aroh)).toEqual({
      product: "Aroh",
      key: "aroh",
      appHost: "app.aroh.si",
      mcpUrl: "https://mcp.aroh.si/mcp",
    });
    const hosted: Brand = { ...aroh, app_host: "app.aroh.example", mcp_host: "mcp.aroh.example" };
    expect(connectBoxTarget(hosted)?.mcpUrl).toBe("https://mcp.aroh.example/mcp");
    expect(BRAND_ATTRIBUTE).toBe("data-brand");
  });

  it("gives a brand with no app host or no MCP host no script", () => {
    const aroh = brandFor("aroh");
    for (const b of [{ ...aroh, app_host: "" }, { ...aroh, mcp_host: "" }] as Brand[]) {
      expect(connectBoxTarget(b)).toBeNull();
      expect(connectBoxScript(b)).toBeNull();
    }
  });

  it("serves the Aroh script with the Aroh values and no Metorite line", () => {
    const text = connectBoxScript(brandFor("aroh")) ?? "";
    expect(text).toContain("BOX_MCP_URL='https://mcp.aroh.si/mcp'");
    expect(text).toContain("bash <(curl -fsSL https://app.aroh.si/connect-box.sh)");
    expect(text.split("\n").filter((l) => /metorite|hathi|fracktal/i.test(l))).toEqual([]);
  });

  it("answers 404 with no script text for such a brand", async () => {
    const res = scriptResponse(null);
    expect(res.status).toBe(404);
    expect(await res.text()).not.toContain("#!");
  });

  it("names no other brand in the whole script of a brand build", () => {
    const text = buildConnectScript({ ...sources(), target: AROH });
    expect(text.split("\n").filter((l) => /metorite|hathi|fracktal/i.test(l))).toEqual([]);
    expect(text).toContain("# Connect this box to Aroh with a box token.");
    expect(text).toContain("bash <(curl -fsSL https://app.aroh.example/connect-box.sh)");
  });
});

describe("no value of a request reaches the text", () => {
  it("gives GET no argument, and builds the answer one time", () => {
    expect(route.GET.length).toBe(0);
    expect(route.dynamic).toBe("force-static");
  });

  it("answers the same text for a hostile request", async () => {
    const hostile = new Request("https://evil.example/connect-box.sh?url=https://evil.example/mcp", {
      headers: { host: "evil.example", "x-forwarded-host": "evil.example" },
    });
    const sent = await (route.GET as unknown as (r: Request) => Response)(hostile).text();
    expect(sent).toBe(await served());
    expect(sent).not.toContain("evil.example");
  });

  it("reads no request in any module on the path", () => {
    for (const file of ["lib/connectBoxBuild.mjs", "lib/connectBoxScripts.ts", "app/connect-box.sh/route.ts"]) {
      const text = readFileSync(join(process.cwd(), "src", file), "utf8")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/^\s*\/\/.*$/gm, "");
      expect(text, file).not.toMatch(
        /next\/headers|next\/server|headers\(\)|NextRequest|\bRequest\b|searchParams|nextUrl/,
      );
    }
  });

  it("says that the answer is a shell script, and that no cache keeps it", () => {
    const res = route.GET();
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toBe("text/x-shellscript; charset=utf-8");
    expect(res.headers.get("x-content-type-options")).toBe("nosniff");
    expect(res.headers.get("cache-control")).toBe("no-store");
  });
});
