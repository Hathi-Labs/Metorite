"use client";

/**
 * /studio — the AI Studio library (`specs/ai_studio.md` §13, §14 A1 + E1).
 *
 * One library of apps, workflows and skills. A kind filter narrows it, and
 * the choice lives in the URL (`?kind=apps|workflows|skills`). Module Studio
 * is a second tab (`?tab=modules`).
 *
 * The page owns the one page heading, through `AppTopBar`. The sections under it
 * head themselves with an `<h2>`. The Apps section shows only to a member who
 * holds `build.apps`. The Workflows pill, the Workflows section and the Module
 * Studio tab show only to a member who holds `workflows`, because their API
 * keeps that feature (J1-1). The Module Studio tab also needs the org's
 * switch `MODULE_RUN_ORGS`, which the shell read says as `module_runs`
 * (STU-Q15a). `studioLibraryView` decides all of it. The Skills
 * section reads the list of the skill creator
 * (STU-F2b). An org outside `STUDIO_ORGS` gets 404, and then that section
 * keeps a plain empty state, with no button and no error.
 *
 * "Studio settings" in the bar links to `/studio/settings`, the card "Who can
 * write code" (J7-UI). The link shows for every member, and the page says in
 * plain words when the member has no right.
 *
 * STORE-1 (task 5573): with `NEXT_PUBLIC_STUDIO_STORE` on, the ready apps
 * leave this page for the one app store (All apps), and a "Browse the app
 * store" row takes their place. Off, the page is as it was.
 *
 * Data:  apps       GET /api/apps       (AppsGallery)
 *        workflows  GET /api/workflows  (WorkflowsGallery)
 *        skills     GET /api/studio/skills (SkillsGallery)
 *        modules    /api/workflows/modules* (ModuleStudio)
 */

import { Suspense, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { useAccess } from "@/components/AccessProvider";
import { useViewMode } from "@/components/ViewModeProvider";
import { useToast } from "@/components/ui/Toast";
import { usePhoneBar } from "@/lib/shell/phoneBarEvent";
import { startApp } from "@/lib/studio/startApp";
import { AppTopBar } from "@/components/AppTopBar";
import FilterPills from "@/components/FilterPills";
import Button from "@/components/ui/Button";
import Tabs from "@/components/Tabs";
import ModuleStudio from "@/app/workflows/components/ModuleStudio";
import { useLiveRefresh } from "@/lib/liveRefresh";
import { useModuleRunsOn } from "@/lib/shell/shellPrefs";
import { studioLibraryView, type StudioKind } from "@/lib/studio/library";
import { appStoreOn } from "@/lib/shell/appStoreFlag";
import { shellNavOn } from "@/lib/shell/shellNav";
import AppsGallery from "./components/AppsGallery";
import ReadyApps from "./components/ReadyApps";
import StoreLink from "./components/StoreLink";
import SkillsGallery from "./components/SkillsGallery";
import ToolGapsPanel from "./components/ToolGaps";
import WorkflowsGallery from "./components/WorkflowsGallery";

/** The raised panel every library section sits on (DESIGN_SYSTEM §3 `bg-card`). */
const PANEL = "rounded-xl border border-border bg-card overflow-hidden shrink-0";

function StudioLibrary() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const { access } = useAccess();
  const moduleRuns = useModuleRunsOn();
  // An app or skill that the assistant saves in chat shows with no reload: the
  // bumped key remounts each gallery, and each one reads its list again.
  const [librarySeq, setLibrarySeq] = useState(0);
  useLiveRefresh(() => setLibrarySeq((n) => n + 1), "studio");

  // STORE-1: read once, so the page never flips between the two shapes.
  const [store] = useState(() => appStoreOn());
  // The store lives in the shell nav's launcher. With that nav off, nothing would open, so the
  // ready apps stay on this page (STORE-1 review, P3).
  const [storeLink] = useState(() => store && shellNavOn());
  const view = studioLibraryView(access, params.get("kind"), params.get("tab"), moduleRuns);

  function go(next: { kind?: StudioKind; tab?: string }) {
    const q = new URLSearchParams(params.toString());
    if (next.kind !== undefined) {
      if (next.kind === "all") q.delete("kind");
      else q.set("kind", next.kind);
    }
    if (next.tab !== undefined) {
      if (next.tab === "library") q.delete("tab");
      else q.set("tab", next.tab);
    }
    const qs = q.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname);
  }

  // The phone bar (MOB-12): Library and Modules are the two tabs of the page,
  // and New app starts a chat. The bar holds all three on a phone.
  const { isMobile } = useViewMode();
  // The bar's New app tab has no button to show a failure on, so a toast
  // says what happened and what to do (the gallery shows the same words).
  const toast = useToast();
  usePhoneBar({
    active: view.tab === "modules" ? "studio-modules" : "studio-library",
    // With no Module Studio, Library is the only place, so its tab has no use.
    hide: view.tabs.length > 1 ? [] : ["studio-library"],
  });
  useEffect(() => {
    const h = (e: Event) => {
      const tab = (e as CustomEvent<string>).detail;
      if (tab === "studio-library") go({ tab: "library" });
      else if (tab === "studio-modules") go({ tab: "modules" });
      else if (tab === "studio-new") {
        void startApp("", (url) => router.push(url)).then((r) => {
          if (r && !r.ok) toast.show({ key: "studio-new-app", variant: "error", title: r.message });
        });
      }
    };
    window.addEventListener("cc-mobile-nav", h);
    return () => window.removeEventListener("cc-mobile-nav", h);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `go` reads the address and the router
  }, [params, pathname]);

  return (
    <div className="flex flex-col h-full">
      <AppTopBar
        title="Studio"
        subtitle="Apps, workflows and skills in one library"
        actions={<Button href="/studio/settings" variant="ghost" size="sm" icon="Settings">Studio settings</Button>}
      />

      {view.tabs.length > 1 && !isMobile && (
        <Tabs tabs={view.tabs} activeTab={view.tab} onTabChange={(id) => go({ tab: id })} />
      )}

      {view.tab === "modules" ? (
        <ModuleStudio />
      ) : (
        <>
          <FilterPills
            items={view.kindItems}
            activeId={view.activeKind}
            onChange={(id) => go({ kind: id as StudioKind })}
          />
          <div className="flex-1 overflow-y-auto p-3 sm:p-4 flex flex-col gap-3 sm:gap-4">
            {view.showApps && (storeLink ? <StoreLink /> : <ReadyApps key={`ready-${librarySeq}`} />)}
            {view.showApps && <div key={`apps-${librarySeq}`} className={PANEL}><AppsGallery wrapNames={store} /></div>}
            {view.showWorkflows && <div key={`workflows-${librarySeq}`} className={PANEL}><WorkflowsGallery /></div>}
            {view.showSkills && <div key={`skills-${librarySeq}`} className={PANEL}><SkillsGallery /></div>}
            {view.activeKind === "all" && <ToolGapsPanel key={`gaps-${librarySeq}`} className={PANEL} />}
          </div>
        </>
      )}
    </div>
  );
}

export default function StudioPage() {
  return (
    <Suspense fallback={null}>
      <StudioLibrary />
    </Suspense>
  );
}
