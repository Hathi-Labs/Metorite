import { afterEach, describe, expect, it, vi } from "vitest";

import { axisTop, barHeight, labelStep } from "./chart";
import { typedMatches } from "./confirm";
import { refusalText, send } from "./send";
import { statusShape } from "./tone";

afterEach(() => vi.unstubAllGlobals());
const answer = (status: number, body: string) => {
  const f = vi.fn(async () => new Response(status === 204 ? null : body, { status }));
  vi.stubGlobal("fetch", f);
  return f;
};

describe("a refusal reaches the person word for word", () => {
  it("reads the Console's detail, the gate's error, and a list", () => {
    expect(refusalText(409, '{"detail":"Seats are in use."}')).toBe("Seats are in use.");
    expect(refusalText(401, '{"error":"Sign in again."}')).toBe("Sign in again.");
    expect(refusalText(422, '{"detail":[{"msg":"Field required"},{"msg":"Too short"}]}')).toBe("Field required. Too short");
  });
  it("says the status when there is no sentence", () => {
    for (const raw of ["", "<html>", "null", "{}", '{"detail":" "}']) expect(refusalText(502, raw)).toBe("The Console answered 502.");
  });
});

describe("send", () => {
  it("sends JSON and gives the body back", async () => {
    const f = answer(200, '{"released":true}');
    expect(await send("/api/operator/x", "POST", { a: 1 })).toEqual({ ok: true, status: 200, body: { released: true }, raw: '{"released":true}' });
    expect(f).toHaveBeenCalledWith("/api/operator/x", {
      method: "POST", headers: { "content-type": "application/json" }, body: '{"a":1}',
    });
  });
  it("🔴 a refusal is never ok, and an empty 204 is", async () => {
    answer(403, '{"detail":"Needs an admin."}');
    expect(await send("/x", "DELETE")).toEqual({ ok: false, status: 403, error: "Needs an admin.", raw: '{"detail":"Needs an admin."}' });
    answer(204, "");
    expect(await send("/x", "DELETE")).toEqual({ ok: true, status: 204, body: null, raw: "" });
  });
  it("🔴 a lost request does not throw, and does not claim that nothing was saved", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("network"); }));
    const got = await send("/x", "POST", {});
    expect(got.ok).toBe(false);
    expect(got.status).toBe(0);
    if (!got.ok) expect(got.error).toContain("Reload to see");
  });
});

describe("a typed confirm", () => {
  it("🔴 opens for the exact target only, and never for an empty one", () => {
    expect(typedMatches(" acme ", "acme")).toBe(true);
    for (const t of ["", "acm", "Acme", "acme2"]) expect(typedMatches(t, "acme")).toBe(false);
    expect(typedMatches("", "")).toBe(false);
    expect(typedMatches(" ", " ")).toBe(false);
  });
});

describe("the chart", () => {
  it("rounds the top up", () => {
    expect([0, -4, NaN, 3, 286, 1000, 1001].map(axisTop)).toEqual([0, 0, 0, 5, 500, 1000, 2000]);
  });
  it("labels about five bars and hides no small value", () => {
    expect(labelStep(30)).toBe(6);
    expect(labelStep(0)).toBe(1);
    expect(barHeight(0.001, 500)).toBe(1);
    expect(barHeight(0, 500)).toBe(0);
    expect(barHeight(250, 500)).toBe(50);
  });
});

describe("a status has a shape too, so colour is never alone", () => {
  it("gives each level its own", () => {
    expect((["ok", "warn", "danger", "off"] as const).map(statusShape)).toEqual(["circle", "diamond", "square", "hollow"]);
  });
});
