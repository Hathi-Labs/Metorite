"use client";

/**
 * All apps (NS-2, `navigation_shell.md` §3.2). Every app the member holds, by
 * team, each with its purpose in one line.
 *
 * Why a list with purposes, and not a grid of icons. A new member does not
 * know what "People" or "Projects" holds here. Reading "Find a colleague,
 * their skills and who is out" is recognition, which is cheap, where guessing
 * from a name is recall, which is not. The groups keep the list short to scan:
 * at most four headings, a few apps under each.
 *
 * It reads `launcherGroups(visibleSections(...))`, so it shows nothing the
 * member does not hold (`launch_surface.md` §8.4).
 *
 * **The star says what the sidebar shows** (owner, 2026-10-11). A filled
 * star means that the app shows in the sidebar, under its own category. An
 * outline star means that it does not. The owner said "clicking the star",
 * so the star stays, and its tooltip and its name say what it does. The
 * star shows once the member's layout is known. Before that, a toggle would
 * write over a layout the shell has not read. The write shows at once and
 * goes back when the server refuses it (`saveShellPrefs`).
 *
 * `hint` is one line at the top. The sidebar's "Add apps" row opens this
 * dialog with it, so a member who came to add an app reads what to do.
 *
 * **The app store (STORE-1, task 5573, `navigation_shell.md` §3.2d).** With
 * `NEXT_PUBLIC_STUDIO_STORE` on, this dialog is the one app store. The apps
 * that the member holds are its first section, Installed, with the same star
 * and the same order. Each one is a card with its publisher. The other
 * sections (`AppStoreSections.tsx`) load only while the store is open. With
 * the flag off, the dialog draws what it drew before.
 *
 * STORE-2: the head row of the store ends with the one "Build an app" button
 * (`lib/studio/BuildAppButton.tsx`). A press draws `BuildAppPanel` in place
 * of the sections, in this one dialog. A path that opens a page closes it.
 */
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import type { NavPane, NavSection } from "@/lib/nav";
import { STORE_WORDS, installLine, installLogo, installedPublisher, logoById, purposeById } from "@/lib/shell/appStore";
import { STORE_ORG_KEY, STORE_PACKAGES_KEY, readStoreOrg, readStorePackages } from "@/lib/shell/appStoreReads";
import { canUseFeature } from "@/lib/access";
import { useCachedResource } from "@/lib/useCachedResource";
import { appStoreOn } from "@/lib/shell/appStoreFlag";
import { StoreCardBody, StoreCardFoot, storeCardFrame } from "@/lib/shell/AppStoreCard";
import BuildAppButton from "@/lib/studio/BuildAppButton";
import { BUILD_WORDS, buildPaths } from "@/lib/studio/buildAppEntry";
import { EMPTY_SHELL, canStar, isStarred, starBase, toggleStar } from "@/lib/shell/presets";
import { installNavPanes, mergeInstallNav, usePackageManifest } from "@/lib/shell/packageManifest";
import { isActive, launcherGroups } from "@/lib/shell/shellNav";
import { keepDroppedHidden, latestShell, saveShellPrefs, useShellPrefs } from "@/lib/shell/shellPrefs";

// Only the open store loads the sections under Installed.
const AppStoreSections = dynamic(() => import("./AppStoreSections"), { ssr: false });
// STORE-2: only a press of "Build an app" loads its panel.
const BuildAppPanel = dynamic(() => import("@/lib/studio/BuildAppDialog").then((m) => m.BuildAppPanel), { ssr: false });

/** Shown when the server did not keep a star. */
export const STAR_DROPPED = "This app could not be starred. It may have been removed. Reload the page.";

export default function AppLauncher({
  open,
  onClose,
  sections: held,
  pathname,
  hint,
  startAt,
}: {
  open: boolean;
  onClose: () => void;
  /** `visibleSections(...)` for this member. */
  sections: readonly NavSection[];
  pathname: string | null;
  /** One line at the top, for a member who came here to add an app. */
  hint?: string;
  /** The store section to show first, such as "aroh" from the Studio library (STORE-1 review, P2). */
  startAt?: string;
}) {
  // PKG-6b: the panes an install gives list here too, in "Apps". With the package host off, the list is
  // empty and the SAME array comes back. PKG-6c-2: an install pane has a star
  // too (`canStar`), and the stars run over the merged sections.
  const { access } = useAccess();
  const manifest = usePackageManifest();
  const sections = mergeInstallNav(held, installNavPanes(manifest, access.features));
  const groups = launcherGroups(sections);
  // STORE-1: read once, so a render never flips between the list and the store.
  const [store] = useState(() => appStoreOn());
  // STORE-2: the "Build an app" entry, for a member whose paths would not answer 403. Its panel
  // takes the place of the sections in this one dialog, so no dialog opens over the store.
  const build = buildPaths(store, access.features);
  const canBuild = build.show;
  const [building, setBuilding] = useState(false);
  // A 404 of the folder routes: the organization does not have the upload.
  const [uploadOff, setUploadOff] = useState(false);
  // The purpose of an installed package, from the lists that the store sections read with the
  // same keys, so no request is added (STORE-1 review, P1-1).
  const studioHeld = store && open && canUseFeature(access, "studio");
  const myPackages = useCachedResource(studioHeld ? STORE_PACKAGES_KEY : null, readStorePackages);
  const orgPackages = useCachedResource(studioHeld ? STORE_ORG_KEY : null, readStoreOrg);
  const purposes = purposeById(myPackages.data, orgPackages.data?.packages);
  // STU-LOGO (task 5588): the logo of an installed package of the member, from the same read. The org list carries
  // no stamp (PR 4774 review P1).
  const logos = logoById(myPackages.data);
  // Land on a section when the page that opened the store asked for one.
  useEffect(() => {
    if (!open || !startAt || building) return;
    let tries = 0;
    const t = window.setInterval(() => {
      const el = document.querySelector(`[data-store-section="${CSS.escape(startAt)}"]`);
      if (el || ++tries > 20) window.clearInterval(t);
      // Only the store's own box scrolls (scrollWithin.ts). scrollIntoView would move each scrolling ancestor.
      const box = el?.closest<HTMLElement>("[data-app-store]");
      if (el && box) box.scrollTo({ top: box.scrollTop + el.getBoundingClientRect().top - box.getBoundingClientRect().top });
    }, 100);
    return () => window.clearInterval(t);
  }, [open, startAt, building]);
  const closeStore = () => {
    setBuilding(false);
    onClose();
  };
  const builtIn = new Set(held.flatMap((s) => s.items.map((p) => p.href)));
  // ⚠️ Focus the app the member is in, else the first app. Without this the
  // dialog focuses its first tabbable, the header's Close button, and Enter
  // shuts the dialog with no app opened (review of NS-2, 2026-10-09).
  const shown = groups.flatMap((g) => g.items);
  // The store opens at its top, on the first app. Focus on the current app scrolled a phone
  // 726 px down, past the head row (STORE-1 review, P2). The base keeps its focus rule.
  const focusHref = (store ? shown[0] : (shown.find((p) => isActive(pathname, p.href)) ?? shown[0]))?.href;
  const focusRef = useRef<HTMLAnchorElement | null>(null);
  const shell = useShellPrefs();
  const ready = shell.enabled && shell.stored !== undefined;
  const [starError, setStarError] = useState<string | null>(null);
  const toggle = (href: string) => {
    setStarError(null);
    // The latest value, not this render's: two quick clicks must both land.
    const base = starBase({ ...EMPTY_SHELL, ...(latestShell() ?? shell.stored) }, shell.layout);
    const next = { ...base, ...toggleStar(base, sections, href) };
    const wantStar = next.pins.includes(href);
    saveShellPrefs(next).then(
      (saved) => {
        // The server drops a stale or foreign install href in silence, so read
        // its answer and not our guess (PKG-6c-1 review).
        if (wantStar && !(saved.pins ?? []).includes(href)) {
          keepDroppedHidden(saved, href);
          setStarError(STAR_DROPPED);
        }
      },
      () => setStarError("Your sidebar was not saved. Try again."),
    );
  };
  const tile = (p: NavPane) => {
    const here = isActive(pathname, p.href);
    const starrable = ready && canStar(p);
    const shown = starrable && isStarred(shell.layout, sections, p.href);
    return (
      <li key={p.href} className="relative">
        {store ? (
          <Link
            ref={p.href === focusHref ? focusRef : undefined}
            href={p.href}
            onClick={onClose}
            aria-current={here ? "page" : undefined}
            data-store-card={p.href}
            className={storeCardFrame(here)}
          >
            <StoreCardBody icon={p.icon} name={p.label} line={builtIn.has(p.href) ? (p.blurb ?? p.note) : installLine(p.href, p.blurb ?? p.note, purposes, installedPublisher(p, builtIn, manifest))} padEnd={starrable} logo={builtIn.has(p.href) ? undefined : installLogo(p.href, logos)} />
            <StoreCardFoot publisher={installedPublisher(p, builtIn, manifest)}>
              <span className="text-xs font-medium text-primary">Open</span>
            </StoreCardFoot>
          </Link>
        ) : (
        <Link
          ref={p.href === focusHref ? focusRef : undefined}
          href={p.href}
          onClick={onClose}
          aria-current={here ? "page" : undefined}
          className={`flex h-full items-start gap-3 rounded-lg border px-3 py-2.5 tech-transition ${starrable ? "pr-10" : ""} ${
            here
              ? "border-primary/40 bg-primary/10"
              : "border-border hover:border-primary/30 hover:bg-secondary"
          }`}
        >
          <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
            <Icon name={p.icon} size={16} />
          </span>
          <span className="min-w-0">
            <span className="block text-sm font-medium text-foreground">{p.label}</span>
            <span className="block break-words text-xs leading-snug text-muted-foreground">
              {p.blurb ?? p.note}
            </span>
          </span>
        </Link>
        )}
        {/* A sibling of the link, never inside it: a button in a
            link is two controls in one, and a click on the star
            must not open the app. */}
        {/* ⚠️ The wrapper places the star. `.cc-control` sets its
            own `position`, which beats an `absolute` class on
            the button, and the star then drew under the tile. */}
        {starrable && (
          <span className="absolute right-2 top-2">
            <Button
              variant="ghost"
              size="icon-xs"
              aria-pressed={shown}
              aria-label={shown ? `Hide ${p.label} from sidebar` : `Show ${p.label} in sidebar`}
              title={shown ? "Shown in sidebar" : "Show in sidebar"}
              onClick={() => toggle(p.href)}
              data-testid="launcher-star"
            >
              <Icon
                name="Star"
                size={14}
                className={shown ? "fill-current text-primary" : "text-muted-foreground"}
              />
            </Button>
          </span>
        )}
      </li>
    );
  };
  const noApps = (
    <p className="text-sm text-muted-foreground">
      You have no apps yet. An admin of your organization chooses them.{" "}
      <Link href="/people/access" onClick={onClose} className="text-primary underline-offset-2 hover:underline">
        See what you can open
      </Link>
    </p>
  );
  const hintLine = (
    <p className="text-sm text-muted-foreground" data-testid="launcher-hint">
      <Icon name="Star" size={14} className="mr-1.5 inline-block align-[-2px] text-primary" />
      {hint}
    </p>
  );
  const starAlert = starError && (
    <p role="alert" className="text-xs text-destructive">
      {starError}
    </p>
  );
  if (store) {
    return (
      <Modal
        open={open}
        onClose={closeStore}
        initialFocus={focusHref && !building ? focusRef : undefined}
        title={building ? BUILD_WORDS.title : STORE_WORDS.title}
        description={building ? BUILD_WORDS.description : STORE_WORDS.description}
        icon={building ? "Hammer" : "LayoutGrid"}
        size={building ? "xl" : "4xl"}
        placement="top"
      >
        {building ? (
          <div className="max-h-[75vh] overflow-y-auto p-4" data-testid="app-launcher" data-app-store="" data-store-building="">
            <BuildAppPanel
              paths={{ ...build, upload: build.upload && !uploadOff }}
              onLeave={closeStore}
              onUploadOff={() => setUploadOff(true)}
              onExit={() => setBuilding(false)}
              focusOnMount
            />
          </div>
        ) : (
        <div className="flex max-h-[75vh] flex-col gap-6 overflow-y-auto p-4" data-testid="app-launcher" data-app-store="">
          {/* The head row. The one "Build an app" button sits at its end (STORE-2). */}
          {(hint || starError || canBuild) && (
            <div className="flex flex-wrap items-start justify-between gap-3" data-store-head="">
              <div className="flex min-w-0 flex-col gap-1">
                {hint && hintLine}
                {starAlert}
              </div>
              {canBuild && (
                <div className="ml-auto shrink-0">
                  <BuildAppButton onOpen={() => setBuilding(true)} />
                </div>
              )}
            </div>
          )}
          <section aria-labelledby="store-installed" data-store-section="installed">
            <h3 id="store-installed" className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              {STORE_WORDS.installed}
            </h3>
            {groups.length === 0 ? noApps : (
              <div className="flex flex-col gap-3">
                {groups.map((g) => (
                  <div key={g.id} role="group" aria-labelledby={`launcher-${g.id}`}>
                    <h4 id={`launcher-${g.id}`} className="mb-1.5 text-xs font-medium text-muted-foreground">
                      {g.label}
                    </h4>
                    <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">{g.items.map(tile)}</ul>
                  </div>
                ))}
              </div>
            )}
          </section>
          {open && <AppStoreSections onClose={closeStore} />}
        </div>
        )}
      </Modal>
    );
  }
  return (
    <Modal
      open={open}
      onClose={onClose}
      initialFocus={focusHref ? focusRef : undefined}
      title="All apps"
      description="Everything you can open here, and what each one is for."
      icon="LayoutGrid"
      size="2xl"
      placement="top"
    >
      {/* The body pads itself, as every Modal body does (TaskSettingsModal). */}
      <div className="flex max-h-[70vh] flex-col gap-5 overflow-y-auto p-4" data-testid="app-launcher">
        {groups.length === 0 && noApps}
        {hint && groups.length > 0 && hintLine}
        {starAlert}
        {groups.map((g) => (
          <section key={g.id} aria-labelledby={`launcher-${g.id}`}>
            <h3
              id={`launcher-${g.id}`}
              className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground"
            >
              {g.label}
            </h3>
            <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">{g.items.map(tile)}</ul>
          </section>
        ))}
      </div>
    </Modal>
  );
}
