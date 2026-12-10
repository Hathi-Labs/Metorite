/**
 * AH-5 fence: the CRM Home page (`navigation_shell.md` §4.6.9a).
 *
 * - The route keeps the access gate of `/crm`, and no pane is the Home. The
 *   CRM names it as its `home`, and `/crm` keeps its route (R6).
 * - The page reads nothing until the shell read says that `APP_HOME_ORGS`
 *   holds the org. Off, or on a 404 `app_home_off`, it sends the member to
 *   `/crm`.
 * - The cache key of the read holds the member and the organization.
 * - Every number in the markup is a value that the read sent: the frame on the
 *   mapped read draws no other number.
 * - The page derives nothing itself: `lib/crmHome.ts` holds each rule.
 *
 * Mutations, each turns a case red:
 *   - read with the key on before the gate opens -> "reads nothing until on".
 *   - key the read by a path alone -> "the key holds the member".
 *   - draw `{rows.length}` in the page -> "the page sums and counts nothing".
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AppHomeFrame, type AppHomeFrameProps } from "@/components/appHome/AppHomeFrame";
import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";
import { routeToKeep } from "@/lib/shell/lastRoute";

import {
  ALL_PLACES_HREF,
  REPORTS_HREF,
  homeNumbers,
  homeSentence,
  needsRows,
  placeTiles,
  recentRows,
  type CrmHomeBody,
  type HomeWords,
} from "../lib/crmHome";

// AH-6: the body of the Home lives in `components/CrmHome.tsx`, and the route draws the app page.
const PAGE = readFileSync(path.join(__dirname, "..", "components", "CrmHome.tsx"), "utf8");

const words: HomeWords = { money: (amount) => `₹${amount}`, labels: null };

const BODY: CrmHomeBody = {
  mode: "native",
  hidden: [],
  zone: "UTC",
  crm_zone: "UTC",
  today: "2026-12-05",
  crm_today: "2026-12-05",
  month_start: "2026-12-01",
  header: { open_deals: 18, open_deals_types: ["open", "ongoing"], pipelines: 1 },
  numbers: {
    open: { count: 18, currency: "INR", amount: 4200, weighted: 1500, others: [] },
    closing_this_month: { count: 6, currency: "INR", amount: 900, others: [] },
    won_this_month: { count: 3, currency: "INR", amount: 400, others: [], closed_without_date: 0 },
    my_overdue_followups: 4,
  },
  places: {
    pipelines: [{ id: "p1", name: "Sales", is_default: true, scoped: false, open_count: 20, currency: "INR", amount: 4500, others: [], stages: [] }],
    pipelines_total: 1,
    open_count_excludes: ["won", "lost"],
    leads: 11,
    contacts: 37,
    companies: 9,
  },
  needs_me: {
    overdue_deals: [],
    close_passed_deals: [{ kind: "deal", record_id: "d1", name: "Pump order", stage: "Qualify", at: "2026-11-30" }],
    due_today: [],
    new_leads: [],
    more: {},
  },
  recent: { items: [{ kind: "lead", record_id: "l1", name: "Ravi", at: "2026-12-04T10:00:00Z" }], more: false },
};

const ready = <T,>(data: T[]) => ({ data, loading: false, error: null });
const NOW = Date.parse("2026-12-05T10:00:00Z");

function frame(over: Partial<AppHomeFrameProps> = {}): AppHomeFrameProps {
  return {
    header: { app: "CRM", sentence: homeSentence(BODY, words), job: { label: "New deal", onClick: () => {} } },
    numbers: { read: ready(homeNumbers(BODY, words)), empty: { message: "No deals yet." } },
    places: {
      read: ready(placeTiles(BODY, words).map((t) => ({ key: t.key, title: t.title, line: t.line, href: t.href, icon: t.icon }))),
      title: "Pipelines and lists",
      all: { label: "All pipelines", href: ALL_PLACES_HREF },
      empty: { message: "No records yet." },
    },
    needs: { read: ready(needsRows(BODY, words, NOW)), all: "/" },
    recent: { read: ready(recentRows(BODY, words, NOW)), all: REPORTS_HREF, door: { label: "Full reports", href: REPORTS_HREF }, empty: { message: "Nothing changed." } },
    ...over,
  };
}

describe("/crm/home: in the CRM layout (AH-6, §4.6.9b)", () => {
  const CRM = readFileSync(path.join(__dirname, "..", "page.tsx"), "utf8");

  it("keeps the rail open, as on a list, and loads no list while the dashboard shows", () => {
    // The Deals board folds the rail. The dashboard is no board.
    expect(CRM).toContain('const dealBoard = !showHome && boardOn && view.tab === "deals";');
    expect(CRM).toMatch(/if \(landingPending\) return;\s*\/\/[^\n]*\n\s*if \(showHome\) return;/);
  });

  it("marks More on the phone bar, because the drawer holds the Dashboard entry", () => {
    expect(CRM).toContain('{ tab: showHome ? "home" : view.tab, module: view.module }');
  });
});

describe("/crm/home: the route", () => {
  it("is gated by the feature of /crm, and is no pane", () => {
    expect(featureForPath("/crm/home")).toBe(featureForPath("/crm"));
    expect(PANES.some((p) => p.href === "/crm/home")).toBe(false);
  });

  it("the CRM names its Home, and /crm keeps its route (R6)", () => {
    const crm = PANES.find((p) => p.href === "/crm");
    expect(crm?.home?.href).toBe("/crm/home");
    expect(routeToKeep("/crm/home", PANES)).toBeNull();
    expect(routeToKeep("/crm", PANES)).toEqual({ pane: "/crm", route: "/crm" });
  });
});

describe("/crm/home: the gate (§4.6.6)", () => {
  it("reads nothing until the gate is on, and sends the member to /crm when it is off", () => {
    expect(PAGE).toContain('const on = gate === "on";');
    const reads = PAGE.match(/useCachedResource(<[^>]*>)?\(/g) ?? [];
    expect(reads.length).toBe(1);
    expect(PAGE).toMatch(/useCachedResource<HomeRead>\(on \? crmHomeKey\(memberScope\) : null/);
    expect(PAGE).toContain("const labels = useSourceLabels(on);");
    expect(PAGE).toMatch(/if \(off\) replaceView\(CRM_PANE\)/);
    // A 404 `app_home_off` of the read sends the member to /crm too.
    expect(PAGE).toContain('const off = gate === "off" || isHomeOff(home.data);');
  });

  it("the key of the read holds the member and the organization", () => {
    expect(PAGE).toContain("const memberScope = chatScope(access.email, access.organization?.id);");
  });

  it("wires Open on to the shell layout, for the pane /crm", () => {
    expect(PAGE).toContain("openOnOf(shell.stored, CRM_PANE)");
    expect(PAGE).toContain("saveOpenOn(CRM_PANE, next)");
  });
});

describe("/crm/home: no number that the read did not give (§4.6.3 rule 1)", () => {
  const tokens = (t: string) => [...t.matchAll(/\d[\d,.]*/g)].map((m) => m[0].replace(/,/g, "").replace(/\.$/, ""));

  it("each number in the markup is a field of the read", () => {
    const text = renderToStaticMarkup(<AppHomeFrame {...frame()} />)
      .replace(/<[^>]+>/g, " ")
      .replace(/&[a-z#0-9]+;/g, " ");
    const n = BODY.numbers;
    const allowed = new Set<string>([
      String(BODY.header.open_deals),
      String(n.open!.amount), String(n.open!.weighted),
      String(n.closing_this_month!.count), String(n.closing_this_month!.amount),
      String(n.won_this_month!.count), String(n.won_this_month!.amount),
      String(n.my_overdue_followups),
      String(BODY.places.pipelines![0].open_count), String(BODY.places.pipelines![0].amount),
      String(BODY.places.leads), String(BODY.places.contacts), String(BODY.places.companies),
      // The close date of a row (30 Nov), and the words of the 7-day window.
      "30", "7",
    ]);
    const drawn = tokens(text.replace(/\b\d+[mhdw]o? ago\b/g, ""));
    expect(drawn.length).toBeGreaterThan(5);
    for (const v of drawn) expect(allowed.has(v), `the Home drew ${v}, which no read gave`).toBe(true);
  });

  it("the page sums and counts nothing itself", () => {
    expect(PAGE).not.toMatch(/\.reduce\(|Math\.round|\{[^}]*\.length\s*\}/);
  });

  it("Recent shows its door to the full reports, in each state", () => {
    const m = renderToStaticMarkup(<AppHomeFrame {...frame()} />);
    expect(m).toContain("Full reports");
    expect(m).toContain('href="/crm?tab=reports"');
    const empty = renderToStaticMarkup(
      <AppHomeFrame {...frame({ recent: { read: ready([]), all: REPORTS_HREF, door: { label: "Full reports", href: REPORTS_HREF }, empty: { message: "Nothing changed." } } })} />,
    );
    expect(empty).toContain("Full reports");
    expect(empty).toContain("Nothing changed.");
  });
});

describe("/crm/home: each region has its own state", () => {
  it("a failed read fails each region, and the header keeps the name and the job", () => {
    const failed = { loading: false, error: "Could not load the numbers. Try again." };
    const m = renderToStaticMarkup(
      <AppHomeFrame
        {...frame({
          header: { app: "CRM", error: "x", job: { label: "New deal", onClick: () => {} } },
          numbers: { read: failed, empty: { message: "x" } },
          places: { read: failed, title: "Pipelines and lists", all: { label: "All pipelines", href: ALL_PLACES_HREF }, empty: { message: "x" } },
          needs: { read: failed, all: "/" },
          recent: { read: failed, all: REPORTS_HREF, empty: { message: "x" } },
        })}
      />,
    );
    expect(m.match(/data-home-error/g)?.length).toBe(4);
    expect(m).toContain("New deal");
    expect(m).not.toContain("All clear");
  });

  it("a loading read draws skeletons, never a zero", () => {
    const loading = { loading: true, error: null };
    const m = renderToStaticMarkup(
      <AppHomeFrame
        {...frame({
          header: { app: "CRM", loading: true },
          numbers: { read: loading, empty: { message: "x" } },
          places: { read: loading, title: "Pipelines and lists", all: { label: "All pipelines", href: ALL_PLACES_HREF }, empty: { message: "x" } },
          needs: { read: loading, all: "/" },
          recent: { read: loading, all: REPORTS_HREF, empty: { message: "x" } },
        })}
      />,
    );
    expect(m).toContain('aria-busy="true"');
    expect(m.replace(/<[^>]+>/g, " ")).not.toMatch(/\b0\b/);
  });
});
