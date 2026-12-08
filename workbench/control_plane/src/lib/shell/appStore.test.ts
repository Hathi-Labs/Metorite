/**
 * STORE-1 (task 5573): the pure half of the app store and its flag.
 * `appStoreRender.test.ts` draws the components.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AppMeta } from "@/app/build/apps/lib/types";
import type { OrgPackage, PackageSummary } from "@/lib/studio/realDoor";
import {
  CONTINUE, OPEN, STORE_WORDS, USE_AS_START, arohCards, installedPublisher, teamCards, yourCards,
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
    ], null, ME);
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
    ], null, ME);
    expect(cards).toEqual([]);
  });

  it("adds the live packages of other members for an admin only, with no action", () => {
    const org = { admin: true, truncated: false, packages: [
      orgPkg({ id: "p-other" }),
      orgPkg({ id: "p-mine", mine: true }),
      orgPkg({ id: "p-draft", live_version: null }),
    ] };
    const cards = teamCards(null, org, ME);
    expect(cards.map((c) => c.key)).toEqual(["pkg:p-other"]);
    expect(cards[0].action).toEqual({ kind: "none", note: STORE_WORDS.orgOwnerInstalls });
    expect(cards[0].customize).toBeUndefined();
    // A member who is not an admin gets `admin: false` and no package (`listOrgPackages`).
    expect(teamCards(null, { admin: false, truncated: false, packages: [] }, ME)).toEqual([]);
  });

  it("keeps a long name whole, for the card to wrap", () => {
    const long = "Purchase orders for the second warehouse in the north region";
    expect(teamCards([app({ name: long })], null, ME)[0].name).toBe(long);
  });
});

describe("Built by you", () => {
  it("opens a live package, and sends a draft to the Studio IDE", () => {
    const cards = yourCards([
      pkg({ id: "live1", live_version: 3, updated_at: "2026-12-03T00:00:00Z" }),
      pkg({ id: "draft1" }),
    ], null, ME);
    expect(cards[0].action).toEqual({ kind: "link", label: OPEN, href: "/studio/package-preview?pkg=live1" });
    expect(cards[0].line).toBe("Live, version 3");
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
});
