/**
 * The pure half of the app store (STORE-1, task 5573, `navigation_shell.md`
 * §3.2d). All apps draws the store while `NEXT_PUBLIC_STUDIO_STORE` is on
 * (`appStoreFlag.ts`). This module turns the answers of the existing routes
 * into cards. It draws nothing and reads nothing. Fence: `appStore.test.ts`.
 *
 * The sections, in order:
 *
 * 1. **Installed.** The built-in apps and the installed packages that the
 *    member holds, with the star. `AppLauncher.tsx` draws it from the same
 *    `launcherGroups` as before. This module gives each one its publisher.
 * 2. **From Aroh.** The templates of `GET /studio/templates`. Task 5554
 *    replaces them with apps that Mira built.
 * 3. **From your team.** The live App Workshop apps of other members that
 *    `GET /apps` gives this member, and, for an admin only, the live Studio
 *    packages of other members from `GET /studio/packages?scope=org`.
 * 4. **Built by you.** The Studio packages of the member (`GET
 *    /studio/packages`) and their own App Workshop apps.
 * 5. **Community.** Coming soon, with no card.
 *
 * Each card has one main action. The store shows only what a route already
 * gave this member, and it offers an action only to a member whose right
 * the route checks. A member without that right reads why.
 */
import type { AppMeta } from "@/app/build/apps/lib/types";
import type { NavPane } from "@/lib/nav";
import type { OrgPackages, PackageSummary } from "@/lib/studio/realDoor";
import type { AppTemplate } from "@/lib/studio/templatesApi";
import { productName } from "@/lib/brand";
import type { PackageManifest } from "./packageManifest";

/** The product name of this build (Aroh or Metorite). A screen never writes it as a literal (`test_brand_layer.py`). */
const PRODUCT = productName();

/** Who made an app. The badge of each card says it in one word. */
export type Publisher = "aroh" | "team" | "community" | "you";

export const PUBLISHER_LABEL: Record<Publisher, string> = {
  aroh: PRODUCT,
  team: "Team",
  community: "Community",
  you: "You",
};

/** The one main action of a card. */
export type StoreAction =
  /** A link: Open, or Continue building for a draft. */
  | { kind: "link"; label: string; href: string }
  /** `POST /studio/packages/from-template`: a private copy that the member owns. */
  | { kind: "template"; label: string; template: string }
  /** No action for this member. `note` says why. */
  | { kind: "none"; note: string };

export interface StoreCard {
  key: string;
  name: string;
  /** One line under the name. */
  line: string;
  icon: string;
  publisher: Publisher;
  action: StoreAction;
  /**
   * The App Workshop slug that "Customize" copies through `POST /apps/{slug}/fork`.
   * That route needs view access only, so each team app that `GET /apps` gave has it.
   */
  customize?: string;
}

export const OPEN = "Open";
export const CONTINUE = "Continue building";
export const USE_AS_START = "Use as a starting point";
export const CUSTOMIZE = "Customize";

/** The words of each section. One place, so a test can read them. */
export const STORE_WORDS = {
  title: "All apps",
  description: `Open your apps, and find more from ${PRODUCT} and your team.`,
  installed: "Installed",
  aroh: `From ${PRODUCT}`,
  team: "From your team",
  you: "Built by you",
  community: "Community",
  arohEmpty: `No ready apps from ${PRODUCT} yet. New ones show here.`,
  arohNoStudio: `Ready apps from ${PRODUCT} come with Studio. Ask an admin of your organization to give you Studio.`,
  arohNoBuild: "Ask an admin of your organization for the right to build apps, then you can use these.",
  teamEmpty: "No apps from your team yet. When a member shares an app with you, it shows here.",
  teamNoRead: "Apps that your team shares with you show in Installed, after the owner installs them for you.",
  youEmpty: "You have not built an app yet. The apps that you build in Studio show here.",
  youNoRead: "The apps that you build in Studio show here. Ask an admin of your organization to give you Studio.",
  communitySoon: "Coming soon. Apps that other companies share will show here.",
  readFailed: "This list did not load. Check your connection, then try again.",
  orgOwnerInstalls: "Its owner installs it for your team.",
};

/**
 * The publisher of an installed app. A built-in app is Aroh's. An install
 * of the org or of a group is the team's, and a private install is the
 * member's own. An unknown install reads as the team's.
 */
export function installedPublisher(pane: Pick<NavPane, "href">, builtIn: ReadonlySet<string>, manifest: PackageManifest): Publisher {
  if (builtIn.has(pane.href)) return "aroh";
  const entry = (manifest.contributions.nav ?? []).find((e) => e.payload.href === pane.href);
  return entry?.source === "private" ? "you" : "team";
}

/** "From Aroh": one card per template. Only a member who may build apps gets the action. */
export function arohCards(templates: readonly AppTemplate[], canBuild: boolean): StoreCard[] {
  return templates.map((t) => ({
    key: `tpl:${t.id}`,
    name: t.name.trim() || "Untitled app",
    line: t.purpose,
    icon: "LayoutTemplate",
    publisher: "aroh",
    action: canBuild
      ? { kind: "template", label: USE_AS_START, template: t.id }
      : { kind: "none", note: STORE_WORDS.arohNoBuild },
  }));
}

const stamp = (iso: string | null | undefined): number => {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? t : 0;
};

const isMine = (a: Pick<AppMeta, "role" | "owner_email">, me: string): boolean =>
  a.role === "own" || (!!me && a.owner_email.toLowerCase() === me);

function workshopLine(a: Pick<AppMeta, "description" | "live_version">): string {
  const d = (a.description ?? "").trim();
  if (d) return d;
  return a.live_version ? `Live, version ${a.live_version}` : "Draft. Only you can see it.";
}

/**
 * "From your team". A live App Workshop app of another member, newest
 * first, opens. A draft of another member is not for this member, so it
 * does not show. An admin also sees the live Studio packages of the other
 * members. The package page belongs to its owner, so that card has no action.
 */
export function teamCards(apps: readonly AppMeta[] | null, org: OrgPackages | null, me: string): StoreCard[] {
  const cards: Array<StoreCard & { at: number }> = [];
  for (const a of apps ?? []) {
    if (isMine(a, me) || !a.live_version || a.status === "archived") continue;
    cards.push({
      key: `app:${a.slug}`,
      name: a.name.trim() || "Untitled app",
      line: workshopLine(a),
      icon: "AppWindow",
      publisher: "team",
      action: { kind: "link", label: OPEN, href: `/build/apps/${encodeURIComponent(a.slug)}` },
      customize: a.slug,
      at: stamp(a.updated_at),
    });
  }
  if (org?.admin) {
    for (const p of org.packages) {
      if (p.mine || p.live_version == null) continue;
      cards.push({
        key: `pkg:${p.id}`,
        name: p.name.trim() || "Untitled app",
        line: p.owner_email ? `By ${p.owner_email}` : `Live, version ${p.live_version}`,
        icon: "Boxes",
        publisher: "team",
        action: { kind: "none", note: STORE_WORDS.orgOwnerInstalls },
        at: stamp(p.updated_at),
      });
    }
  }
  return cards.sort((x, y) => y.at - x.at).map(({ at: _at, ...c }) => c);
}

/** The href of a package in the Studio IDE (the same as `buildHref`). */
const ideHref = (id: string): string => `/studio/build?${new URLSearchParams({ pkg: id }).toString()}`;
/** The app page of a package (the same as `previewHref`). */
const appHref = (id: string): string => `/studio/package-preview?${new URLSearchParams({ pkg: id }).toString()}`;

/**
 * "Built by you": the Studio packages of the member and their own App
 * Workshop apps, newest change first. A live app opens. A draft opens where
 * the member builds it.
 */
export function yourCards(packages: readonly PackageSummary[] | null, apps: readonly AppMeta[] | null, me: string): StoreCard[] {
  const cards: Array<StoreCard & { at: number }> = [];
  for (const p of packages ?? []) {
    const live = p.live_version != null;
    cards.push({
      key: `pkg:${p.id}`,
      name: p.name.trim() || "Untitled app",
      line: live ? `Live, version ${p.live_version}` : "Draft. Only you can see it.",
      icon: "Boxes",
      publisher: "you",
      action: live
        ? { kind: "link", label: OPEN, href: appHref(p.id) }
        : { kind: "link", label: CONTINUE, href: ideHref(p.id) },
      at: stamp(p.updated_at),
    });
  }
  for (const a of apps ?? []) {
    if (!isMine(a, me) || a.status === "archived") continue;
    const slug = encodeURIComponent(a.slug);
    cards.push({
      key: `app:${a.slug}`,
      name: a.name.trim() || "Untitled app",
      line: workshopLine(a),
      icon: "AppWindow",
      publisher: "you",
      action: a.live_version
        ? { kind: "link", label: OPEN, href: `/build/apps/${slug}` }
        : { kind: "link", label: CONTINUE, href: `/build/apps/${slug}/edit` },
      at: stamp(a.updated_at),
    });
  }
  return cards.sort((x, y) => y.at - x.at).map(({ at: _at, ...c }) => c);
}
