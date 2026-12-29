// The red line of the emergency key, on the real screen (OPC-ID-2, task 6969).

import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("react", async (real) => ({ ...(await real<object>()), ...(await import("@/lib/draw.testkit")).hooks }));
vi.mock("next/navigation", () => ({ useRouter: () => ({}) }));

import { flush, mount } from "@/lib/draw.testkit";
import Activity from "./Activity";

const LINE = "The emergency key was used 3 times in the last 7 days.";

async function open(named: boolean, uses: number) {
  const read = vi.fn(async () =>
    new Response(JSON.stringify({ activity: [], next_cursor: null, breakglass_uses_7d: uses })),
  );
  vi.stubGlobal("fetch", read);
  const screen = mount(() => createElement(Activity, { actions: [], staff: [], orgs: [], missing: [], named }));
  screen.text();
  await flush();
  expect(read, "the page did not read the log").toHaveBeenCalled();
  return screen;
}
afterEach(() => vi.unstubAllGlobals());

describe("the red line in Team, Activity", () => {
  it("shows 3 uses to a person who signed in by name, as an alert", async () => {
    const screen = await open(true, 3);
    expect(screen.text()).toContain(LINE);
    expect(screen.all().filter((d) => d.props.role === "alert")).toHaveLength(1);
  });
  it("shows nothing at 0", async () => {
    const screen = await open(true, 0);
    expect(screen.text()).not.toContain("emergency key was");
  });
  it("🔴 shows nothing to a reader on the shared key", async () => {
    const screen = await open(false, 3);
    expect(screen.text()).not.toContain("emergency key was");
  });
});
