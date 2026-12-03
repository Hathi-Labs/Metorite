"use client";

/**
 * /knowledge — the Knowledge app's frame (WS-61 KB-2a, `knowledge_base.md`
 * §11 and §11.1).
 *
 * The layout owns three things for every Knowledge route:
 *
 *   1. The app bar, with the name as the app's one `<h1>` (AGENTS.md rule
 *      11). The rail toggle, the space on screen as the subtitle, New page,
 *      and the Search tool (KB-3b). The view switch is not built yet.
 *   2. The rail of `RailRow`s: Search, Spaces, each space, and the open
 *      space's page tree (`components/KnowledgeRail.tsx`). On a phone it
 *      opens in the shell's drawer from the title, as the CRM's views do.
 *      A row's `+` and its New sub-page open the one New page form here,
 *      and its Archive asks here first (KB-2e).
 *   3. The first-open phase, decided by the FIRST `GET /knowledge/spaces` and
 *      by nothing else (`lib/phase.ts`). A 404 is the off state, and a 403
 *      is "no feature". A 404 on one page is never "off".
 *
 * It mounts no ⌘K listener, no palette, no bell and no assistant rail. The
 * shell owns those (`AGENTS.md` rule 10, `seams.test.ts`). The job
 * "Write a page" (KB-12) arrives as `?do=write-page`, and `ShellJob` opens
 * the New page form through the leave guard. The form saves nothing by itself.
 *
 * KC-8b: the rail gets a Directories group, one row for each type that
 * `GET /knowledge/entity-types` answers. A 404, a 403 or a network error
 * hides the group and shows nothing else. The open directory keeps its row,
 * even when its type has emptied.
 *
 * KB-9a: a manager of Knowledge (`knowledge:manage`) gets the Gaps row in the
 * rail when the gaps read answers. A New page made from a gap marks the gap
 * answered with the new page, after the page is made.
 *
 * KC-1b: every member gets the Sources row when the sources read answers (a
 * 404 hides it). The Google return lands HERE, on `/knowledge`, with
 * `?source_connected=google_drive` or `?source_error=<code>`. The layout shows
 * one toast, then replaces the address with `/knowledge/sources`, so a reload
 * does not show the toast again.
 */

import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { AppTopBar } from "@/components/AppTopBar";
import { useAccess } from "@/components/AccessProvider";
import { useMobileDrawer } from "@/components/AppShell";
import { usePhoneBar, useSheetTab } from "@/lib/shell/phoneBarEvent";
import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useViewMode } from "@/components/ViewModeProvider";
import { hasCapability } from "@/lib/access";
import { invalidate } from "@/lib/dataCache";
import { useLiveRefresh } from "@/lib/liveRefresh";
import { railClass, useRailFold } from "@/lib/railFold";
import { ShellJob } from "@/lib/shell/doJob";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  KnowledgeContext,
  type LeaveGuard,
  type NewPageAsk,
  type PageFocus,
} from "./components/KnowledgeContext";
import KnowledgeRail, { type SubPageParent } from "./components/KnowledgeRail";
import AddEntityDialog from "./components/AddEntityDialog";
import NewPageDialog from "./components/NewPageDialog";
import SpaceDialog from "./components/SpaceDialog";
import { usePendingCount } from "./components/useProposals";
import { withPendingMe } from "./lib/labels";
import { KNOWLEDGE_CACHE, KnowledgeError, SPACES_KEY, archivePage, listSpaces } from "./lib/api";
import {
  ENTITY_TYPES,
  ENTITY_TYPES_KEY,
  directoryHref,
  directoryTypeOf,
  listEntityTypes,
  type CreatableType,
  type EntityType,
} from "./lib/entities";
import { canAddEntity } from "./lib/entityForm";
import {
  GAPS_KEY,
  KNOWLEDGE_GAPS,
  MANAGE_CAPABILITY,
  gapCount,
  listGaps,
  markGapAnswered,
  type GapList,
} from "./lib/gaps";
import {
  KNOWLEDGE_SOURCES,
  SOURCES_KEY,
  SOURCE_CONNECTED_PARAM,
  SOURCE_ERROR_PARAM,
  listSources,
  returnMessage,
  sourceCount,
  type SourceList,
} from "./lib/sources";
import {
  KNOWLEDGE_MAINTENANCE,
  MAINTENANCE_KEY,
  expiredCount,
  listMaintenance,
  type MaintenanceList,
} from "./lib/maintenance";
import type { PageSummary, Space } from "./lib/types";
import { KNOWLEDGE_HOME, KNOWLEDGE_REVIEW, KNOWLEDGE_SEARCH, pageHref, pageIdOf, spaceHref } from "./lib/links";
import {
  KNOWLEDGE_OFF_TITLE,
  LOAD_FAILED_BODY,
  LOAD_FAILED_TITLE,
  NO_FEATURE_BODY,
  NO_FEATURE_TITLE,
  SIGNED_OUT_BODY,
  SIGNED_OUT_TITLE,
  signInAgainHref,
  spacesPhase,
  spacesRefusal,
  type SpacesRead,
} from "./lib/phase";
import { SEARCH_INPUT_ID } from "./lib/search";
import { productName } from "@/lib/brand";

/** The spaces read. A 404 or a 403 is a state the page explains, not an error. */
async function readSpaces(): Promise<SpacesRead> {
  try {
    return { kind: "spaces", spaces: await listSpaces() };
  } catch (err) {
    const refusal = spacesRefusal(err);
    if (refusal) return refusal;
    throw err;
  }
}

/** The bar and the body of a state with no rail: loading, off, no feature. */
const NO_RAIL_TABS = ["knowledge-rail", "knowledge-search", "knowledge-new-page"];

function Frame({ children }: { children: ReactNode }) {
  // No rail is mounted in these states, so nothing answers the three tabs of
  // the phone bar. The bar hides them rather than draw a dead tap (MOB-12).
  usePhoneBar({ hide: NO_RAIL_TABS });
  return (
    <div className="flex h-full min-h-0 flex-col bg-background">
      <AppTopBar title="Knowledge" />
      <div className="flex min-h-0 flex-1 flex-col overflow-auto">{children}</div>
    </div>
  );
}

function Loading() {
  return (
    <Frame>
      <div className="mx-auto w-full max-w-3xl p-6">
        <SkeletonRows count={4} />
      </div>
    </Frame>
  );
}

export default function KnowledgeLayout({ children }: { children: ReactNode }) {
  // `useSearchParams` needs a boundary of its own, or the route renders
  // nothing on the server. The fallback draws the bar, so the one `<h1>` is
  // there from the first paint.
  return (
    <Suspense fallback={<Loading />}>
      <KnowledgeShell>{children}</KnowledgeShell>
    </Suspense>
  );
}

function KnowledgeShell({ children }: { children: ReactNode }) {
  const read = useCachedResource<SpacesRead>(SPACES_KEY, readSpaces);
  const phase = spacesPhase(read);
  // Task #124: the assistant proposed a page or an edit. Drop the app's whole
  // cache family. Every reader on screen (spaces, trees, the open page, the
  // review queue) is a `useCachedResource`, so each one re-reads by itself.
  useLiveRefresh(() => invalidate(KNOWLEDGE_CACHE), "knowledge");

  if (phase === "loading") return <Loading />;
  if (phase === "off") {
    return (
      <Frame>
        <EmptyState icon="PowerOff" message={KNOWLEDGE_OFF_TITLE} />
      </Frame>
    );
  }
  if (phase === "no-feature") {
    return (
      <Frame>
        <EmptyState icon="Lock" message={NO_FEATURE_TITLE} hint={NO_FEATURE_BODY} />
      </Frame>
    );
  }
  if (phase === "signed-out") {
    // A 401 from the BFF: nobody is signed in any more. A full navigation,
    // because the sign-in page is outside this app (fix round 1, P3-d).
    return (
      <Frame>
        <EmptyState
          icon="LogIn"
          message={SIGNED_OUT_TITLE}
          hint={SIGNED_OUT_BODY}
          action={{
            label: "Sign in again",
            icon: "LogIn",
            onClick: () =>
              window.location.assign(signInAgainHref(window.location.pathname + window.location.search)),
          }}
        />
      </Frame>
    );
  }
  if (phase === "error" || read.data?.kind !== "spaces") {
    return (
      <Frame>
        <EmptyState
          icon="CloudOff"
          message={LOAD_FAILED_TITLE}
          hint={LOAD_FAILED_BODY}
          action={{ label: "Try again", icon: "RefreshCw", onClick: read.refresh }}
        />
      </Frame>
    );
  }
  return <KnowledgeReady realSpaces={read.data.spaces}>{children}</KnowledgeReady>;
}

function KnowledgeReady({ realSpaces, children }: { realSpaces: Space[]; children: ReactNode }) {
  // KB-2s: "My notes" shows from the first open, before the `me` row exists.
  const spaces = useMemo(() => withPendingMe(realSpaces), [realSpaces]);
  const pathname = usePathname() ?? KNOWLEDGE_HOME;
  const searchParams = useSearchParams();
  const router = useRouter();
  const { isMobile } = useViewMode();
  const { open: openDrawer, close: closeDrawer, isOpen: drawerOpen, shows: drawerShows } = useMobileDrawer();
  const [sheetTab, markSheetTab] = useSheetTab(drawerOpen, drawerShows);
  const rail = useRailFold();

  const [focus, setFocus] = useState<PageFocus | null>(null);
  const [ask, setAsk] = useState<NewPageAsk | null>(null);
  const [adding, setAdding] = useState<CreatableType | null>(null);
  const [makingSpace, setMakingSpace] = useState(false);
  const [archiving, setArchiving] = useState<PageSummary | null>(null);
  const [archiveBusy, setArchiveBusy] = useState(false);
  const toast = useToast();

  const pageId = pageIdOf(pathname);
  const atHomePath = pathname === KNOWLEDGE_HOME;
  const atSearch = pathname === KNOWLEDGE_SEARCH;
  const atReview = pathname === KNOWLEDGE_REVIEW;
  const reviewCount = usePendingCount();

  const atGaps = pathname === KNOWLEDGE_GAPS;

  // KB-9a: the Gaps row, for a manager of Knowledge. The read is the Gaps
  // view's own key, so the view and the count share one answer. Gaps off for
  // the org (`off`, a 404) hide the row.
  const { access } = useAccess();
  const manager = hasCapability(access, MANAGE_CAPABILITY);
  const gapsRead = useCachedResource<GapList>(manager ? GAPS_KEY : null, listGaps);
  const showGaps = (manager && gapsRead.data?.scope === "org" && !gapsRead.data.off) || atGaps;
  // KB-AI-4: the Maintenance row, for a manager. It has no flag, so the row
  // shows when the read answers. A refusal or an error hides it.
  const atMaintenance = pathname === KNOWLEDGE_MAINTENANCE;
  const maintenanceRead = useCachedResource<MaintenanceList>(manager ? MAINTENANCE_KEY : null, listMaintenance);
  const showMaintenance = (manager && Boolean(maintenanceRead.data)) || atMaintenance;


  // KC-1b: the Sources row, for every member, when the sources read answers.
  // The Sources view reads the same key, so the row and the view share one answer.
  const atSources = pathname === KNOWLEDGE_SOURCES;
  const sourcesRead = useCachedResource<SourceList>(SOURCES_KEY, listSources);
  const showSources = (sourcesRead.data !== undefined && !sourcesRead.data.off) || atSources;

  // KC-1b: the return of the Google consent. Once: the toast, a fresh read,
  // and the address of the Sources view without the query.
  const connectedParam = searchParams.get(SOURCE_CONNECTED_PARAM);
  const errorParam = searchParams.get(SOURCE_ERROR_PARAM);
  const returnHandled = useRef(false);
  useEffect(() => {
    if (returnHandled.current || (!connectedParam && errorParam === null)) return;
    returnHandled.current = true;
    if (connectedParam === "google_drive") {
      toast.show({
        key: "kb-source-return",
        title: `Google Drive connected. ${productName()} is reading your folders.`,
      });
    } else {
      toast.show({
        key: "kb-source-return",
        variant: "error",
        title: returnMessage(errorParam),
      });
    }
    invalidate(KNOWLEDGE_CACHE);
    router.replace(KNOWLEDGE_SOURCES);
  }, [connectedParam, errorParam, router, toast]);
  const spaceParam = atHomePath ? searchParams.get("space") : null;
  const selectedSpaceId = pageId ? (focus?.pageId === pageId ? focus.spaceId : null) : spaceParam;
  const selectedSpace = spaces.find((s) => s.id === selectedSpaceId) ?? null;

  // KC-8b: the Directories group. Any failure of the read hides it.
  const typesRead = useCachedResource<EntityType[]>(ENTITY_TYPES_KEY, listEntityTypes);
  const openType = directoryTypeOf(pathname);
  const directoryTypes = useMemo(() => {
    const seen = new Set<EntityType>(typesRead.data ?? []);
    if (openType) seen.add(openType);
    return ENTITY_TYPES.filter((t) => seen.has(t));
  }, [typesRead.data, openType]);

  const setPageFocus = useCallback((next: PageFocus | null) => setFocus(next), []);
  const openNewPage = useCallback((next?: NewPageAsk) => setAsk(next ?? {}), []);
  // KC-8d: the Add a product / Add a topic acts. A member with no writable
  // space gets none of them: not in the rail, not in a directory.
  // A refused types read (404, 403, a network error) means the entity feature
  // is not there for this member, so a POST would fail: every act hides with
  // the group (KC-8b). An EMPTY answer is a success, and the acts show.
  const typesAnswered = typesRead.data !== undefined;
  const canAdd = useMemo(() => canAddEntity(spaces) && typesAnswered, [spaces, typesAnswered]);
  const openAddEntity = useCallback((type: CreatableType) => setAdding(type), []);

  // The one leave guard (fix round 1, P1). A dirty page registers it, and
  // every way out of the page asks through `requestLeave` first.
  const guard = useRef<LeaveGuard | null>(null);
  const [leaving, setLeaving] = useState<{ act: () => void } | null>(null);
  const setLeaveGuard = useCallback((next: LeaveGuard | null) => {
    guard.current = next;
  }, []);
  const leaveGuarded = useCallback(() => guard.current !== null, []);
  const requestLeave = useCallback((act: () => void) => {
    if (guard.current) setLeaving({ act });
    else act();
  }, []);

  // KB-2q: the New space form, for a holder of knowledge:manage. The gateway checks again.
  const openNewSpace = useCallback(() => requestLeave(() => setMakingSpace(true)), [requestLeave]);

  // Go to an address through the leave guard. On the Search view, the rail's
  // Search row and the bar's Search tool focus the box and keep the words.
  const go = useCallback(
    (href: string) => {
      if (href === KNOWLEDGE_SEARCH && atSearch) {
        document.getElementById(SEARCH_INPUT_ID)?.focus();
        return;
      }
      requestLeave(() => router.push(href));
    },
    [atSearch, requestLeave, router],
  );

  const context = useMemo(
    () => ({
      spaces,
      setPageFocus,
      openNewPage,
      openAddEntity,
      canAddEntity: canAdd,
      setLeaveGuard,
      leaveGuarded,
      requestLeave,
    }),
    [spaces, setPageFocus, openNewPage, openAddEntity, canAdd, setLeaveGuard, leaveGuarded, requestLeave],
  );

  // A row's `+` and New sub-page (KB-2e). The form opens through the guard.
  const newSubPage = useCallback(
    (parent: SubPageParent) => requestLeave(() => openNewPage({ parent })),
    [requestLeave, openNewPage],
  );

  // A row's Archive, after the member confirms. The gateway asks for manage.
  const archive = useCallback(async () => {
    const target = archiving;
    if (!target) return;
    setArchiveBusy(true);
    try {
      await archivePage(target.id);
      setArchiving(null);
      invalidate(KNOWLEDGE_CACHE);
      toast.show({ key: `kb-archive:${target.id}`, title: `Archived ${target.title}` });
      // The open page left the tree, so the space opens in its place.
      if (target.id === pageId) go(spaceHref(target.space_id));
    } catch (err) {
      const reason = err instanceof KnowledgeError ? err.message : String(err);
      setArchiving(null);
      toast.show({
        key: `kb-archive:${target.id}`,
        variant: "error",
        title: "Could not archive the page",
        description: reason,
      });
    } finally {
      setArchiveBusy(false);
    }
  }, [archiving, go, pageId, toast]);

  const railProps = {
    spaces,
    selectedSpaceId,
    selectedPageId: pageId,
    atHome: atHomePath && !spaceParam,
    atSearch,
    atReview,
    reviewCount,
    directories: { types: directoryTypes, selected: openType },
    gaps: showGaps ? { selected: atGaps, count: gapCount(gapsRead.data) } : null,
    sources: showSources ? { selected: atSources, count: sourceCount(sourcesRead.data) } : null,
    maintenance: showMaintenance
      ? { selected: atMaintenance, count: expiredCount(maintenanceRead.data) }
      : null,
    onArchive: setArchiving,
    onNewSpace: manager ? openNewSpace : undefined,
    onAddEntity: canAdd ? (type: CreatableType) => requestLeave(() => openAddEntity(type)) : undefined,
  };

  // The spaces rail in the drawer: the title button opens it on a phone, and
  // so does the bar's Spaces tab (MOB-12).
  const openRail = () => {
    markSheetTab("knowledge-rail");
    openDrawer(
      <nav aria-label="Knowledge spaces" className="p-2">
        <KnowledgeRail
          {...railProps}
          onNavigate={(href) => {
            closeDrawer();
            go(href);
          }}
          onNewSubPage={(parent) => {
            closeDrawer();
            newSubPage(parent);
          }}
          onArchive={(page) => {
            closeDrawer();
            setArchiving(page);
          }}
          onNewSpace={
            railProps.onNewSpace
              ? () => {
                  closeDrawer();
                  railProps.onNewSpace?.();
                }
              : undefined
          }
          onAddEntity={
            railProps.onAddEntity
              ? (type) => {
                  closeDrawer();
                  railProps.onAddEntity?.(type);
                }
              : undefined
          }
        />
      </nav>,
    );
  };

  // The phone bar: Spaces and New page answer here. Search is a link.
  usePhoneBar({ active: sheetTab });
  const railRef = useRef(openRail);
  railRef.current = openRail;
  const newPageRef = useRef(() => {});
  newPageRef.current = () => requestLeave(() => openNewPage({ spaceId: selectedSpaceId }));
  useEffect(() => {
    const h = (e: Event) => {
      const tab = (e as CustomEvent<string>).detail;
      if (tab === "knowledge-rail") railRef.current();
      else if (tab === "knowledge-new-page") newPageRef.current();
    };
    window.addEventListener("cc-mobile-nav", h);
    return () => window.removeEventListener("cc-mobile-nav", h);
  }, []);

  // Plain text. On a phone the Spaces tab opens the rail, so a title that
  // opened it too would repeat a tab (navigation_shell.md §9.2 rule 5, MOB-12).
  const title = "Knowledge";

  return (
    <KnowledgeContext.Provider value={context}>
      <ShellJob id="write-page" onOpen={() => requestLeave(() => openNewPage({ spaceId: selectedSpaceId }))} />
      {/* KC-8e: the two entity jobs. No writable space, or a refused types read: nothing opens. */}
      <ShellJob id="add-product" onOpen={() => canAdd && requestLeave(() => openAddEntity("product"))} />
      <ShellJob id="add-topic" onOpen={() => canAdd && requestLeave(() => openAddEntity("topic"))} />
      {/* KB-2q: the New space job. A member without knowledge:manage gets nothing. */}
      <ShellJob id="new-space" onOpen={() => manager && openNewSpace()} />
      <div className="flex h-full w-full flex-col overflow-hidden bg-background">
        <AppTopBar
          rail={{ open: rail.open, onToggle: rail.toggle, noun: "the spaces" }}
          title={title}
          subtitle={selectedSpace?.name}
          actions={isMobile ? undefined : (
            <Button
              variant="primary"
              size="sm"
              icon="Plus"
              aria-label="New page"
              onClick={() => requestLeave(() => openNewPage({ spaceId: selectedSpaceId }))}
            >
              New page
            </Button>
          )}
          tools={isMobile ? undefined : (
            <Button
              variant="ghost"
              size="sm"
              icon="Search"
              aria-label="Search Knowledge"
              title="Search Knowledge"
              onClick={() => go(KNOWLEDGE_SEARCH)}
            >
              Search
            </Button>
          )}
        />
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {!isMobile && rail.open ? (
            <nav
              aria-label="Knowledge spaces"
              className={`w-60 shrink-0 overflow-y-auto border-r border-border bg-card p-2 ${railClass(rail.settled)}`}
            >
              <KnowledgeRail {...railProps} onNavigate={go} onNewSubPage={newSubPage} />
            </nav>
          ) : null}
          <main className="flex min-w-0 flex-1 flex-col overflow-hidden">{children}</main>
        </div>
      </div>
      <ConfirmDialog
        open={leaving !== null}
        title="Discard your changes?"
        body="Your changes to this page are not saved. If you leave now, they are lost."
        confirmLabel="Discard"
        cancelLabel="Keep editing"
        confirmVariant="destructive"
        defaultFocus="cancel"
        icon="TriangleAlert"
        onCancel={() => setLeaving(null)}
        onConfirm={() => {
          const held = leaving;
          setLeaving(null);
          guard.current?.onDiscard();
          guard.current = null;
          held?.act();
        }}
      />
      <ConfirmDialog
        open={archiving !== null}
        title="Archive this page?"
        subject={archiving?.title ?? null}
        body="The page leaves the tree for each member. Its sub-pages stay in the space. A manager of the space can restore it."
        confirmLabel="Archive page"
        cancelLabel="Keep the page"
        confirmVariant="destructive"
        defaultFocus="cancel"
        icon="Archive"
        busy={archiveBusy}
        onCancel={() => setArchiving(null)}
        onConfirm={() => void archive()}
      />
      <SpaceDialog
        target={makingSpace && manager ? { mode: "new" } : null}
        onClose={() => setMakingSpace(false)}
        onSaved={(space) => {
          setMakingSpace(false);
          invalidate(KNOWLEDGE_CACHE);
          toast.show({ key: `kb-space:${space.id}`, title: `Made ${space.name}` });
          go(spaceHref(space.id));
        }}
      />
      <AddEntityDialog
        type={canAdd ? adding : null}
        spaces={spaces}
        onClose={() => setAdding(null)}
        onCreated={(entity) => {
          setAdding(null);
          invalidate(KNOWLEDGE_CACHE);
          router.push(directoryHref(entity.type));
        }}
      />
      <NewPageDialog
        ask={ask}
        spaces={spaces}
        onClose={() => setAsk(null)}
        onCreated={(page) => {
          const answering = ask?.gap ?? null;
          setAsk(null);
          if (answering) {
            // KB-9a: the page answers a gap. The page stands even when this
            // fails, so a failure is a toast and never a lost page.
            void markGapAnswered(answering.id, page.id)
              .then(() => {
                invalidate(KNOWLEDGE_CACHE);
                toast.show({ key: `kb-gap:${answering.id}`, title: "The question is answered with this page" });
              })
              .catch((err) => {
                const reason = err instanceof KnowledgeError ? err.message : String(err);
                toast.show({
                  key: `kb-gap:${answering.id}`,
                  variant: "error",
                  title: "The page is made, but the question stays open",
                  description: reason,
                });
              });
          }
          invalidate(KNOWLEDGE_CACHE);
          router.push(pageHref(page.id, { edit: true }));
        }}
      />
    </KnowledgeContext.Provider>
  );
}
