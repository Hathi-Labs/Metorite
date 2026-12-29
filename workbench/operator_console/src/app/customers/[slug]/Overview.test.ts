import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push() {}, refresh() {} }) }));

import { rangeFrom } from "@/lib/range";
import { readBreakdown } from "@/lib/usage";
import type { Customer } from "./load";
import Overview from "./Overview";

const NOW = new Date("2026-12-29T06:00:00Z");
const part = { calls: 7, credits: "81", costUsd: "0.1", realisedMargin: null };
const none = { value: null, error: "x" };
const draw = (members: unknown) => {
  const breakdown = readBreakdown({ windowDays: 30, apps: [{ app: "projects", agents: [], ...part }], members, appsTotal: 1, membersTotal: 14 });
  const customer = {
    org: { slug: "kite", name: "Kite", seats: [], counts_from: null }, days: { value: [], error: null }, breakdown: { value: breakdown, error: breakdown ? null : "Unreadable" },
    keys: { value: [], error: null }, members: none, acts: none, usage: none, plans: [], who: null,
  } as unknown as Customer;
  return renderToStaticMarkup(createElement(Overview, { customer, money: null, range: rangeFrom({}, NOW), now: NOW })).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
};

describe("AI by person", () => {
  it("shows each person that the Console names", () => {
    expect(draw([{ member: "asha@kite.example", ...part }])).toMatch(/AI by person .*asha@kite\.example 7 .*Showing 1 of 14/);
  });
  it("🔴 says that the names are not here, and the use by app stays", () => {
    const text = draw(null);
    expect(text).toMatch(/AI by app .*Projects 7 .*AI by person The names are not shown here\./);
  });
});
