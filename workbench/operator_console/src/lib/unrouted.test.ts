import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import Unrouted from "@/app/team/Unrouted";
import { unroutedView, type UnroutedSignin } from "./unrouted";

const row = (n: number): UnroutedSignin => ({
  email: `p${n}@example.com`,
  box: "gateway",
  first_seen_at: "2026-12-27T04:00:00Z",
  last_seen_at: "2026-12-28T04:30:00Z",
  attempts: n + 1,
});
const read = (recording: boolean, signins: UnroutedSignin[]) => unroutedView(200, JSON.stringify({ recording, signins }));
const draw = (count: number) =>
  renderToStaticMarkup(h(Unrouted, { read: { recording: true, signins: Array.from({ length: count }, (_, n) => row(n)) } }));

describe("the sign-ins that found no customer", () => {
  it("🔴 a failed read is an error, and never an empty list", () => {
    expect(unroutedView(403, '{"detail":"forbidden"}')).toEqual({ error: expect.stringContaining("Sign-ins with no customer: ") });
    expect(unroutedView(500, "boom")).toHaveProperty("error");
  });
  it("draws nothing while the Console does not record and holds no row", () => {
    expect(read(false, [])).toBeNull();
    expect(read(true, [])).toHaveProperty("read");
    expect(read(false, [row(1)])).toHaveProperty("read");
  });
  it("shows the address, the box, the last time in IST and the count", () => {
    const html = draw(1);
    for (const part of ["p0@example.com", "gateway", "28 Dec", "10:00", "First try 27 Dec"]) expect(html).toContain(part);
    expect(html).not.toMatch(/verified/i);
  });
  it("shows five, and a button for the others", () => {
    expect(draw(5)).not.toContain("more");
    const html = draw(7);
    expect(html).toContain("Show 2 more");
    expect(html).not.toContain("p5@example.com");
  });
  it("says that there are none", () => {
    expect(draw(0)).toContain("None in 14 days");
  });
});
