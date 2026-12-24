// The /integrations client (IN-2) against a stubbed fetch.
import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "./api";
import { GRANT_REFUSED, GRANT_CHANGED_CODE } from "./connections";

function stub(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("getConnections", () => {
  it("returns the rows", async () => {
    stub(200, { connections: [{ id: "a" }] });
    expect(await api.getConnections()).toEqual([{ id: "a" }]);
  });
  it("returns null on a 404: the read model is not built yet", async () => {
    stub(404, { detail: "Not Found" });
    expect(await api.getConnections()).toBeNull();
  });
  it("throws on a 403 of a permission check with plain words (task 5189)", async () => {
    stub(403, { detail: "Forbidden" });
    await expect(api.getConnections()).rejects.toMatchObject({
      status: 403,
      code: GRANT_CHANGED_CODE,
      message: GRANT_REFUSED,
    });
  });
});

describe("disconnect", () => {
  it("posts to the row's route", async () => {
    const fn = stub(200, { removed: true });
    await api.disconnect("a/b");
    expect(fn).toHaveBeenCalledWith("/api/integrations/connections/a%2Fb/disconnect", { method: "POST" });
  });
  it("keeps the 409 code and the setup link", async () => {
    stub(409, { detail: { code: "member_connection", setup_href: "/email" } });
    await expect(api.disconnect("m")).rejects.toMatchObject({
      status: 409,
      code: "member_connection",
      setupHref: "/email",
    });
  });
});

describe("testMcp", () => {
  it("sends no headers and no body: the server tests with the stored headers", async () => {
    const fn = stub(200, { ok: true, tools: 3, error: null });
    expect(await api.testMcp("brave search")).toEqual({ ok: true, tools: 3, error: null });
    expect(fn).toHaveBeenCalledWith("/api/integrations/mcp/brave%20search/test", { method: "POST" });
  });
});

describe("addMcp", () => {
  it("posts the body, and throws the guard's message on a refusal", async () => {
    const fn = stub(422, { detail: "Private addresses are refused." });
    await expect(api.addMcp({ name: "x" })).rejects.toMatchObject({
      status: 422,
      message: "Private addresses are refused.",
    });
    expect(fn).toHaveBeenCalledTimes(1);
  });
});

describe("cancelBooksBeacon", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });
  it("sends the pick handle as a plain string, so Chrome accepts the beacon", () => {
    const sendBeacon = vi.fn(() => true);
    vi.stubGlobal("navigator", { sendBeacon });
    api.cancelBooksBeacon("abcdefghijklmnop1234");
    expect(sendBeacon).toHaveBeenCalledTimes(1);
    const [url, body] = sendBeacon.mock.calls[0] as unknown as [string, unknown];
    expect(url).toBe("/api/integrations/api/zoho_books/cancel");
    expect(typeof body).toBe("string");
    expect(JSON.parse(body as string)).toEqual({ pick: "abcdefghijklmnop1234" });
  });
  it("never throws when the browser has no beacon", () => {
    vi.stubGlobal("navigator", {});
    expect(() => api.cancelBooksBeacon("abcdefghijklmnop1234")).not.toThrow();
  });
});

describe("getIntegrationAccessState (LNK-4)", () => {
  it("reads 200, 404 and 403 as on, off and no_manage", async () => {
    stub(200, { services: [] });
    expect(await api.getIntegrationAccessState()).toBe("on");
    stub(404, { detail: "Not Found" });
    expect(await api.getIntegrationAccessState()).toBe("off");
    stub(403, { detail: "Forbidden" });
    expect(await api.getIntegrationAccessState()).toBe("no_manage");
  });
  it("throws on a 5xx, so a failed read never becomes off", async () => {
    stub(500, { detail: "boom" });
    await expect(api.getIntegrationAccessState()).rejects.toMatchObject({ status: 500 });
    stub(502, {});
    await expect(api.getIntegrationAccessState()).rejects.toMatchObject({ status: 502 });
  });
});

// CONN-10c (task 6331): a failed read of the computer signal is not "off".
describe("getLinkConnectorsFlag", () => {
  it("reads the signal of the connections read", async () => {
    stub(200, { connections: [], link_connectors: true });
    expect(await api.getLinkConnectorsFlag()).toBe(true);
  });
  it("reads a 404 as off: the route is dark", async () => {
    stub(404, { detail: "Not Found" });
    expect(await api.getLinkConnectorsFlag()).toBe(false);
  });
  it("throws on a server error, so the Add menu can say that the entry did not load", async () => {
    stub(503, { detail: "busy" });
    await expect(api.getLinkConnectorsFlag()).rejects.toThrow(api.LINK_FLAG_FAILED);
  });
  it("throws when the network fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(api.getLinkConnectorsFlag()).rejects.toThrow(api.LINK_FLAG_FAILED);
  });
});

describe("the download button of the app bar (CONN-10b, task 6330)", () => {
  it("takes the same signal and the same address as the dialog", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
    expect(page).toMatch(/const downloadHref = linkOn && downloadFlag\.data === true \? downloadUrl\(\) : null;/);
    expect(page).toMatch(/<ConnectorDownloadButton href=\{downloadHref\} macos=\{macosOn\} \/>/);
  });
});
