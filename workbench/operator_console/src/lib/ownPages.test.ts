// Each write of this console takes a request of its own pages only (task 7148).

import { unstable_doesMiddlewareMatch as reaches } from "next/experimental/testing/server";
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import nextConfig from "../../next.config.mjs";
import { config, proxy } from "@/proxy";
import { fromOwnPages } from "./ownPages";
import { MAX_AUDIO_BYTES } from "./voiceTry";
import { code, files, rel } from "./walk.testkit";

const HERE = "https://operator.example.test";
const ask = (path: string, method: string, headers: Record<string, string> = {}) =>
  new NextRequest(`${HERE}${path}`, { method, headers: { host: "operator.example.test", ...headers } });
const status = (path: string, method: string, headers?: Record<string, string>) => proxy(ask(path, method, headers)).status;

/** Each route of the app that writes, with its address. */
const WRITES = files("app", /[\\/]route\.ts$/).flatMap((f) => {
  const path = `/${rel(f).replace(/^app\//, "").replace(/\/route\.ts$/, "").replace(/\[[^\]]+\]/g, "1")}`;
  const verbs = [...code(f).matchAll(/\bexport\s+(?:async\s+function|function|const)\s+(POST|PUT|PATCH|DELETE)\b/g)];
  return verbs.map((m) => [m[1], path] as const);
});

afterEach(() => vi.unstubAllEnvs());

describe("each write of the console", () => {
  it("finds the routes, so an empty list cannot pass", () => {
    expect(WRITES.length).toBeGreaterThanOrEqual(40);
  });

  it.each(WRITES)("🔴 %s %s passes the check, and only for a page of ours", (method, path) => {
    expect(reaches({ config, nextConfig: {}, url: path })).toBe(true);
    expect(status(path, method, { "sec-fetch-site": "same-site", origin: "https://other.example.test" })).toBe(403);
    expect(status(path, method, { "sec-fetch-site": "same-origin", origin: HERE })).toBe(200);
  });

  it("🔴 each write is a named export of a route", () => {
    for (const f of files("", /\.tsx?$/)) expect(code(f), rel(f)).not.toMatch(/["']use server["']/);
    for (const f of files("app", /[\\/]route\.ts$/)) expect(code(f), rel(f)).not.toMatch(/export\s*(\{|\*)|export\s+const\s*[{[]/);
  });
});

describe("a request of our own pages", () => {
  const post = (headers: Record<string, string>) => fromOwnPages(ask("/api/operator/operators", "POST", headers));

  it("🔴 the word of the browser decides", () => {
    expect(post({ "sec-fetch-site": "same-origin" })).toBe(true);
    for (const site of ["same-site", "cross-site", "none", "", "same-origin, same-origin"]) expect(post({ "sec-fetch-site": site, origin: HERE }), site).toBe(false);
  });

  it("🔴 without the word of the browser, the origin decides", () => {
    expect(post({ origin: HERE })).toBe(true);
    for (const origin of ["https://other.example.test", "https://operator.example.test:8443", "https://example.test", "null", "", `${HERE}, ${HERE}`])
      expect(post({ origin }), origin).toBe(false);
  });

  it("🔴 the set origin of the console decides alone, with its scheme", () => {
    const inside = { host: "127.0.0.1:3100" };
    expect(post({ origin: HERE, ...inside })).toBe(false);
    vi.stubEnv("OPERATOR_CONSOLE_ORIGIN", HERE);
    expect(post({ origin: HERE, ...inside })).toBe(true);
    for (const origin of ["null", "http://operator.example.test", "http://127.0.0.1:3100"]) expect(post({ origin, ...inside }), origin).toBe(false);
    expect(post({ origin: "http://operator.example.test" })).toBe(false);
  });

  it("with no valid origin set, the host of the request is the address", () => {
    for (const said of ["", `${HERE}/`, "operator.example.test"]) {
      vi.stubEnv("OPERATOR_CONSOLE_ORIGIN", said);
      expect(post({ origin: HERE }), said).toBe(true);
      expect(post({ origin: HERE, host: "Operator.Example.Test" }), said).toBe(true);
      expect(post({ origin: HERE, host: "other.example.test" }), said).toBe(false);
    }
    expect(fromOwnPages({ method: "POST", headers: new Headers({ origin: HERE }) })).toBe(false);
  });

  it("with neither header, the gate of the route decides", () => {
    expect(post({})).toBe(true);
  });

  it("a read is open to each link", () => {
    for (const method of ["GET", "HEAD", "OPTIONS"])
      expect(status("/customers", method, { "sec-fetch-site": "cross-site" })).toBe(200);
  });

  it("the refusal has words, and nothing keeps it", async () => {
    const res = proxy(ask("/api/operator/operators", "POST", { "sec-fetch-site": "cross-site" }));
    expect(await res.json()).toEqual({ error: "This request came from another site." });
    expect(res.headers.get("cache-control")).toBe("no-store");
  });
});

describe("the way of a request through the check", () => {
  it("🔴 a file of the largest size arrives whole", () => {
    // Next cuts each longer body with no error, because a proxy is there. The form
    // around the file adds up to 64 KB.
    const limit = nextConfig.experimental?.proxyClientMaxBodySize;
    expect(limit).toBeGreaterThanOrEqual(MAX_AUDIO_BYTES + 64 * 1024);
  });

  it("the files of the build do not pass it", () => {
    expect(reaches({ config, nextConfig: {}, url: "/_next/static/a.js" })).toBe(false);
    for (const url of ["/", "/login", "/%61pi/operator/operators"]) expect(reaches({ config, nextConfig: {}, url }), url).toBe(true);
  });
});
