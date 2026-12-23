/**
 * STORE-1 (task 5573), by render. All apps with the store flag off and on,
 * and each state of the sections under Installed: loading, error, empty,
 * no right, and cards. The vitest setup has no DOM, so each case draws the
 * real component to static markup, as `pkg6bRender.test.ts` does.
 */
import { createElement } from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NO_ACCESS } from "@/lib/access";
import { NAV_SECTIONS, visibleSections } from "@/lib/nav";
import { parseManifest } from "./packageManifest";

type Res = { data: unknown; loading: boolean; refreshing: boolean; error: string | null; refresh: () => void };

const h = vi.hoisted(() => ({
  features: ["projects"] as string[],
  resources: {} as Record<string, Res>,
  manifest: null as unknown,
  logoOn: false,
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: unknown }) =>
    createElement("a", { href, ...rest }, children as never),
}));
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null, status: "unauthenticated" }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }) }));
vi.mock("@/components/ui/Modal", () => ({
  default: (props: { children?: unknown; title?: string; description?: string }) =>
    createElement("div", { "data-modal": "", "data-title": props.title, "data-description": props.description }, props.children as never),
}));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: { ...NO_ACCESS, authenticated: true, email: "member@example.test", features: h.features, is_admin: false },
    loading: false,
    stale: false,
    refresh: async () => {},
  }),
}));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string | null) => {
    if (key === null) return { data: undefined, loading: false, refreshing: false, error: null, refresh: () => {} };
    return h.resources[key] ?? { data: undefined, loading: true, refreshing: false, error: null, refresh: () => {} };
  },
}));
// STU-LOGO (task 5588): the shell fact `studio_logo`. Its server snapshot is false, so a static render needs the mock.
vi.mock("@/lib/shell/shellPrefs", async (orig) => {
  const real = await orig<typeof import("@/lib/shell/shellPrefs")>();
  return { ...real, useStudioLogoOn: () => h.logoOn };
});
vi.mock("./packageManifest", async (orig) => {
  const real = await orig<typeof import("./packageManifest")>();
  return { ...real, usePackageManifest: () => (h.manifest ?? real.EMPTY_MANIFEST) as typeof real.EMPTY_MANIFEST };
});

import AppLauncher from "./AppLauncher";
import AppStoreSections from "./AppStoreSections";
import { STORE_WORDS } from "./appStore";
import { productName } from "@/lib/brand";
import StoreLink, { STORE_LINK_LABEL } from "@/app/studio/components/StoreLink";

const ok = (data: unknown): Res => ({ data, loading: false, refreshing: false, error: null, refresh: () => {} });
const failed = (): Res => ({ data: undefined, loading: false, refreshing: false, error: "templates_failed", refresh: () => {} });

const KEYS = {
  templates: "store:/api/studio/templates",
  packages: "store:/api/studio/packages",
  org: "store:/api/studio/packages?scope=org",
  apps: "store:/api/apps",
};

const held = () => visibleSections(NAV_SECTIONS.flatMap((s) => s.items.map((p) => p.feature ?? "")), true);
const launcher = () =>
  renderToStaticMarkup(createElement(AppLauncher, { open: true, onClose: () => {}, sections: held(), pathname: "/" }));
const sections = () => renderToStaticMarkup(createElement(AppStoreSections, { onClose: () => {} }));

beforeEach(() => {
  h.features = ["projects"];
  h.resources = {};
  h.manifest = null;
  h.logoOn = false;
});
afterEach(() => {
  vi.unstubAllEnvs();
});

describe("All apps with the store flag off", () => {
  it("draws the launcher of the base, with no store part", () => {
    const html = launcher();
    expect(html).toContain('data-title="All apps"');
    expect(html).toContain("Everything you can open here, and what each one is for.");
    expect(html).not.toContain("data-app-store");
    expect(html).not.toContain("data-store-card");
    expect(html).not.toContain(STORE_WORDS.installed);
  });
});

describe("All apps with the store flag on", () => {
  beforeEach(() => vi.stubEnv("NEXT_PUBLIC_STUDIO_STORE", "1"));

  it("draws Installed first, with a card for each held app", () => {
    const html = launcher();
    expect(html).toContain("data-app-store");
    expect(html).toContain(`data-description="${STORE_WORDS.description}"`);
    expect(html).toContain(STORE_WORDS.installed);
    expect(html).toMatch(/data-store-card="\/projects"/);
    // A built-in app is Aroh's, and its one action is Open.
    expect(html).toContain(`>${productName()}<`);
    expect(html).toContain(">Open<");
    // The name and the purpose wrap to two lines each, and each card has one logo slot.
    expect(html).toMatch(/data-store-name="" class="line-clamp-2/);
    expect(html).toMatch(/data-store-purpose="" class="line-clamp-2/);
    expect(html.match(/data-store-logo/g)?.length).toBe(html.match(/data-store-card=/g)?.length);
  });

  it("keeps the one launcher: the store sections load through the launcher, never a second dialog", () => {
    const src = readFileSync(new URL("./AppLauncher.tsx", import.meta.url), "utf8");
    expect(src.match(/<Modal\b/g)?.length).toBe(2); // one per branch of the flag
    expect(src).toMatch(/dynamic\(\(\) => import\("\.\/AppStoreSections"\)/);
  });
});

describe("the sections under Installed", () => {
  it("say why, with no read and no action, to a member without Studio or the build right", () => {
    h.features = ["projects"];
    const html = sections();
    expect(html).toContain(STORE_WORDS.arohNoStudio);
    // P1-4: with no install shared and no Workshop read, the empty words are true.
    expect(html).toContain(STORE_WORDS.teamEmpty);
    expect(html).toContain(STORE_WORDS.youNoRead);
    expect(html).not.toContain("<button");
  });

  it("show Community as coming soon, with no card", () => {
    const html = sections();
    expect(html).toContain(STORE_WORDS.communitySoon);
    expect(html).not.toMatch(/data-store-section="community"[\s\S]*data-store-card/);
  });

  it("keep their place while they read", () => {
    h.features = ["studio", "build.apps"];
    const html = sections();
    expect(html).toContain(`aria-label="Loading ${STORE_WORDS.aroh}"`);
    expect(html).toContain(`aria-label="Loading ${STORE_WORDS.team}"`);
    expect(html).toContain(`aria-label="Loading ${STORE_WORDS.you}"`);
  });

  it("say a read failed, and offer Try again", () => {
    h.features = ["studio", "build.apps"];
    h.resources = { [KEYS.templates]: failed(), [KEYS.packages]: failed(), [KEYS.org]: failed(), [KEYS.apps]: failed() };
    const html = sections();
    expect(html).toContain(STORE_WORDS.readFailed);
    expect(html).toContain("Try again");
    expect(html.match(/role="alert"/g)?.length).toBe(3);
  });

  it("draw what came when one read of a section failed, and say what did not", () => {
    h.features = ["studio", "build.apps"];
    h.resources = {
      [KEYS.templates]: ok([]),
      [KEYS.packages]: ok([{ id: "p1", name: "Stock counts", status: "draft", live_version: null, updated_at: null }]),
      [KEYS.org]: ok({ admin: false, packages: [], truncated: false }),
      [KEYS.apps]: failed(),
    };
    const html = sections();
    expect(html).toContain('data-store-card="pkg:p1"');
    expect(html).toContain(STORE_WORDS.readFailed);
  });

  it("draw the logo of a package that has one in the one logo slot, and the icon for one that has none (STU-LOGO, task 5588)", () => {
    // Mutations, each red: draw `<Icon>` in StoreCardLogo for every card; drop the check of the fact.
    h.features = ["studio", "build.apps"];
    h.logoOn = true;
    h.resources = {
      [KEYS.templates]: ok([]),
      [KEYS.packages]: ok([
        { id: "p-logo", name: "Van checks", status: "live", live_version: 2, updated_at: "2026-12-03T00:00:00Z", logo: "b3431ea08316" },
        { id: "p-none", name: "Site notes", status: "draft", live_version: null, updated_at: "2026-12-02T00:00:00Z", logo: "" },
      ]),
      [KEYS.org]: ok({ admin: false, packages: [], truncated: false }),
      [KEYS.apps]: ok([]),
    };
    const cardOf = (html: string, key: string) => {
      const at = html.indexOf(`data-store-card="${key}"`);
      return html.slice(at, html.indexOf("</li>", at));
    };
    const html = sections();
    // The picture of the package, at the 32 px of the slot, and the name of the app as its alt text.
    expect(cardOf(html, "pkg:p-logo")).toMatch(/data-store-logo=""[^>]*><img[^>]*alt="Van checks logo"[^>]*data-package-logo="p-logo"/);
    expect(cardOf(html, "pkg:p-logo")).toContain("size-8!");
    // No stamp: the icon tile, as before.
    expect(cardOf(html, "pkg:p-none")).not.toContain("data-package-logo");
    expect(cardOf(html, "pkg:p-none")).toMatch(/data-store-logo="" class="mt-0\.5 flex h-8 w-8/);
    expect(html.match(/data-store-logo/g)?.length).toBe(html.match(/data-store-card=/g)?.length);
    // With the fact off (STUDIO_LOGO_ORGS off), a kept stamp draws nothing and reads nothing (review P3).
    h.logoOn = false;
    const off = sections();
    expect(off).not.toContain("data-package-logo");
    expect(cardOf(off, "pkg:p-logo")).toMatch(/data-store-logo="" class="mt-0\.5 flex h-8 w-8/);
  });

  it("draw the logo of an installed package of the member in the Installed section (STU-LOGO, review P2 of PR 4774)", () => {
    // Mutation: drop `logo=` of the Installed card in AppLauncher -> red.
    vi.stubEnv("NEXT_PUBLIC_STUDIO_STORE", "1");
    h.features = ["projects", "studio"];
    h.logoOn = true;
    h.manifest = parseManifest({ version: "v", contributions: { nav: [
      { key: "/apps/p-logo", source: "private", install_id: "i1", href: "/apps/p-logo", label: "Van checks", feature: "studio" },
    ] } });
    h.resources = {
      [KEYS.packages]: ok([{ id: "p-logo", name: "Van checks", status: "live", live_version: 2, updated_at: null, logo: "b3431ea08316" }]),
      [KEYS.org]: ok({ admin: false, packages: [], truncated: false }),
    };
    const html = launcher();
    const at = html.indexOf('data-store-card="/apps/p-logo"');
    expect(at).toBeGreaterThan(-1);
    const card = html.slice(at, html.indexOf("</a>", at));
    expect(card).toMatch(/data-package-logo="p-logo"/);
    // A built-in app never gets a logo.
    expect(html.match(/data-package-logo=/g)?.length).toBe(1);
  });

  it("say each list is empty, in words", () => {
    h.features = ["studio", "build.apps"];
    h.resources = {
      [KEYS.templates]: ok([]),
      [KEYS.packages]: ok([]),
      [KEYS.org]: ok({ admin: false, packages: [], truncated: false }),
      [KEYS.apps]: ok([]),
    };
    const html = sections();
    expect(html).toContain(STORE_WORDS.arohEmpty);
    expect(html).toContain(STORE_WORDS.teamEmpty);
    expect(html).toContain(STORE_WORDS.youEmpty);
  });

  it("say Studio is off for the organization when the template route answers 404, and never ask a holder of Studio to ask for it (P2)", () => {
    h.features = ["studio"];
    h.resources = { [KEYS.templates]: ok(null), [KEYS.packages]: ok(null), [KEYS.org]: ok(null) };
    const html = sections();
    expect(html).toContain(STORE_WORDS.arohOff);
    expect(html).not.toContain(STORE_WORDS.arohNoStudio);
  });

  it("list a team install of the claims under From your team with Open, for a member who also holds it under Installed (P1-2, P1-4)", () => {
    h.features = ["studio", "build.apps"];
    h.manifest = parseManifest({ version: "v", contributions: { nav: [
      { key: "/apps/p-team", source: "org", install_id: "i1", href: "/apps/p-team", label: "Demo unit loans", feature: "studio" },
    ] } });
    h.resources = {
      [KEYS.templates]: ok([]),
      [KEYS.packages]: ok([]),
      [KEYS.org]: ok({ admin: true, truncated: false, packages: [
        { id: "p-team", name: "Demo unit loans", status: "live", live_version: 2, updated_at: null, description: "Lend a demo unit",
          owner_email: "ravi@example.test", mine: false, action_calls: 0, action_calls_capped: false, last_error: null },
        { id: "p-private", name: "Someone's private copy", status: "live", live_version: 1, updated_at: null, description: "",
          owner_email: "ravi@example.test", mine: false, action_calls: 0, action_calls_capped: false, last_error: null },
      ] }),
      [KEYS.apps]: ok([]),
    };
    const html = sections();
    const team = html.slice(html.indexOf('data-store-section="team"'), html.indexOf('data-store-section="you"'));
    expect(team).toContain('data-store-card="install:/apps/p-team"');
    expect(team).toContain("Lend a demo unit");
    expect(team).toContain('href="/apps/p-team"');
    expect(team).not.toContain("p-private");
    expect(team).not.toContain(STORE_WORDS.teamEmpty);
    expect(team).not.toMatch(/installs it for your team/);
  });

  it("show the purpose of a package of the member, and its state apart from it (P1-1)", () => {
    h.features = ["studio"];
    h.resources = {
      [KEYS.templates]: ok([]),
      [KEYS.packages]: ok([{ id: "p1", name: "Stock counts", status: "draft", live_version: null, updated_at: null, description: "Count the stock in each room" }]),
      [KEYS.org]: ok({ admin: false, packages: [], truncated: false }),
    };
    const html = sections();
    expect(html).toMatch(/data-store-purpose="[^"]*"[^>]*>Count the stock in each room</);
    expect(html).toMatch(/data-store-state=""[^>]*>Draft</);
    expect(html).not.toContain("Only you can see it");
  });

  it("offer each action to a member who holds its right", () => {
    h.features = ["studio", "build.apps"];
    const long = "Purchase orders for the second warehouse in the north region";
    h.resources = {
      [KEYS.templates]: ok([{ id: "inventory", name: "Inventory", purpose: "Count stock in each place" }]),
      [KEYS.packages]: ok([{ id: "p1", name: "Stock counts", status: "draft", live_version: null, updated_at: null }]),
      [KEYS.org]: ok({ admin: false, packages: [], truncated: false }),
      [KEYS.apps]: ok([
        { slug: "po", name: long, status: "live", visibility: "org", owner_email: "other@example.test",
          updated_at: "2026-12-01T00:00:00Z", role: "use", live_version: 1, description: "Track each order" },
      ]),
    };
    const html = sections();
    expect(html).toContain(">Use as a starting point<");
    expect(html).toContain(">Customize<");
    expect(html).toContain('href="/build/apps/po"');
    expect(html).toContain(">Continue building<");
    expect(html).toContain('href="/studio/build?pkg=p1"');
    expect(html).toContain(long);
    expect(html).toContain(">Team<");
    expect(html).toContain(">You<");
  });

  it("show the templates with no button to a member with Studio and no build right", () => {
    h.features = ["studio"];
    h.resources = {
      [KEYS.templates]: ok([{ id: "inventory", name: "Inventory", purpose: "Count stock" }]),
      [KEYS.packages]: ok([]),
      [KEYS.org]: ok({ admin: false, packages: [], truncated: false }),
    };
    const html = sections();
    expect(html).toContain("Inventory");
    expect(html).toContain(STORE_WORDS.arohNoBuild);
    expect(html).not.toContain(">Use as a starting point<");
    expect(html).not.toContain(">Customize<");
  });
});

describe("the review of STORE-1 (P2, P3)", () => {
  it("opens no page after the store closed: the answer of a start checks that the sections are still there", () => {
    const src = readFileSync(new URL("./AppStoreSections.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/startFromTemplate\(card\.action\.template, "builder"\);\s*if \(!alive\.current\) return;/);
    expect(src).toMatch(/alive\.current = false/);
  });

  it("opens the store at its top, on the first app, and lands on a section when asked", () => {
    const src = readFileSync(new URL("./AppLauncher.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/store \? shown\[0\]/);
    expect(src).toMatch(/data-store-section="\$\{CSS\.escape\(startAt\)\}"/);
  });

  it("keeps the ready apps on /studio when the shell nav is off, because no store would open", () => {
    const src = readFileSync(new URL("../../app/studio/page.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/store && shellNavOn\(\)/);
    expect(src).toMatch(/storeLink \? <StoreLink \/> : <ReadyApps/);
  });
});

describe("the Studio library's way to the store", () => {
  it("draws one button that asks the shell to open the store", () => {
    const html = renderToStaticMarkup(createElement(StoreLink));
    expect(html).toContain(STORE_LINK_LABEL);
    const page = readFileSync(new URL("../../app/studio/page.tsx", import.meta.url), "utf8");
    // Off, the page keeps the ready apps. On, the store link takes their place.
    expect(page).toMatch(/storeLink \? <StoreLink \/> : <ReadyApps/);
    expect(page).toMatch(/<AppsGallery wrapNames=\{store\} \/>/);
  });
});
