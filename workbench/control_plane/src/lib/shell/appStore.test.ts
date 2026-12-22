/**
 * STORE-1 (task 5573): the pure half of the app store and its flag.
 * `appStoreRender.test.ts` draws the components.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AppMeta } from "@/app/build/apps/lib/types";
import type { OrgPackage, PackageSummary } from "@/lib/studio/realDoor";
import {
  CONTINUE, OPEN, STORE_WORDS, USE_AS_START, arohCards, installLine, installLogo, installedPublisher, logoById,
  packageIdOfHref, purposeById, teamCards, yourCards,
} from "./appStore";
import { APP_STORE_OPEN_EVENT, appStoreOn, listenForAppStore, openAppStore } from "./appStoreFlag";
import { EMPTY_MANIFEST, parseManifest } from "./packageManifest";

const ME = "member@example.test";

const app = (over: Partial<AppMeta>): AppMeta => ({
  slug: "a", name: "An app", status: "live", visibility: "org", owner_email: "other@example.test",
  updated_at: "2026-12-01T10:00:00Z", role: "use", live_version: 2, ...over,
});

const pkg = (over: Partial<PackageSummary>): PackageSummary => ({
  id: "p1", name: "Stock counts", status: "draft", live_version: null, updated_at: "2026-12-02T10:00:00Z", ...over,
});

const orgPkg = (over: Partial<OrgPackage>): OrgPackage => ({
  ...pkg({ live_version: 1 }), owner_email: "other@example.test", mine: false, action_calls: 0,
  action_calls_capped: false, last_error: null, ...over,
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the flag", () => {
  it("is off by default, and on only for the value 1", () => {
    expect(appStoreOn()).toBe(false);
    vi.stubEnv("NEXT_PUBLIC_STUDIO_STORE", "true");
    expect(appStoreOn()).toBe(false);
    vi.stubEnv("NEXT_PUBLIC_STUDIO_STORE", "1");
    expect(appStoreOn()).toBe(true);
  });

  it("an open request with no shell listening opens nothing", () => {
    expect(openAppStore(new EventTarget())).toBe(false);
  });

  it("an open request carries the section to land on (P2)", () => {
    vi.stubEnv("NEXT_PUBLIC_STUDIO_STORE", "1");
    const target = new EventTarget();
    const asked: Array<string | undefined> = [];
    const stop = listenForAppStore((section) => asked.push(section), target);
    expect(openAppStore(target, "aroh")).toBe(true);
    expect(openAppStore(target)).toBe(true);
    stop();
    expect(asked).toEqual(["aroh", undefined]);
  });

  it("the shell opens the store only while the flag is on", () => {
    const target = new EventTarget();
    const open = vi.fn();
    const stop = listenForAppStore(open, target);
    expect(openAppStore(target)).toBe(false);
    expect(open).not.toHaveBeenCalled();
    vi.stubEnv("NEXT_PUBLIC_STUDIO_STORE", "1");
    expect(openAppStore(target)).toBe(true);
    expect(open).toHaveBeenCalledTimes(1);
    stop();
    expect(openAppStore(target)).toBe(false);
    expect(APP_STORE_OPEN_EVENT).toBe("cc-app-store-open");
  });
});

describe("Installed: the publisher", () => {
  const manifest = parseManifest({
    version: "v1",
    contributions: {
      nav: [
        { key: "a", source: "org", install_id: "i1", needs_setup: false, href: "/zz-team", label: "Team app" },
        { key: "b", source: "private", install_id: "i2", needs_setup: false, href: "/zz-mine", label: "My app" },
        { key: "c", source: "group", install_id: "i3", needs_setup: false, href: "/zz-group", label: "Group app" },
      ],
    },
  });
  const builtIn = new Set(["/projects"]);
  it("names Aroh for a built-in app, Team for an org or group install, and You for a private one", () => {
    expect(installedPublisher({ href: "/projects" }, builtIn, manifest)).toBe("aroh");
    expect(installedPublisher({ href: "/zz-team" }, builtIn, manifest)).toBe("team");
    expect(installedPublisher({ href: "/zz-group" }, builtIn, manifest)).toBe("team");
    expect(installedPublisher({ href: "/zz-mine" }, builtIn, manifest)).toBe("you");
    expect(installedPublisher({ href: "/zz-unknown" }, builtIn, EMPTY_MANIFEST)).toBe("team");
  });
});

describe("From Aroh", () => {
  const templates = [{ id: "inventory", name: "Inventory", purpose: "Count stock" }];
  it("offers the starting point to a member who may build apps", () => {
    const [c] = arohCards(templates, true);
    expect(c.action).toEqual({ kind: "template", label: USE_AS_START, template: "inventory" });
    expect(c.publisher).toBe("aroh");
  });
  it("offers no action to a member without the right, and says why", () => {
    const [c] = arohCards(templates, false);
    expect(c.action).toEqual({ kind: "none", note: STORE_WORDS.arohNoBuild });
  });
  it("names an untitled template", () => {
    expect(arohCards([{ id: "x", name: "  ", purpose: "" }], true)[0].name).toBe("Untitled app");
  });
});

describe("From your team", () => {
  it("lists the live apps of other members, newest first, with Customize", () => {
    const cards = teamCards([
      app({ slug: "old", updated_at: "2026-11-01T00:00:00Z" }),
      app({ slug: "new", updated_at: "2026-12-05T00:00:00Z" }),
    ], EMPTY_MANIFEST, ME);
    expect(cards.map((c) => c.key)).toEqual(["app:new", "app:old"]);
    expect(cards[0].action).toEqual({ kind: "link", label: OPEN, href: "/build/apps/new" });
    expect(cards[0].customize).toBe("new");
  });

  it("leaves out the member's own apps, a draft of another member and an archived app", () => {
    const cards = teamCards([
      app({ slug: "mine", role: "own" }),
      app({ slug: "mine-by-mail", owner_email: "Member@Example.test" }),
      app({ slug: "draft", live_version: null }),
      app({ slug: "gone", status: "archived" }),
    ], EMPTY_MANIFEST, ME);
    expect(cards).toEqual([]);
  });

  // STORE-1 review P1-2: the shares of the installed claims, the same for an admin and a member.
  const shares = parseManifest({
    version: "v1",
    contributions: {
      nav: [
        { key: "/apps/p-org", source: "org", install_id: "i1", href: "/apps/p-org", label: "Demo unit loans", icon: "Boxes", feature: "studio" },
        { key: "/apps/p-group", source: "group", install_id: "i2", href: "/apps/p-group", label: "Field visits", feature: "studio" },
        { key: "/apps/p-private", source: "private", install_id: "i3", href: "/apps/p-private", label: "My copy", feature: "studio" },
        { key: "/projects", source: "system", install_id: null, href: "/projects", label: "Projects" },
      ],
    },
  });

  it("lists each org and group install of the claims with Open, and no private install or template copy", () => {
    const cards = teamCards(null, shares, ME, new Map([["p-org", "Lend a demo unit, and see when it comes back"]]), ["studio"]);
    expect(cards.map((c) => c.key)).toEqual(["install:/apps/p-org", "install:/apps/p-group"]);
    expect(cards[0]).toMatchObject({
      name: "Demo unit loans", publisher: "team", line: "Lend a demo unit, and see when it comes back",
      action: { kind: "link", label: OPEN, href: "/apps/p-org" },
    });
    // No purpose in the claim and none in a list: a true line, never two empty lines (review F3).
    expect(cards[1].line).toBe(STORE_WORDS.sharedNoPurpose);
    // Each card has the one action Open, and no card tells the member that an owner must install it.
    expect(cards.every((c) => c.action.kind === "link")).toBe(true);
  });

  it("is the same list for an admin and a member: the admin list of every package lists nothing here", () => {
    const src = (teamCards as unknown as { length: number }).length;
    expect(src).toBeGreaterThanOrEqual(3);
    // The function takes no admin list, so no private install of another member can show.
    expect(teamCards(null, EMPTY_MANIFEST, ME)).toEqual([]);
  });

  // Review F7: a member who shares an app sees it under "Built by you", not as the team's.
  it("leaves out an install of a package that the member owns", () => {
    const cards = teamCards(null, shares, ME, new Map(), ["studio"], new Set(["p-org"]));
    expect(cards.map((c) => c.key)).toEqual(["install:/apps/p-group"]);
  });

  it("leaves out an install whose feature the member does not hold", () => {
    expect(teamCards(null, shares, ME, new Map(), [])).toEqual([]);
  });

  it("shows an app once, and puts the installs before the Workshop apps", () => {
    const twice = parseManifest({ version: "v", contributions: { nav: [
      { key: "a", source: "org", install_id: "i1", href: "/apps/p1", label: "One" },
      { key: "b", source: "group", install_id: "i2", href: "/apps/p1", label: "One" },
    ] } });
    expect(teamCards([app({ slug: "w" })], twice, ME).map((c) => c.key)).toEqual(["install:/apps/p1", "app:w"]);
  });

  it("keeps a long name whole, for the card to wrap", () => {
    const long = "Purchase orders for the second warehouse in the north region";
    expect(teamCards([app({ name: long })], EMPTY_MANIFEST, ME)[0].name).toBe(long);
  });
});

describe("Built by you", () => {
  it("opens a live package, and sends a draft to the Studio IDE", () => {
    const cards = yourCards([
      pkg({ id: "live1", live_version: 3, updated_at: "2026-12-03T00:00:00Z" }),
      pkg({ id: "draft1" }),
    ], null, ME);
    expect(cards[0].action).toEqual({ kind: "link", label: OPEN, href: "/studio/package-preview?pkg=live1" });
    // P1-1: the purpose is the line, and the state sits in the foot.
    expect(cards[0].line).toBe("");
    expect(cards[0].state).toBe("Live, version 3");
    expect(cards[1].state).toBe(STORE_WORDS.draft);
    expect(cards[1].action).toEqual({ kind: "link", label: CONTINUE, href: "/studio/build?pkg=draft1" });
    expect(cards.every((c) => c.publisher === "you")).toBe(true);
  });

  it("adds the member's own Workshop apps, and no app of another member", () => {
    const cards = yourCards(null, [
      app({ slug: "mine", role: "own", live_version: null, description: "" }),
      app({ slug: "theirs" }),
    ], ME);
    expect(cards.map((c) => c.key)).toEqual(["app:mine"]);
    expect(cards[0].action).toEqual({ kind: "link", label: CONTINUE, href: "/build/apps/mine/edit" });
  });

  it("is empty with no read", () => {
    expect(yourCards(null, null, ME)).toEqual([]);
  });

  it("shows the purpose that the gateway sends, and never a claim of who can see a draft (P1-1, P3)", () => {
    const cards = yourCards([pkg({ id: "d", description: "  Count the stock in each room  " })], [
      app({ slug: "w", role: "own", live_version: null, description: "Book a room" }),
    ], ME);
    expect(cards.map((c) => c.line).sort()).toEqual(["Book a room", "Count the stock in each room"]);
    expect(cards.every((c) => c.state === STORE_WORDS.draft)).toBe(true);
    expect(JSON.stringify(cards)).not.toMatch(/Only you/);
  });
});

describe("the purpose of an installed package (P1-1)", () => {
  it("reads the id of an install href, and fills an empty line from a list the store read", () => {
    expect(packageIdOfHref("/apps/p-9")).toBe("p-9");
    expect(packageIdOfHref("/apps/p-9/x")).toBeNull();
    expect(packageIdOfHref("/projects")).toBeNull();
    const purposes = purposeById([pkg({ id: "p-9", description: "Track loans" })], [orgPkg({ id: "p-8", description: "" })]);
    expect(installLine("/apps/p-9", "", purposes)).toBe("Track loans");
    expect(installLine("/apps/p-9", "Its own note", purposes)).toBe("Its own note");
    expect(installLine("/apps/p-8", "", purposes, "aroh")).toBe("");
  });

  // Review F3: a plain member reads no package list, so a shared app had two empty lines.
  it("falls back to who the app is installed for, and never to an empty line for an install", () => {
    const none = new Map<string, string>();
    expect(installLine("/apps/p-8", "", none)).toBe(STORE_WORDS.sharedNoPurpose);
    expect(installLine("/apps/p-8", "", none, "team")).toBe(STORE_WORDS.sharedNoPurpose);
    expect(installLine("/apps/p-8", "", none, "you")).toBe(STORE_WORDS.privateNoPurpose);
    expect(installLine("/apps/p-8", "  ", none, "team")).toBe(STORE_WORDS.sharedNoPurpose);
  });

  it("shows the purpose that the nav claim carries as description, with no package list", () => {
    const m = parseManifest({ version: "v", contributions: { nav: [
      { key: "/apps/p-s", source: "org", install_id: "i1", href: "/apps/p-s", label: "Spares", feature: "studio",
        description: "Track the spare parts of each site." },
    ] } });
    expect(teamCards(null, m, ME, new Map(), ["studio"])[0].line).toBe("Track the spare parts of each site.");
  });
});

describe("the logo of a Studio package (STU-LOGO, task 5588)", () => {
  // Mutations, each red: drop `logo` from yourCards; drop the `logos` argument of teamCards; keep an empty stamp.
  const installs = parseManifest({
    version: "v1",
    contributions: {
      nav: [
        { key: "/apps/p-logo", source: "org", install_id: "i1", href: "/apps/p-logo", label: "Van checks", icon: "Truck", feature: "studio" },
        { key: "/apps/p-none", source: "org", install_id: "i2", href: "/apps/p-none", label: "Site notes", feature: "studio" },
      ],
    },
  });

  it("reads the stamp of each package that has one, and none for an empty stamp", () => {
    const logos = logoById([pkg({ id: "a", logo: "202612221030" }), pkg({ id: "b", logo: "" })], [orgPkg({ id: "c", logo: " 7 " })]);
    expect([...logos.entries()]).toEqual([["a", "202612221030"], ["c", "7"]]);
    expect(installLogo("/apps/a", logos)).toEqual({ pkg: "a", stamp: "202612221030" });
    expect(installLogo("/apps/b", logos)).toBeUndefined();
    expect(installLogo("/projects", logos)).toBeUndefined();
  });

  it("gives a card of the member's own package its logo, and a package with no logo none", () => {
    const cards = yourCards([pkg({ id: "with", logo: "202612221030", updated_at: "2026-12-03T00:00:00Z" }), pkg({ id: "without" })], null, ME);
    expect(cards[0].logo).toEqual({ pkg: "with", stamp: "202612221030" });
    expect(cards[1].logo).toBeUndefined();
    // The icon stays as the fallback of a picture that does not load.
    expect(cards[0].icon).toBe("Boxes");
  });

  it("gives an install card of the team the logo of its package, from a list the store already read", () => {
    const cards = teamCards(null, installs, ME, new Map(), ["studio"], new Set(), new Map([["p-logo", "5"]]));
    expect(cards.map((c) => [c.key, c.logo])).toEqual([
      ["install:/apps/p-logo", { pkg: "p-logo", stamp: "5" }],
      ["install:/apps/p-none", undefined],
    ]);
    expect(cards[0].icon).toBe("Truck");
    // With no list, as for a member who reads none, no card has a logo: the store draws as before.
    expect(teamCards(null, installs, ME, new Map(), ["studio"]).every((c) => c.logo === undefined)).toBe(true);
  });
});
