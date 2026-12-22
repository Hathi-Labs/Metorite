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
 * 3. **From your team.** What is really shared with this member: each
 *    install of the organization or of a group in the member's installed
 *    claims (the package manifest), and the live App Workshop apps of other
 *    members that `GET /apps` gives. It is the same for an admin and a
 *    member. The admin list `?scope=org` carries no sign of a share, so it
 *    lists nothing here (STORE-1 review, P1-2).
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
import type { PackageSummary } from "@/lib/studio/realDoor";
import type { AppTemplate } from "@/lib/studio/templatesApi";
import { productName } from "@/lib/brand";
import { safeHref, type PackageManifest } from "./packageManifest";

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

/** The package and the stamp of a logo that a store card draws. */
export interface StoreLogo {
  pkg: string;
  stamp: string;
}

export interface StoreCard {
  key: string;
  name: string;
  /** What the app is for, in two lines under the name. Empty when nobody wrote it. */
  line: string;
  /** The state of an app of the member, such as "Draft", in the foot. Never the purpose. */
  state?: string;
  icon: string;
  publisher: Publisher;
  action: StoreAction;
  /**
   * The logo of a Studio package (STU-LOGO, task 5588): its id and the stamp of its picture. Only a package of the
   * member with a logo has it, and the card then draws `PackageLogo` in the place of `icon`, while the shell fact
   * `studio_logo` is on (`StoreCardLogo`).
   */
  logo?: StoreLogo;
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
  arohOff: `Ready apps from ${PRODUCT} are not on for your organization yet. They show here when Studio is on.`,
  arohNoBuild: "Ask an admin of your organization for the right to build apps, then you can use these.",
  teamEmpty: "No apps from your team yet. When a member installs an app for your team or your organization, it shows here.",
  youEmpty: "You have not built an app yet. The apps that you build in Studio show here.",
  youNoRead: "The apps that you build in Studio show here. Ask an admin of your organization to give you Studio.",
  communitySoon: "Coming soon. Apps that other companies share will show here.",
  readFailed: "This list did not load. Check your connection, then try again.",
  draft: "Draft",
  /** The line of a shared install whose claim carries no purpose (an install made before the purpose went in the claim). */
  sharedNoPurpose: "Installed for your team.",
  /** The line of a private install whose claim carries no purpose. */
  privateNoPurpose: "Installed for you.",
};

/** The state of a live app: its version. */
export const liveState = (version: number): string => `Live, version ${version}`;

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

const purpose = (text: string | null | undefined): string => (text ?? "").trim();

/** The id of the Studio package of an install href (`/apps/<id>`, `package_host/studio_app.py`). */
export function packageIdOfHref(href: string): string | null {
  const m = /^\/apps\/([^/?#]+)$/.exec(href);
  return m ? decodeURIComponent(m[1]) : null;
}

/**
 * The purpose of each package that a list the store already read gives, by
 * id. The Installed and team cards of an install fill an empty purpose from
 * it. It reads nothing.
 */
export function purposeById(...lists: ReadonlyArray<readonly PackageSummary[] | null | undefined>): Map<string, string> {
  const out = new Map<string, string>();
  for (const list of lists) for (const p of list ?? []) if (purpose(p.description)) out.set(p.id, purpose(p.description));
  return out;
}

/**
 * The stamp of the logo of each package that a list the store already read gives, by id (STU-LOGO, task 5588). A
 * package with no logo has no entry. It reads nothing. Only the member's own list (`GET /studio/packages`) carries
 * a stamp: the org list sends none, and gives a member who is no admin nothing. So an install of a colleague's
 * package keeps its icon until its install claim carries the stamp (PR 4774 review P1).
 */
export function logoById(...lists: ReadonlyArray<readonly PackageSummary[] | null | undefined>): Map<string, string> {
  const out = new Map<string, string>();
  for (const list of lists) for (const p of list ?? []) if (typeof p.logo === "string" && p.logo.trim()) out.set(p.id, p.logo.trim());
  return out;
}

/** The logo of an install href, when its package has one in `logos`. */
export function installLogo(href: string, logos: ReadonlyMap<string, string>): StoreLogo | undefined {
  const pkg = packageIdOfHref(href);
  const stamp = pkg ? logos.get(pkg) : undefined;
  return pkg && stamp ? { pkg, stamp } : undefined;
}

/**
 * The line of an install pane: its own note, else the purpose of its package.
 * The nav claim of a Studio app carries the purpose as `description` (STORE-1
 * review F3). An install made before that carries none, and a member who
 * cannot read the package lists has no other source. Then the line says who
 * the app is installed for, so it is never empty and never false.
 */
export function installLine(
  href: string,
  note: string | undefined,
  purposes: ReadonlyMap<string, string>,
  publisher: Publisher = "team",
): string {
  const own = purpose(note);
  if (own) return own;
  const id = packageIdOfHref(href);
  const found = (id && purposes.get(id)) || "";
  if (found) return found;
  return publisher === "you" ? STORE_WORDS.privateNoPurpose : publisher === "team" ? STORE_WORDS.sharedNoPurpose : "";
}

/**
 * "From your team": what is really shared with this member. First each
 * install of the organization or of a group in the member's installed claims,
 * in the order of the manifest. Then the live App Workshop apps of other
 * members, newest first. Each one opens. The rule is the same for an admin
 * and a member, and an app shows once. An install of a package that the
 * member owns (`own`, the ids of `GET /studio/packages`) is not from the
 * team: "Built by you" shows it (STORE-1 review F7).
 */
export function teamCards(
  apps: readonly AppMeta[] | null,
  manifest: PackageManifest,
  me: string,
  purposes: ReadonlyMap<string, string> = new Map(),
  features: readonly string[] = [],
  own: ReadonlySet<string> = new Set(),
): StoreCard[] {
  const cards: StoreCard[] = [];
  const seen = new Set<string>();
  for (const e of manifest.contributions.nav ?? []) {
    if ((e.source !== "org" && e.source !== "group") || e.installId === null) continue;
    const href = safeHref(e.payload.href);
    const label = typeof e.payload.label === "string" ? e.payload.label.trim() : "";
    const feature = e.payload.feature;
    if (!href || !label || seen.has(href)) continue;
    if (typeof feature === "string" && !features.includes(feature)) continue;
    const pkg = packageIdOfHref(href);
    if (pkg !== null && own.has(pkg)) continue;
    seen.add(href);
    const note = typeof e.payload.note === "string" ? e.payload.note : typeof e.payload.description === "string" ? e.payload.description : "";
    cards.push({
      key: `install:${href}`,
      name: label,
      line: installLine(href, note, purposes, "team"),
      icon: typeof e.payload.icon === "string" && e.payload.icon ? e.payload.icon : "Box",
      publisher: "team",
      action: { kind: "link", label: OPEN, href },
    });
  }
  const workshop: Array<StoreCard & { at: number }> = [];
  for (const a of apps ?? []) {
    if (isMine(a, me) || !a.live_version || a.status === "archived") continue;
    workshop.push({
      key: `app:${a.slug}`,
      name: a.name.trim() || "Untitled app",
      line: purpose(a.description),
      icon: "AppWindow",
      publisher: "team",
      action: { kind: "link", label: OPEN, href: `/build/apps/${encodeURIComponent(a.slug)}` },
      customize: a.slug,
      at: stamp(a.updated_at),
    });
  }
  return [...cards, ...workshop.sort((x, y) => y.at - x.at).map(({ at: _at, ...c }) => c)];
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
      line: purpose(p.description),
      state: live ? liveState(p.live_version as number) : STORE_WORDS.draft,
      icon: "Boxes",
      logo: typeof p.logo === "string" && p.logo.trim() ? { pkg: p.id, stamp: p.logo.trim() } : undefined,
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
      line: purpose(a.description),
      state: a.live_version ? liveState(a.live_version) : STORE_WORDS.draft,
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
