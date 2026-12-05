/**
 * AH-6 fence (task 5367, `navigation_shell.md` §4.6.9b): an App Home keeps its
 * app's layout, and the member reads "<App> dashboard".
 *
 * - Each pane with a `home` draws its Home route through the pane's OWN page.
 *   That page shows the frame in its canvas (`AppHomeCanvas`) and puts the
 *   Dashboard entry first in its side navigation. So a new Home cannot drop
 *   the app bar, the side navigation or the phone drawer.
 * - The frame's title is "<App> dashboard". "Open on" and the nav entry say
 *   "Dashboard".
 *
 * Mutations, each turns a case red:
 *   - give a Home route its own `AppTopBar` page -> "draws the page of its pane".
 *   - drop `<AppHomeCanvas>` from the Projects page -> "shows the frame in its canvas".
 *   - draw `title={app}` in `HomeHeader` -> "the frame says <App> dashboard".
 */
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { PANES } from "@/lib/nav";

import { HomeHeader } from "./AppHomeFrame";
import { HomeNavRow, homeHrefOf, isHomePath } from "./appHomeView";
import { HOME_NAV_LABEL, dashboardName } from "./model";
import { OPEN_ON_LABELS } from "./OpenOnControl";

const APP_DIR = path.join(__dirname, "..", "..", "app");
const read = (rel: string) => readFileSync(path.join(APP_DIR, rel), "utf8");

const withHome = PANES.filter((p) => p.home);

describe("each App Home draws inside its app's layout", () => {
  it("the panes with a Home are Projects and CRM, at least", () => {
    const hrefs = withHome.map((p) => p.href);
    expect(hrefs).toContain("/projects");
    expect(hrefs).toContain("/crm");
  });

  for (const pane of withHome) {
    const home = pane.home!.href;

    it(`${home} draws the page of its pane ${pane.href}, and no layout of its own`, () => {
      expect(home.startsWith(`${pane.href}/`)).toBe(true);
      const route = `${home}/page.tsx`;
      expect(existsSync(path.join(APP_DIR, route)), `${route} is missing`).toBe(true);
      const src = read(route);
      const up = path.posix.relative(home, pane.href) || ".";
      expect(src).toContain(`export { default } from "${up}/page";`);
      expect(src).not.toMatch(/AppTopBar|<nav\b|function\s+\w+Page/);
    });

    it(`the page of ${pane.href} shows the frame in its canvas, and the Dashboard entry in its nav`, () => {
      const page = read(`${pane.href}/page.tsx`);
      expect(page).toContain(`useAppHome("${pane.href}")`);
      expect(page).toContain("<AppHomeCanvas>");
      // The desktop rail and the phone drawer both carry the entry.
      expect(page.match(/home=\{homeEntry\}/g)?.length ?? 0).toBeGreaterThanOrEqual(2);
    });
  }

  it("homeHrefOf and isHomePath read the manifest, and a query does not count", () => {
    expect(homeHrefOf("/projects")).toBe("/projects/home");
    expect(homeHrefOf("/crm")).toBe("/crm/home");
    expect(homeHrefOf("/calendar")).toBeNull();
    expect(isHomePath("/projects/home", "/projects/home")).toBe(true);
    expect(isHomePath("/projects/home/", "/projects/home")).toBe(true);
    expect(isHomePath("/projects", "/projects/home")).toBe(false);
    expect(isHomePath("/projects/home", null)).toBe(false);
    expect(isHomePath(null, "/projects/home")).toBe(false);
  });
});

describe("the member reads '<App> dashboard'", () => {
  it("the frame's title is '<App> dashboard', an h2 under the app bar", () => {
    for (const app of ["Projects", "CRM"]) {
      const m = renderToStaticMarkup(<HomeHeader app={app} sentence="One line." />);
      expect(m).toContain(`>${dashboardName(app)}</h2>`);
      expect(m).not.toMatch(/>(Projects|CRM)<\/h2>/);
    }
    expect(dashboardName("Projects")).toBe("Projects dashboard");
    expect(dashboardName("CRM")).toBe("CRM dashboard");
  });

  it("the nav entry and 'Open on' say Dashboard, and the stored value stays home", () => {
    expect(HOME_NAV_LABEL).toBe("Dashboard");
    expect(OPEN_ON_LABELS.home).toBe("Dashboard");
    const on = renderToStaticMarkup(<HomeNavRow selected onSelect={() => {}} />);
    expect(on).toContain("Dashboard");
    expect(on).toContain('aria-current="page"');
    const off = renderToStaticMarkup(<HomeNavRow selected={false} onSelect={() => {}} />);
    expect(off).not.toContain('aria-current="page"');
  });

  it("no Home body names itself 'Home' to the member", () => {
    for (const body of ["projects/components/ProjectsHome.tsx", "crm/components/CrmHome.tsx"]) {
      const src = read(body);
      expect(src).not.toMatch(/(title|label|aria-label)=?\{?\s*"[^"]*\bHome\b[^"]*"/);
      expect(src).not.toMatch(/Loading the \w+ Home/);
    }
  });
});
