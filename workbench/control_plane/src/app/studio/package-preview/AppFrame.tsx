"use client";

/**
 * The app frame of `/studio/package-preview` (STU-AF1, `ai_studio.md` §5.5), behind
 * `NEXT_PUBLIC_STUDIO_APP_FRAME`. It draws the pages of the manifest through `StudioPage`, on
 * live data through the door of the page. The page id lives in the URL (`?page=<id>`).
 *
 * The frame composes parts that exist: `StudioPage`, the mapper `lib/studio/viewBlocks.ts`,
 * `GenerativeUINode`, `StudioForm` and `StudioDetail`. Since AF-2b it draws into `StudioAppFrame`,
 * which owns the app bar and the left rail of pages (`lib/studio/railModel.ts`). An app with one
 * page has no rail. `StudioPage` draws `bare` there, with no bar of its own. The dialogs of AF-6 are
 * `StudioNewButton` and `StudioFormDialog`. A viewer (J2a) reads only: the door holds the reads, and the form view says so.
 * SHARE-1f-2: with `can` of the package answer, a viewer also gets each write of its roles (`lib/studio/memberCan.ts`).
 * This is the one file of the route that holds the page model. `page.tsx` imports none.
 *
 * With `?floor=1` the frame draws the floor view (STU-D23a). `lib/studio/floorView.ts` decides
 * which part stays, and each part below reads its flag there.
 *
 * ONE-2. With `draft`, the frame is the app pane of the Studio IDE (`ai_studio.md` §6.3). It draws the
 * DRAFT on sample rows through the refusing door of the caller. It mounts no part that reads or writes
 * live data of the package: no owner verbs, no end-date bar, no consent, no saved views and no file
 * address of a record. The phone drawer stays inside the frame (`contained`). A view that throws shows
 * its error in its own cell (`LayoutBoundary`). Fence: `app/studio/build/previewFrame.test.ts`.
 * STU-I11b names the one exception. The caller may wrap the refusing door in `createLivePreviewDoor`,
 * which sends only a declared `mcp:` read, with `?preview=1`. This frame does not know the difference.
 *
 * STU-RUN-2 (task 6019). With `embedded`, the frame is the Live view of the Studio IDE: the PUBLISHED app on the
 * real door of the caller. It draws inside the IDE, so it has no owner verbs and no bar that leads away. Each part
 * that reads live data mounts, as on the app page. A code view draws the published files, unless the frame draws a
 * draft (`draft`, or an app that was never published).
 *
 * LOOK-4b-3. In the hidden frame of the layout probe, `?layout_probe=empty` gives the one empty pass:
 * the frame reads through `emptyDoor`, so each view draws its own empty state with no rows, and each
 * view gets a `data-probe-view` mark. A page at the top of the window ignores the key.
 */
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useSearchParams } from "next/navigation";
import { useSession } from "next-auth/react";

import { GridCurrentRow } from "@/components/genUITemplates";
import GenerativeUINode from "@/components/GenerativeUINode";
import Icon from "@/components/Icon";
import { EmptyState } from "@/components/EmptyState";
import { LayoutBoundary } from "@/components/LayoutBoundary";
import AppAccessButton from "@/components/studio/AppAccessDialog";
import DeletePackageButton from "@/components/studio/DeletePackageButton";
import AppInstallBar from "@/components/studio/AppInstallBar";
import InstallConsent from "@/components/studio/InstallConsent";
import PackageLifetimeBar from "@/components/studio/PackageLifetimeBar";
import { INSTALL_WORDS_ON } from "@/lib/studio/installWordsFlag";
import { SHARE_ON } from "@/lib/studio/shareFlag";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import { objectLabels } from "@/lib/studio/installWords";
import RecordsStatus from "@/components/studio/RecordsStatus";
import StudioBlockState from "@/components/studio/StudioBlockState";
import CodeScreenCell, { CODE_SCREENS_ON } from "@/components/studio/CodeScreenCell";
import StudioCalendar from "@/components/studio/StudioCalendar";
import StudioCoreTable from "@/components/studio/StudioCoreTable";
import StudioDetail from "@/components/studio/StudioDetail";
import StudioFilterBar from "@/components/studio/StudioFilterBar";
import StudioSavedViews, { studioStripKey } from "@/components/studio/StudioSavedViews";
import StudioNewButton from "@/components/studio/StudioNewButton";
import StudioForm, { StudioLogicForm } from "@/components/studio/StudioForm";
import StudioRecord from "@/components/studio/StudioRecord";
import StudioRecordPdf from "@/components/studio/StudioRecordPdf";
import StudioTree from "@/components/studio/StudioTree";
import StudioAppFrame from "@/components/studio/StudioAppFrame";
import StudioPage, { PANEL } from "@/components/studio/StudioPage";
import Button from "@/components/ui/Button";
import { useViewMode } from "@/components/ViewModeProvider";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import Badge from "@/components/ui/Badge";
import { StudioDataContext } from "@/lib/studio/dataContext";
import { type Row, type StudioDataDoor, canRetryRead, moreLine, rowsMeta, sourceKey } from "@/lib/studio/dataDoor";
import { homeGreeting } from "@/lib/studio/homeGreeting";
import { emptyDoor, emptyProbeOn } from "@/lib/studio/layoutProbe";
import { floorPages, floorSubtitle, floorView, isFloor, recordFull } from "@/lib/studio/floorView";
import { buildHref } from "@/lib/studio/packageDraft";
import {
  activeCount, barLens, barTarget, chipsOf, clearedBar, layoutsFor, searchKeyOf, withFilter,
  showNoMatch, withGroup, withLayout, withQ, withSort, type BarField,
} from "@/lib/studio/filterBarModel";
import { newButtons } from "@/lib/studio/dialogModel";
import { computedKeys } from "@/lib/studio/inlineEdit";
import { relationTargets } from "@/lib/studio/relationPick";
import { type PageModel, buildPage, regionViews, viewObjectName } from "@/lib/studio/pageModel";
import { pluralOf } from "@/lib/studio/blockState";
import { hideNode, parseHidden, showAll, toggleHidden } from "@/lib/studio/columnModel";
import ColumnsMenu from "@/components/studio/layouts/ColumnsMenu";
import { phoneSwitch } from "@/lib/studio/laneSwitch";
import {
  PERIODS, clearedTile, dashboardPeriod, drawnViews, periodDays, periodNode, periodRange, periodWords, readObject, tileListFilter,
  tileTarget, withPeriod, withTileLink, type PeriodField, type PeriodTile,
} from "@/lib/studio/periodModel";
import { resolveMe } from "@/lib/studio/meToken";
import { LINK_KINDS, bucketConditions, bucketWords, chartGroupOf, encodeBucket, type BucketField } from "@/lib/studio/bucketFilter";
import { type ChartPick, ChartPickContext } from "@/lib/studio/chartPickContext";
import { type PreviewControls, boardGroupKeys, fieldSpecs, readableDetail, recordName } from "@/lib/studio/packagePreview";
import { isCompanyRead, isCoreRead, isCoreWrite, isExportRead } from "@/lib/studio/doorVet";
import { coreListOf } from "@/lib/studio/coreColumns";
import { countLabel, countSourceFor, pageObject, pageViewIds, sourceWithMe } from "@/lib/studio/railCounts";
import { hasRail, landingPage, railFor, visibleRail } from "@/lib/studio/railModel";
import { useRailCounts } from "@/lib/studio/useRailCounts";
import { secretsOf } from "@/lib/studio/heldState";
import { hidesRecords, linesOf, readOnlyWords, seesNothing, writesAny } from "@/lib/studio/memberCan";
import { type DeclaredAction, type PackageDetail, refusalOf } from "@/lib/studio/realDoor";
import { type ViewDetail, type ViewMapContext, type ViewLens, mapView, ownListArgs } from "@/lib/studio/viewBlocks";
import { recordFileUrl } from "@/lib/studio/recordPdfModel";
import { liveScreenVersion } from "@/lib/studio/screenFiles";
import {
  closeRecord, openRecord, openedRecord, recordLinkBase, withFullPage, withRecordTab,
} from "@/lib/studio/recordPageModel";
import { enterPage, usePageState } from "@/lib/studio/usePageState";
import {
  NOT_IN_LIST_SENTENCE, type QueueChoice, barLayoutsFor, focusDue, isQueue, parseQueueLink, queueLinkBase,
  queueListNode, queuePane, queueReadFailed, queueSteps, takeFrameLink,
} from "@/lib/studio/queueModel";
import { useCachedResource } from "@/lib/useCachedResource";
import { pickWordsOf } from "@/lib/studio/filePick";
import { useNumberSystem } from "@/lib/numberSystem";

export interface AppFrameProps {
  pkg: string;
  detail: PackageDetail;
  door: StudioDataDoor;
  controls: PreviewControls;
  /** Called after the owner deleted the app. */
  onDeleted: () => void;
  /** A card above the app (the setup card of I8c). */
  above?: React.ReactNode;
  /** ONE-2: the app pane of the Studio IDE. The DRAFT on sample rows, with no live part (see the header). */
  draft?: boolean;
  /** The `sha` of the draft files (draft only). A `code` view reads its screen again when it changes. */
  filesKey?: string | null;
  /** STU-RUN-2: the Live view of the Studio IDE. The published app on its real data, inside the IDE (see the header). */
  embedded?: boolean;
  /** Task 6001: the Studio IDE names the app in its own bar, so a one-page frame draws no bar of its own. */
  untitled?: boolean;
}

/**
 * Does the page draw a view that needs no object of this app: a code screen, or a table of a core list (BRAIN-8b-2)? A code
 * screen counts only while the client flag of the code view is on.
 */
const drawsOutside = (page: PageModel, views: PackageDetail["views"], actions: readonly DeclaredAction[]): boolean =>
  pageViewIds(page).some((id) => {
    const v = views.find((x) => x.id === id);
    return !!v && ((CODE_SCREENS_ON && v.block === "code") || coreListOf(v, actions) !== null);
  });

/**
 * Does the app declare a read or a change of CRM or project data, a read of what another app exports (BRAIN-9b), or a
 * read of a connection of the company (CONN-1 and CONN-3, only while the org reads connections)? A code screen of it works with no role of
 * this app. The server asks the same of the reads (`studio_manifest.outside_reads`, `package_host/viewer.py`).
 */
const usesOutside = (actions: readonly DeclaredAction[], connections: boolean | undefined): boolean =>
  actions.some((a) => isCoreRead(a.uses) || isCoreWrite(a.uses) || isExportRead(a.uses) || (connections === true && isCompanyRead(a.uses)));

/** ONE-2: a view of the draft that threw while the frame built it. Its cell's boundary draws the error. */
function Rethrow({ error }: { error: unknown }): never {
  throw error;
}

/** A detail view: the sheet of the picked record, or of the first one. */
function DetailCell({ model, door, selected, onPick }: {
  model: ViewDetail; door: StudioDataDoor; selected: string | null; onPick: (id: string) => void;
}) {
  const rows = useCachedResource<Row[]>(sourceKey(door, model.source), () => door.read(model.source));
  const all = rows.data ?? [];
  const record = all.find((r) => String(r.id) === selected) ?? all[0];
  const names = rowsMeta(rows.data)?.names;
  return (
    <div className={PANEL}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-foreground">Detail</h2>
        <SelectButton label="Record" value={record ? String(record.id) : ""} widthClass="w-48"
          options={all.map((r) => ({ value: String(r.id), label: recordName(model.fields, r, names) }))} onChange={onPick} />
      </div>
      {record ? <StudioDetail fields={model.fields} record={record} names={names} />
        : rows.error && rows.data === undefined
          ? <RecordsStatus loading={false} error={rows.error} onRetry={rows.refresh} />
          : <EmptyState icon="Inbox" message="No record to show yet" />}
      {moreLine(rows.data) ? <p role="status" className="mt-2 text-xs text-muted-foreground">{moreLine(rows.data)}</p> : null}
    </div>
  );
}

/**
 * The open item of a queue (STU-LY-6). It reads the same source as the list, so it shows only a record
 * that the list shows, and its state follows the list (`queuePane`). A choice in the list moves the
 * focus here. Below the width where the list sits beside the item, "Back to the list" returns to the row.
 * Previous and Next (STU-LY-6b) step through the rows of the list and choose as a row click does.
 */
function QueuePane({ fields, source, door, selected, choice, onChoose }: {
  fields: ViewDetail["fields"]; source: { action: string; args?: Record<string, unknown> }; door: StudioDataDoor;
  selected: string | null; choice: QueueChoice | null; onChoose: (id: string) => void;
}) {
  const rows = useCachedResource<Row[]>(sourceKey(door, source), () => door.read(source));
  const pane = queuePane(rows, selected);
  const box = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const shownId = pane.kind === "item" ? String(pane.row.id) : null;
  const steps = queueSteps(rows.data, shownId, moreLine(rows.data) !== null);
  // The choices that this pane has handled. It starts at the choice of an earlier visit, so a return to
  // the page does not move the focus.
  const handled = useRef(choice?.n ?? 0);
  // A new choice brings the whole item to the top of the page and gives its title the focus. It waits
  // until the pane shows the chosen record, so the focus lands on the new title. A filter edit makes no
  // choice, so it never takes the focus from the search box.
  useEffect(() => {
    if (!focusDue(choice, handled.current, shownId) || !box.current || !heading.current) return;
    handled.current = choice!.n;
    box.current.scrollIntoView({ block: "start" });
    heading.current.focus({ preventScroll: true });
  }, [choice, shownId]);
  if (pane.kind === "none") return null;
  if (pane.kind === "loading") return <div className={PANEL}><SkeletonRows count={4} label="Loading the item" /></div>;
  if (pane.kind === "missing") {
    return <div className={PANEL}><EmptyState icon="SearchX" message={NOT_IN_LIST_SENTENCE} hint="Choose an item in the list." /></div>;
  }
  const names = rowsMeta(rows.data)?.names;
  const back = () => {
    const list = document.querySelector<HTMLElement>('[data-queue-region="list"]');
    if (!list) return;
    const row = shownId ? [...list.querySelectorAll<HTMLAnchorElement>("a[href]")]
      .find((a) => parseQueueLink(a.getAttribute("href")) === shownId) : undefined;
    const target = row ?? list;
    target.scrollIntoView({ block: "nearest" });
    target.focus({ preventScroll: true });
  };
  return (
    // The scroll margins keep the item clear of the page edge and of the phone bar (`--phone-nav-h`).
    <div ref={box} className={`${PANEL} scroll-mt-3 scroll-mb-[var(--phone-nav-h)]`} data-queue-item={shownId ?? undefined}>
      {/* The steps keep one place for any title (STU-LY-6b). The title takes the free room and truncates.
          Beside the list, the steps sit at the right end of the title row. Below that width they take a row
          of their own under the title, at the right end, and "Back to the list" stays beside the title. */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 ref={heading} tabIndex={-1} className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {recordName(fields, pane.row, names)}
        </h2>
        <span className="shrink-0 @4xl:hidden">
          <Button variant="ghost" size="sm" icon="ArrowUp" onClick={back}>Back to the list</Button>
        </span>
        {steps ? (
          <div role="group" aria-label="Move in the list" data-queue-steps=""
            className="flex w-full shrink-0 items-center justify-end gap-1 @4xl:w-auto">
            <span className="whitespace-nowrap text-xs text-muted-foreground" data-queue-position="">{steps.position}</span>
            <Button variant="ghost" size="icon-sm" icon="ChevronLeft" aria-label="Previous item"
              disabled={steps.prev === null} onClick={() => steps.prev !== null && onChoose(steps.prev)} />
            <Button variant="secondary" size="sm" disabled={steps.next === null}
              onClick={() => steps.next !== null && onChoose(steps.next)}>Next<Icon name="ChevronRight" size={14} /></Button>
          </div>
        ) : null}
      </div>
      <StudioDetail fields={fields} record={pane.row} names={names} />
    </div>
  );
}

/**
 * The list of the bar's view. A filter that leaves no row says "No match", with the way out (AF-4).
 * A list that a tile opened (`more`) says when it shows only the first rows of the store (STU-LY-7c).
 */
function FilteredList({ source, door, active, more = false, onClear, children }: {
  source: { action: string; args?: Record<string, unknown> }; door: StudioDataDoor;
  active: number; more?: boolean; onClear: () => void; children: React.ReactNode;
}) {
  // The same key as the block's own read, so this adds no second read.
  const rows = useCachedResource<Row[]>(sourceKey(door, source), () => door.read(source));
  const line = more ? moreLine(rows.data) : null;
  if (!showNoMatch(rows.data, active)) {
    return line ? <div className="space-y-2">{children}<p role="status" className="text-xs text-muted-foreground">{line}</p></div> : <>{children}</>;
  }
  return (
    <div className={PANEL}>
      <EmptyState icon="SearchX" message="No match" hint="No record fits the search and the filters."
        action={{ label: "Clear filters", icon: "X", onClick: onClear }} />
    </div>
  );
}

/**
 * The table or the board of a page with a preset (STU-LY-2, STU-LY-4), the list of a queue (STU-LY-6), or one tile or the worklist of a dashboard (STU-LY-7). It draws the shared states of `StudioBlockState`
 * (loading, error, empty and filtered-empty) and a count line, and the table itself when rows exist.
 * It reads the same cached key as the block's own read, so this adds no second read.
 */
function LayoutList({ source, door, active, noun, shape = "rows", tile = false, allClear = false, more = false, period = null, footer = null, selected = null, marks = false, onClear, children }: {
  source: { action: string; args?: Record<string, unknown> }; door: StudioDataDoor;
  active: number; noun: string; shape?: "rows" | "board" | "tile"; tile?: boolean; allClear?: boolean;
  /** A list that a tile opened (STU-LY-7c). Under the count, it says when it shows only the first rows of the store. */
  more?: boolean;
  /** The period that cuts the block, in words (STU-LY-7b). An empty block then names it. */
  period?: string | null;
  /** A row under the block, drawn only after a read that did not fail: the link of a tile (STU-LY-7b). */
  footer?: React.ReactNode;
  /** The choice of a queue (STU-LY-6c). The list marks the row that the pane beside it shows. */
  selected?: string | null;
  /** True when a pane beside the list shows an item of the list. Only then does a row get the mark. */
  marks?: boolean;
  onClear: () => void; children: React.ReactNode;
}) {
  const rows = useCachedResource<Row[]>(sourceKey(door, source), () => door.read(source));
  const n = rows.data?.length ?? 0;
  // A read that failed and left no row is an error, also over an old empty answer, so it is never "All clear".
  const failed = queueReadFailed(rows);
  const refusal = failed ? refusalOf(rows.error) : null;
  const state = (
    <StudioBlockState loading={rows.data === undefined && !rows.error} error={failed ? "read failed" : null}
      forbidden={refusal === "forbidden"} signedOut={refusal === "sign-in"} retryable={canRetryRead(rows.error)} rows={n} filtersActive={active > 0} noun={noun} shape={shape}
      allClear={allClear} period={period} onClearFilters={onClear} onRetry={rows.refresh} />
  );
  // The same rule as the pane, so the mark and the pane never disagree.
  const pane = marks ? queuePane(rows, selected) : null;
  const current = pane?.kind === "item" ? String(pane.row.id) : null;
  // A loading, refused or failed block has no footer. A refused tile must not offer its list.
  const foot = rows.data !== undefined && !failed && footer ? footer : null;
  if (rows.data === undefined || n === 0 || failed) return <><div className={PANEL}>{state}</div>{foot}</>;
  // A block of a dashboard has no count line: a tile says its own number.
  if (tile) return <>{children}{foot}</>;
  return (
    <div className="space-y-2">
      <p role="status" className="text-xs text-muted-foreground">
        {`${n} ${noun}${active > 0 ? " match the filters" : ""}`}
        {/* One status region: the count, and then the cut of the store (STU-LY-7c). */}
        {more && moreLine(rows.data) ? <span className="block" data-more-line>{moreLine(rows.data)}</span> : null}
      </p>
      <GridCurrentRow.Provider value={current}>{children}</GridCurrentRow.Provider>
      {/* A queue says when the list holds only the first rows of the store (STU-LY-6). */}
      {allClear && moreLine(rows.data) ? <p role="status" className="text-xs text-muted-foreground">{moreLine(rows.data)}</p> : null}
    </div>
  );
}

/**
 * The count of a page header (STU-AF7): the records of one object, as the door counts them. It is
 * one `list` read with `limit: 1`, as a count of the rail, so the door applies the row rules of the
 * viewer. Nothing while it loads, fails or is refused.
 */
function HeaderCount({ object, label, door }: { object: string; label: string; door: StudioDataDoor }) {
  const system = useNumberSystem();
  const source = useMemo(() => ({ action: `object:${object}.list`, args: { limit: 1 } }), [object]);
  const rows = useCachedResource<Row[]>(sourceKey(door, source), () => door.read(source));
  const n = rows.data !== undefined ? countLabel(rowsMeta(rows.data), system) : null;
  return n === null ? null : <span data-header-count>{`${n} ${label}`}</span>;
}

/** True inside a frame. The server and the first render say false. */
export const framedNow = (): boolean => window.top !== window;
const noSubscribe = () => () => {};

export default function AppFrame({ pkg, detail: given, door: liveDoor, controls, onDeleted, above: setupCard, draft = false, embedded = false, filesKey = null, untitled = false }: AppFrameProps) {
  // SHARE-2c-2: the objects say which sensitive fields this member reads. With no level it is `given`.
  const detail = useMemo(() => readableDetail(given), [given]);
  const params = useSearchParams();
  const pageParam = params.get("page");
  const search = params.toString();
  // LOOK-4b-3: the empty pass of the layout probe. Only its hidden frame honours the key.
  const framed = useSyncExternalStore(noSubscribe, framedNow, () => false);
  const probeEmpty = emptyProbeOn(search, framed);
  const door = useMemo(() => (probeEmpty ? emptyDoor(liveDoor) : liveDoor), [probeEmpty, liveDoor]);
  // STU-D23a: the parts of the frame for the floor view, or for the usual view.
  // ONE-2: the draft drops each part that reads or writes live data of the package.
  const usualParts = floorView(isFloor(search));
  const parts = draft ? { ...usualParts, ownerBar: false, lifetime: false, setupCard: false }
    : embedded ? { ...usualParts, ownerBar: false, lifetime: false } : usualParts;
  const inside = draft || embedded;
  const above = parts.setupCard ? setupCard : undefined;
  const manifest = useMemo(() => ({
    views: detail.views, pages: detail.pages, actions: detail.actions, objects: detail.objects,
  }), [detail.views, detail.pages, detail.actions, detail.objects]);
  // REL-R3. A relation field of a form picks its record from these objects, through the door.
  // A code screen also names the object of each lines field, so its guard reads the keys of a line.
  const screenRights = useMemo(() => ({ ...controls, childOf: linesOf(detail.objects), objects: detail.objects }), [controls, detail.objects]);
  const targets = useMemo(() => relationTargets(detail.objects, controls.actions, controls), [detail.objects, controls]);
  // An unknown page id gives the first page, and never an error (`buildPage`).
  // STU-LAND review P0c of PR 4156: a code view takes the full row only on the code-first fact.
  const codeFirst = useStudioCodeFirstOn();
  const asked = useMemo(() => buildPage(manifest, pageParam, null, codeFirst), [manifest, pageParam, codeFirst]);
  // The rail hides a page whose object the viewer cannot read (rule 5), then counts the rows that remain (rule 6).
  const sections = useMemo(() => {
    const objectOf = (page: string) => {
      const p = asked.pages.find((x) => x.id === page);
      // SHARE-1g-2: a code screen can show what no role of the app opens, such as CRM deals. So its page stays in the rail.
      return p && !(controls.can && usesOutside(controls.actions, detail.connectionReads) && drawsOutside(p, detail.views, controls.actions)) ? pageObject(p, detail.views, controls.actions) : null;
    };
    const objects = new Map(detail.objects.map((o) => [o.name, detail.objectAccess?.[o.name] ?? null] as const));
    const reads = controls.can ? (name: string) => !hidesRecords(controls, name, detail.objects) : undefined;
    return visibleRail(railFor(asked.pages, detail.nav), { owner: controls.owner, objects, objectOf, ...(reads ? { reads } : {}) });
  }, [asked.pages, detail.nav, detail.views, detail.objects, detail.objectAccess, detail.connectionReads, controls]);
  // Task 6781: with no page in the address, the app opens on the first row of its menu (`landingPage`).
  const [first, setFirst] = useState<{ pkg: string; page: string | null }>({ pkg, page: null });
  const landing = landingPage(asked.pages, detail.nav, sections, pageParam, first.pkg === pkg ? first.page : null, !!controls.can);
  if (pageParam === null && (first.pkg !== pkg || first.page !== landing)) setFirst({ pkg, page: landing });
  const built = useMemo(() => (landing === null || landing === asked.page.id ? asked : buildPage(manifest, landing, null, codeFirst)),
    [asked, manifest, landing, codeFirst]);
  // SHARE-2c-2: a typed value of a sensitive field never goes into the page address.
  const secrets = useMemo(() => secretsOf(detail.objects), [detail.objects]);
  const { state, setTab, setPage, setSelected, update, go } = usePageState(built.page, secrets);

  // The signed-in member, for the `me` token of a view filter (STU-AF3b). The page and the rail counts both use it.
  const { data: session } = useSession();
  const email = session?.user?.email?.trim().toLowerCase() || null;

  // The rail replaces the page picker. An app with one page draws neither (nothing to pick).
  // The floor view draws no rail, and only there the picker comes back (`floorPages`, STU-D23a-2).
  const railed = hasRail(built.pages);

  // The period of a dashboard (STU-LY-7b), by the strict rules of `periodModel.ts`: one date field must fit
  // every tile and the worklist, or no control shows and a `period` key in the URL filters nothing.
  const fieldsOf = useCallback((name: string | null): readonly PeriodField[] =>
    (detail.objects.find((o) => o.name === name)?.fields ?? []) as unknown as readonly PeriodField[], [detail.objects]);
  // The mapper context with no list bar. The source of a stat, a chart and the action of a list do not depend on
  // the bar, so the period and the tile link read it, and the bar can depend on them.
  const baseCtx: ViewMapContext = useMemo(
    () => ({ actions: controls.actions, objects: detail.objects, owner: controls.owner, can: controls.can, lens: null, email }),
    [controls.actions, controls.owner, controls.can, detail.objects, email]);
  // The object that each view READS: the object of the source that `mapView` builds, the same mapper that draws
  // the view or its problem card. A view that maps to no block, or that declares another object, reads none here.
  const readObjects = useMemo(() => new Map(detail.views.map((v) => {
    const m = mapView(v, baseCtx);
    const action = m && m.kind === "node" ? (m.node.props.source as { action?: unknown } | undefined)?.action : undefined;
    return [v.id, readObject([v.object, v.source?.object], action)] as const;
  })), [detail.views, baseCtx]);
  const objectOfView = useCallback((vid: string): string | null => readObjects.get(vid) ?? null, [readObjects]);
  const periodOf = useCallback((page: PageModel) => {
    if (page.layout !== "dashboard") return null;
    const tiles: PeriodTile[] = [];
    for (const vid of regionViews(page)) {
      const v = detail.views.find((x) => x.id === vid);
      if (!v || v.block === "form") continue;
      // SHARE-1g-2: a tile that the member does not see reads nothing, so it does not take the period from the others.
      if (hidesRecords(controls, viewObjectName(v, controls.actions), detail.objects)) continue;
      const m = mapView(v, baseCtx);
      const src = m && m.kind === "node" ? (m.node.props.source as { args?: { filter?: unknown; group_by?: unknown } } | undefined) : undefined;
      const reads = v.block === "stat" || v.block === "chart" || v.block === "table" || v.block === "board";
      // A node with no source reads nothing, so the period cannot make it wrong.
      if (m && m.kind === "node" && !src && !reads) continue;
      const name = objectOfView(vid);
      const known = name !== null && detail.objects.some((o) => o.name === name);
      tiles.push({
        block: v.block,
        fields: src && known ? fieldsOf(name) : null,
        filters: Array.isArray(src?.args?.filter) ? src.args.filter.length : 0,
        groupBy: src?.args?.group_by,
      });
    }
    return dashboardPeriod(tiles);
  }, [detail.views, detail.objects, baseCtx, fieldsOf, objectOfView, controls]);
  const period = useMemo(() => periodOf(built.page), [periodOf, built.page]);
  // The period that cuts the page now. A period with no control cuts nothing.
  const activePeriod = period && periodDays(state.period) > 0 ? state.period ?? null : null;
  const periodText = periodWords(activePeriod);
  // The page that a tile opens: one that draws a list of the object on arrival, and that the rail shows. A list
  // view counts only when `mapView` draws it (`objectOfView` is null for a problem card or another object).
  const shownPages = useMemo(() => new Set(sections.flatMap((x) => x.rows).map((r) => r.page)), [sections]);
  const linkFrom = useCallback((vid: string, from: string): string | null => {
    const pages = built.pages.filter((p) => !railed || shownPages.has(p.id)).map((p) => ({ id: p.id, viewIds: drawnViews(p) }));
    return tileTarget(pages, detail.views, objectOfView, from, objectOfView(vid));
  }, [built.pages, railed, shownPages, detail.views, objectOfView]);
  // The list that a tile opens keeps the filter of the tile and the period (STU-LY-7c). The page `to` builds the
  // conditions again from the manifest: the URL names only the tile, its page and the period. `null` means no link.
  // `bucket` is one group of a chart tile (STU-LY-7c-2): its conditions come last, and a group that cannot build them
  // gives no link. The field and the grain come from the `group_by` of the tile source, never from the URL.
  const tileRead = useCallback((vid: string, from: string | undefined, periodId: string | null | undefined, to: string,
    bucket: string | null = null) => {
    // The floor view draws no list bar, so a list there cannot show the chip or take the conditions: no link.
    if (!parts.filterBar) return null;
    const fromPage = built.pages.find((p) => p.id === from);
    const view = detail.views.find((v) => v.id === vid);
    if (!fromPage || !view || (view.block !== "stat" && view.block !== "chart")) return null;
    if ((fromPage.layout !== "dashboard" && fromPage.layout !== "app_home") || !regionViews(fromPage).includes(vid)) return null;
    const object = objectOfView(vid);
    if (!object || linkFrom(vid, fromPage.id) !== to) return null;
    // The bar of the page acts on its first table or board, and the conditions go to that view. It must read the
    // object of the tile, or the list would cut another object.
    const arrival = barTarget(buildPage(manifest, to, null, codeFirst).cells, detail.views, (v) => viewObjectName(v, controls.actions));
    if (!arrival || arrival.object !== object || objectOfView(arrival.view.id) !== object) return null;
    const m = mapView(view, baseCtx);
    const src = m && m.kind === "node" ? (m.node.props.source as { action: string; args?: { filter?: unknown } } | undefined) : undefined;
    if (!src) return null;
    // The same `me` step as the list: the token on a person field becomes the email. No email, no link.
    const fields = detail.objects.find((o) => o.name === object)?.fields ?? [];
    const isPerson = (k: string) => fields.find((f) => f.key === k)?.type === "person";
    const raw = Array.isArray(src.args?.filter) ? src.args.filter : [];
    const resolved = resolveMe({ action: src.action, args: { filter: raw } }, email, isPerson);
    const tile = resolved ? (resolved.args?.filter as unknown[]) : null;
    const p = periodOf(fromPage);
    const range = p ? periodRange(p.key, fieldsOf(object).find((f) => f.key === p.key)?.type ?? "", periodId, new Date()) : null;
    let group: { conds: unknown[]; words: string | null } | null = null;
    if (bucket !== null) {
      const kind = view.block === "chart" ? (view.source?.args as { kind?: unknown } | null | undefined)?.kind : undefined;
      const g = typeof kind === "string" && LINK_KINDS.has(kind)
        ? chartGroupOf((src.args as { group_by?: unknown } | undefined)?.group_by, fields as unknown as BucketField[]) : null;
      const conds = bucketConditions(g, bucket);
      if (!conds) return null;
      group = { conds, words: bucketWords(g, bucket) };
    }
    const add = tileListFilter(tile, range, ownListArgs(arrival.view, fields, email).filter ?? [], group?.conds ?? []);
    return add ? { tile: vid, add, view: arrival.view.id, title: view.title?.trim() || view.id, words: group?.words ?? null } : null;
  }, [parts.filterBar, built.pages, detail.views, detail.objects, manifest, controls.actions, baseCtx, email, objectOfView, linkFrom, periodOf, fieldsOf]);
  // The page that a tile of this page opens, or `null`: no list page, or a list that cannot keep the tile filter.
  const linkOf = useCallback((vid: string): string | null => {
    const to = linkFrom(vid, built.page.id);
    return to && tileRead(vid, built.page.id, activePeriod, to) ? to : null;
  }, [linkFrom, tileRead, built.page.id, activePeriod]);
  // A chart tile with a list link opens the list of one group too (STU-LY-7c-2): a click on a mark, or the menu of
  // the groups. A group gets a link only when its conditions build and the join fits (`tileRead` with a bucket).
  const chartPicks = useMemo(() => {
    const out = new Map<string, ChartPick>();
    if (built.page.layout !== "dashboard" && built.page.layout !== "app_home") return out;
    for (const vid of regionViews(built.page)) {
      const view = detail.views.find((v) => v.id === vid);
      const kind = (view?.source?.args as { kind?: unknown } | null | undefined)?.kind;
      if (view?.block !== "chart" || typeof kind !== "string" || !LINK_KINDS.has(kind)) continue;
      const to = linkOf(vid);
      if (!to) continue;
      const from = built.page.id;
      out.set(vid, {
        title: view.title?.trim() || view.id,
        bucketOf: (g) => {
          const b = encodeBucket(g.key);
          return b && tileRead(vid, from, activePeriod, to, b) ? b : null;
        },
        open: (b) => go((s) => withTileLink(enterPage(s, to), vid, from, activePeriod, b)),
      });
    }
    return out;
  }, [built.page, detail.views, linkOf, tileRead, activePeriod, go]);

  // The list bar (STU-AF4) acts on the first table or board of the page. Its choices reach the door
  // as the `filter` and `sort` of the `list` read, so the rows are the store's and not a client cut.
  const cells = useMemo(() => buildPage(manifest, built.page.id, state.tab, codeFirst).cells, [manifest, built.page.id, state.tab, codeFirst]);
  const target = useMemo(
    () => barTarget(cells, detail.views, (v) => viewObjectName(v, controls.actions)),
    [cells, detail.views, controls.actions]);
  // The tile that opened this list (STU-LY-7c). Its conditions go to the bar's view, and only while the bar shows
  // its chip: on another tab, or in the floor view, the list shows every record.
  const fromTile = useMemo(() => {
    if (!state.tile) return null;
    const t = tileRead(state.tile, state.tpage, state.tperiod, built.page.id, state.bucket ?? null);
    return t && target?.view.id === t.view ? t : null;
  }, [state.tile, state.tpage, state.tperiod, state.bucket, tileRead, built.page.id, target]);
  const bar = useMemo(() => {
    const object = target ? detail.objects.find((o) => o.name === target.object) : undefined;
    // A dashboard has no list bar: its worklist is one short table, and the bar over the KPIs would push them
    // down (capture finding, task 3320).
    // App Home has none either: the greeting is the first thing to read (LOOK-1, review finding).
    if (built.page.layout === "dashboard" || built.page.layout === "app_home") return null;
    if (!target || !object || hidesRecords(controls, object.name, detail.objects)) return null;
    const fields = object.fields as unknown as BarField[];
    const lanes = boardGroupKeys(fieldSpecs(object), computedKeys(object.rules))
      .map((k) => ({ key: k, label: fields.find((f) => f.key === k)?.label || k }));
    // A queue offers the table only, so its bar draws no Table and Board switch (STU-LY-6).
    const layouts = barLayoutsFor(built.page.layout, layoutsFor(lanes.map((l) => l.key)));
    // The lens names a layout only when the member chose one, so a card list draws cards by default (STU-LOOK-2c).
    const base = barLens(target.view, fields, layouts, state, isQueue(built.page.layout));
    const { layout, value } = base;
    // The conditions of a tile come before the bar's own, so the cut to MAX_FILTERS never drops them (STU-LY-7c).
    const filter = [...(fromTile?.add ?? []), ...(base.lens.args.filter ?? [])];
    const lens = { ...base.lens, args: { ...base.lens.args, ...(filter.length ? { filter } : {}) } } as ViewLens;
    return { fields, lanes, layouts, layout, value, lens };
  }, [target, detail.objects, state, built.page.layout, fromTile, controls]);
  // What the list shows "No match" and "match the filters" for, and the way out: the bar and the tile.
  const listActive = bar ? activeCount(bar.fields, bar.value) + (fromTile ? 1 : 0) : 0;
  const clearList = () => update((s) => clearedTile(clearedBar(s)));
  // The record page (STU-AF5). A row or a card links to its record only when the app declares the get.
  const getters = useMemo(() => new Set(detail.objects
    .filter((o) => controls.actions.some((a) => a.uses === `object:${o.name}.get`)).map((o) => o.name)),
  [detail.objects, controls.actions]);
  // On a queue (STU-LY-6) a row of the list object chooses the item beside the list, with or without a get.
  const queueObject = useMemo(() => {
    if (!isQueue(built.page.layout)) return null;
    const v = detail.views.find((x) => x.id === built.page.regions.list?.[0]);
    return v ? viewObjectName(v, controls.actions) : null;
  }, [built.page.layout, built.page.regions, detail.views, controls.actions]);
  const recordBase = useCallback((object: string) => (
    object === queueObject ? queueLinkBase(search) : getters.has(object) ? recordLinkBase(search, object) : null
  ), [getters, search, queueObject]);
  // The hour of the greeting of App Home (LOOK-1). The frame mounts only in the browser, after the app detail loads
  // (`page.tsx`), so the first render reads it and the page does not move down after the first paint.
  const [hour] = useState<number>(() => new Date().getHours());
  // The bulk bar of a table workspace (STU-LY-2b): its main table and the action ids of the page.
  const bulk = useMemo(() => {
    const view = built.page.layout === "table_workspace" ? built.page.regions.main?.[0] : undefined;
    return view && built.page.bulk.length > 0 ? { view, ids: built.page.bulk, page: built.page.id } : null;
  }, [built.page.layout, built.page.regions, built.page.bulk, built.page.id]);
  const ctx: ViewMapContext = useMemo(
    () => ({ actions: controls.actions, objects: detail.objects, owner: controls.owner, can: controls.can, lens: bar?.lens ?? null, bulk, recordBase, email }),
    [controls.actions, controls.owner, controls.can, detail.objects, bar?.lens, bulk, recordBase, email]);

  const opened = openedRecord(state);
  const recordObject = opened ? detail.objects.find((o) => o.name === opened.object) : undefined;
  const [titled, setTitled] = useState<{ id: string; text: string } | null>(null);
  const onTitle = useCallback((text: string) => setTitled((t) => (t && t.id === opened?.id && t.text === text ? t : { id: opened?.id ?? "", text })), [opened?.id]);
  // A choice in a queue list. Its count grows, so the pane moves the focus to the item once for each choice.
  const [choice, setChoice] = useState<QueueChoice | null>(null);
  // A link of a row or a card does one act at once, with no page load: it chooses a queue item
  // (STU-LY-6), or it opens its record in the panel. A title link inside a cell editor stops there, so it
  // does not start the inline edit as well (`takeFrameLink`).
  // A row click, Previous and Next choose an item the same way: `sel`, and the focus moves to the item.
  const chooseItem = (id: string) => {
    go((s) => ({ ...closeRecord(s), selected: id }));
    setChoice((c) => ({ id, n: (c?.n ?? 0) + 1 }));
  };
  const onLinkClick = (e: React.MouseEvent) => {
    const a = e.target instanceof Element ? e.target.closest("a[href]") : null;
    const act = takeFrameLink(e, a?.getAttribute("href"), queueObject !== null, !!a?.closest("[data-cell-edit]"));
    if (act?.kind === "choose") {
      chooseItem(act.id);
    } else if (act) {
      go((s) => openRecord(s, act.object, act.id));
    }
  };

  // The Columns menu (STU-LY-2b) lists the columns of the main table of a table workspace.
  const tableColumns = useMemo(() => {
    if (built.page.layout !== "table_workspace") return [] as { key: string; label: string }[];
    const v = detail.views.find((x) => x.id === built.page.regions.main?.[0]);
    const m = v ? mapView(v, ctx) : null;
    const f = m && m.kind === "node" ? (m.node.props.data as { fields?: { key: string; label?: string }[] } | undefined)?.fields : undefined;
    return Array.isArray(f) ? f.map((x) => ({ key: x.key, label: x.label || x.key })) : [];
  }, [built.page.layout, built.page.regions, detail.views, ctx]);
  const tableHeader = tableColumns.length > 1 ? (
    <ColumnsMenu columns={tableColumns} hidden={parseHidden(state.hide)}
      onToggle={(k) => update((s) => toggleHidden(s, k, tableColumns))} onShowAll={() => update(showAll)} />
  ) : undefined;

  const periodControl = period ? (
    <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1" data-dashboard-period>
      <span className="text-xs text-muted-foreground" data-period-field={period.key}>{`By ${period.label}`}</span>
      <SelectButton label={`Period of the dashboard, by ${period.label}`} value={activePeriod ?? "all"} widthClass="w-44"
        options={PERIODS.map((p) => ({ value: p.id, label: p.label }))}
        onChange={(v) => update((s) => withPeriod(s, v))} />
    </div>
  ) : undefined;

  const renderView = (id: string) => {
    const view = detail.views.find((v) => v.id === id);
    const model = view ? mapView(view, ctx) : null;
    if (!model) return null;
    switch (model.kind) {
      case "node": {
        const preset = built.page.layout;
        // A board of the `board` preset shows one lane at a time on a phone (STU-LY-4b).
        // The columns that a member hid in a table workspace (STU-LY-2b).
        // The period of a dashboard adds one date filter to the source of each tile and of the worklist (STU-LY-7b).
        const objName = objectOfView(id);
        const spec = preset === "board" ? phoneSwitch(model.node)
          : preset === "table_workspace" && id === built.page.regions.main?.[0]
            ? hideNode(model.node, parseHidden(state.hide))
            : preset === "dashboard" && period && activePeriod
              ? periodNode(model.node, periodRange(period.key, fieldsOf(objName).find((f) => f.key === period.key)?.type ?? "",
                activePeriod, new Date()))
              : isQueue(preset) && id === built.page.regions.list?.[0] ? queueListNode(model.node) : model.node;
        const node = <GenerativeUINode spec={spec} />;
        const src = spec.props.source as { action: string; args?: Record<string, unknown> } | undefined;
        // The list of a queue (STU-LY-6) has the same states, and an empty queue says "All clear".
        const queue = preset === "work_queue" || preset === "approval_queue";
        if ((preset === "table_workspace" || preset === "board" || queue) && src
          && id === (queue ? built.page.regions.list?.[0] : built.page.regions.main?.[0])) {
          const object = detail.objects.find((o) => o.name === viewObjectName(view!, controls.actions));
          // The pane shows an item only from a detail view of the list's own object (see `case "detail"`).
          const paneView = queue ? detail.views.find((v) => v.id === built.page.regions.detail?.[0]) : undefined;
          const marks = !!paneView && mapView(paneView, ctx)?.kind === "detail"
            && viewObjectName(paneView, controls.actions) === viewObjectName(view!, controls.actions);
          return (
            <LayoutList source={src} door={door} active={listActive}
              noun={pluralOf(object?.label || object?.name || "")} shape={preset === "board" ? "board" : "rows"}
              allClear={queue} more={fromTile !== null && bar?.lens.view === id} selected={queue ? state.selected : null} marks={marks}
              onClear={clearList}>{node}</LayoutList>
          );
        }
        // A tile of a dashboard (STU-LY-7) or of App Home (LOOK-1): its own loading, error and empty state, so one
        // tile never blanks the page.
        const tiled = preset === "dashboard" || preset === "app_home";
        if (tiled && src && (view?.block === "stat" || view?.block === "chart")) {
          // The tile opens the page that draws a list of its object, when the app has one (STU-LY-7b). Back returns.
          // The list keeps the filter of the tile and the period (STU-LY-7c). A loading, refused or failed tile
          // draws no link (`footer`).
          const to = linkOf(view.id);
          const title = view.title?.trim() || view.id;
          const link = to ? (
            <Button variant="ghost" size="sm" icon="ArrowRight"
              onClick={() => go((s) => withTileLink(enterPage(s, to), view.id, built.page.id, activePeriod))}
              aria-label={`Open the list: ${title}`}>Open the list</Button>
          ) : null;
          const pick = chartPicks.get(view.id) ?? null;
          return (
            <div className="flex flex-col gap-1" data-dashboard-tile={view.id}>
              <LayoutList source={src} door={door} active={0} tile shape="tile" footer={link}
                noun={title.toLowerCase()} onClear={() => update(clearedBar)}>
                {pick ? <ChartPickContext.Provider value={pick}>{node}</ChartPickContext.Provider> : node}
              </LayoutList>
            </div>
          );
        }
        // The worklist of a dashboard has the same states and the same Retry as a tile. On App Home it is
        // "Needs you", and an empty one is a success: "All clear" (LOOK-1). A view that the page also names in
        // `recent` draws in both parts, so it never says "All clear" there.
        if (tiled && src && built.page.regions.worklist?.includes(id)) {
          const home = preset === "app_home";
          const object = home ? detail.objects.find((o) => o.name === viewObjectName(view!, controls.actions)) : undefined;
          const noun = home && object ? pluralOf(object.label || object.name) : (view!.title || view!.id).toLowerCase();
          return (
            <LayoutList source={src} door={door} active={0} tile shape="rows" period={periodText}
              allClear={home && !built.page.regions.recent?.includes(id)}
              noun={noun} onClear={() => update(clearedBar)}>{node}</LayoutList>
          );
        }
        // The recent rows of App Home have the same states and the same Retry (LOOK-1).
        if (preset === "app_home" && src && built.page.regions.recent?.includes(id)) {
          return (
            <LayoutList source={src} door={door} active={0} tile shape="rows"
              noun={(view!.title || view!.id).toLowerCase()} onClear={() => update(clearedBar)}>{node}</LayoutList>
          );
        }
        if (!bar || id !== bar.lens.view || !src) return node;
        return (
          <FilteredList source={src} door={door} active={listActive} more={fromTile !== null}
            onClear={clearList}>{node}</FilteredList>
        );
      }
      case "loading":
        return <p role="status" className={`${PANEL} text-sm text-muted-foreground`}>Loading…</p>;
      case "problem":
        return <p role="status" className={`${PANEL} text-sm text-muted-foreground`}>{model.reason}</p>;
      case "form":
        // STU task 4848: a form whose submit is a logic action draws its own inputs and lines.
        if (model.logic) {
          return (
            <div className={PANEL}>
              <StudioLogicForm spec={model.logic} door={door} action={model.action} view={model.view}
                title={model.title} targets={targets} declared={detail.objectNames} />
            </div>
          );
        }
        return (
          <div className={PANEL}>
            <StudioForm fields={model.fields} door={door} action={model.action} object={model.object} view={model.view} title={model.title}
              targets={targets} declared={detail.objectNames} submitLabel="Add record" savedMessage="Record added" />
          </div>
        );
      case "tree":
        return <div className={PANEL}><StudioTree model={model} door={door} /></div>;
      case "core":
        // BRAIN-8b-2: the CRM records or the project tasks that this member can read. A new list starts at page 1.
        return <StudioCoreTable key={`${door.scope}:${view!.id}:${model.action}`} model={model} door={door} />;
      case "code":
        // L1b: one cell, over the door of the app. The route follows the `access` of the package answer (D4).
        // With the client flag off, `renderView` gives null and the cell is the "not built" card.
        if (!CODE_SCREENS_ON) return null;
        return (
          <div className={PANEL} data-code-view={view!.id}>
            <CodeScreenCell pkg={pkg} access={detail.access} from={draft || detail.draft ? "draft" : "live"} screen={model.screen} door={door} version={draft ? filesKey : liveScreenVersion(detail.liveVersion)}
              stay={inside} rights={screenRights} pickWords={pickWordsOf(detail.name, detail.objects)} />
          </div>
        );
      case "recordPdf":
        // ONE-2: a draft has no stored file, so the block gives no file address.
        if (draft) return <p role="status" className={`${PANEL} text-sm text-muted-foreground`}>The PDF of a record shows after a publish.</p>;
        // The block acts on the picked record of the page, and never on the first record (STU-D13d).
        return (
          <div className={PANEL}>
            <StudioRecordPdf model={model} door={door} selected={state.selected}
              fileHref={(rid, fid) => recordFileUrl(detail.id, model.object, rid, fid)} />
          </div>
        );
      case "calendar":
        // The block draws its own card. A record link opens in the panel through `onLinkClick`.
        return <StudioCalendar model={model} door={door}
          onOpenRecord={(rid) => go((s) => openRecord(s, model.object, rid))} />;
      case "detail": {
        // The item of a queue reads the list's own source, so it shows only a row that the list shows.
        if (isQueue(built.page.layout) && id === built.page.regions.detail?.[0]) {
          const listView = detail.views.find((v) => v.id === built.page.regions.list?.[0]);
          const listModel = listView ? mapView(listView, ctx) : null;
          const listSource = listModel?.kind === "node"
            ? (listModel.node.props.source as { action: string; args?: Record<string, unknown> } | undefined) : undefined;
          if (!listView || !listSource) return null;
          if (viewObjectName(view!, controls.actions) !== viewObjectName(listView, controls.actions)) {
            return <p role="status" className={`${PANEL} text-sm text-muted-foreground`}>The item and the list show different objects.</p>;
          }
          return <QueuePane fields={model.fields} source={listSource} door={door} selected={state.selected} choice={choice}
            onChoose={chooseItem} />;
        }
        return <DetailCell model={model} door={door} selected={state.selected} onPick={setSelected} />;
      }
    }
  };

  // The empty pass marks each view, so the probe finds the empty state of each one. `contents` adds no box.
  const drawView = probeEmpty
    ? (id: string) => {
      const node = renderView(id);
      return node == null ? node : <div data-probe-view={id} className="contents">{node}</div>;
    }
    : renderView;
  // ONE-2: inside the IDE, each cell holds its own error. A save (a new door scope) tries the cell again.
  const drawCell = inside
    ? (id: string) => {
      let node: React.ReactNode = null;
      try {
        node = drawView(id);
      } catch (error) {
        node = <Rethrow error={error} />;
      }
      if (node === null || node === undefined || typeof node === "boolean") return node;
      const label = detail.views.find((v) => v.id === id)?.title?.trim() || id;
      return <LayoutBoundary key={`${door.scope}:${id}`} layout={label}>{node}</LayoutBoundary>;
    }
    : drawView;

  // "New <Object>" (STU-AF6): one button for each object that the page lists and the app can create.
  const adds = useMemo(() => newButtons(
    cells.flatMap((c) => {
      const v = detail.views.find((x) => x.id === c.view);
      return v && (v.block === "table" || v.block === "board") ? [viewObjectName(v, controls.actions)] : [];
    }), detail.objects, controls.actions, controls.owner, controls.can),
  [cells, detail.views, detail.objects, controls.actions, controls.owner, controls.can]);
  const countRows = useMemo(() => sections.flatMap((s) => s.rows).filter((r) => r.count).map((r) => {
    const p = built.pages.find((x) => x.id === r.page);
    // SHARE-1g-2: the server answers 0 for records that the member does not see. So such a row asks for no count.
    const source = p && !hidesRecords(controls, pageObject(p, detail.views, controls.actions), detail.objects)
      ? countSourceFor(p, detail.views, detail.objects, controls.actions) : null;
    const object = source ? detail.objects.find((o) => source.action === `object:${o.name}.list`) : undefined;
    return { page: r.page, source: source ? sourceWithMe(source, email, object) : null };
  }), [sections, built.pages, detail.views, detail.objects, controls.actions, email]);
  const counts = useRailCounts(door, countRows);
  const { isMobile } = useViewMode();
  // The owner verbs sit in the app bar on a desktop. A phone bar is too narrow, so they sit in the
  // toolbar above the page there, and the title keeps its room. The floor view draws neither.
  // STU-UX-1 (dark by STU-LAND): with the plain-words dialog on, the install and the end date sit in
  // the owner bar. Off, the toolbar holds the install panel and the end-date bar, as before.
  // SHARE-1f-2: a page of a member with no role says the sentence once, in the card of its form or here.
  // SHARE-1g-2: a member who reads nothing, with no page in the address and no row in the rail, gets one calm sentence.
  const nothing = pageParam === null && !opened && sections.length === 0 && seesNothing(controls, detail.objects);
  const words = readOnlyWords({ ...controls, objects: detail.objects });
  // SHARE-1g-2: a code screen of outside data works with no role of the app, so the bar does not say "you cannot see".
  const core = seesNothing(controls, detail.objects) && usesOutside(controls.actions, detail.connectionReads) && drawsOutside(built.page, detail.views, controls.actions);
  const said = nothing || core || !!controls.can && cells.some((c) => {
    const v = detail.views.find((x) => x.id === c.view);
    const m = v ? mapView(v, ctx) : null;
    return m?.kind === "problem" && m.reason === words;
  });
  // What the app states of itself, for the terms of a share with a team (SHARE-3a-2b).
  const about = { purpose: detail.purpose, labels: objectLabels(detail.objects) };
  const ownerBar = !parts.ownerBar ? null : controls.owner ? (
    <>
      {INSTALL_WORDS_ON && <AppInstallBar pkg={pkg} purpose={detail.purpose} labels={objectLabels(detail.objects)} />}
      <AppAccessButton pkg={pkg} name={detail.name} app={about} />
      <Button variant="secondary" size="sm" icon="Code" href={buildHref(pkg)}>Open in Studio IDE</Button>
      <DeletePackageButton id={pkg} onDeleted={onDeleted} />
    </>
  ) : writesAny(controls) || said ? null : <span role="status" className="text-xs text-muted-foreground">{words}</span>;
  // The floor view has no rail, so its page picker comes first in the toolbar (STU-D23a-2). It
  // offers the rows of the rail and picks through `setPage`, as a row of the rail does.
  const floorPick = floorPages(parts, sections);
  // The floor view keeps "New <Object>" and drops the end-date bar. With no part left, no toolbar row.
  const lifetimeBar = parts.lifetime && !INSTALL_WORDS_ON;
  const toolbarShown = lifetimeBar || adds.length > 0 || (isMobile && ownerBar !== null) || floorPick !== null;
  const toolbar = (
    <>
      {floorPick ? (
        <SelectButton label="Page" value={built.page.id} widthClass="w-48" options={floorPick} onChange={setPage} />
      ) : null}
      {lifetimeBar ? <PackageLifetimeBar pkg={pkg} /> : null}
      {lifetimeBar && controls.owner && !SHARE_ON ? <InstallConsent pkg={pkg} scope="org" /> : null}
      {adds.map((b) => {
        const o = detail.objects.find((x) => x.name === b.object);
        return o ? <StudioNewButton key={b.object} button={b} object={o} door={door} targets={targets}
          declared={detail.objectNames} /> : null;
      })}
      {isMobile ? ownerBar : null}
    </>
  );

  return (
    <StudioDataContext.Provider value={door}>
      <StudioAppFrame title={detail.name.trim() || "App"} back={inside ? undefined : { href: "/studio", label: "Back to Studio" }}
        contained={inside} untitled={untitled}
        actions={isMobile ? undefined : ownerBar}
        floor={parts.floor} subtitle={floorSubtitle(parts, session?.user)}
        rail={railed && parts.rail && !nothing ? { sections, activePage: built.page.id, onPick: setPage, counts } : undefined}>
      <div className="flex h-full flex-col" onClickCapture={onLinkClick}>
      {above ? <div className="shrink-0 px-3 pt-3 empty:hidden sm:px-4 sm:pt-4">{above}</div> : null}
      <div className="min-h-0 flex-1">
      {nothing ? <div className="p-3 sm:p-4"><EmptyState icon="Lock" message={words} /></div> : <StudioPage bare codeFirst={codeFirst} title={detail.name.trim() || "App"}
        manifest={manifest} pageId={built.page.id} state={state} onTab={setTab} foldScope={pkg}
        renderCount={(c) => {
          if (hidesRecords(controls, c.object, detail.objects)) return null;
          const o = detail.objects.find((x) => x.name === c.object);
          return <HeaderCount object={c.object} door={door} label={c.label || pluralOf(o?.label || o?.name || c.object)} />;
        }}
        homeGreeting={homeGreeting(session?.user?.name, hour)}
        onCloseSide={() => setSelected(null)} renderView={drawCell} toolbar={toolbarShown ? toolbar : undefined}
        tableHeader={tableHeader} layoutHeader={periodControl}
        record={opened && recordObject ? {
          title: titled && titled.id === opened.id ? titled.text : recordObject.label || recordObject.name,
          full: recordFull(parts, opened.full),
          onClose: () => go(closeRecord),
          onFull: parts.toPanel ? (full) => go((s) => withFullPage(s, full)) : undefined,
          backLabel: built.page.title || "the page",
          body: (
            <StudioRecord object={recordObject} objects={detail.objects} declared={detail.objectNames} recordId={opened.id} door={door}
              actions={controls.actions} owner={controls.owner} can={controls.can} tab={opened.tab}
              onTab={(t) => go((s) => withRecordTab(s, t))} recordBase={recordBase} onTitle={onTitle}
              onDeleted={() => go(closeRecord)} />
          ),
        } : null}
        filterBar={bar && parts.filterBar ? (
          <>
          {/* The tile that opened this list (STU-LY-7c). Clear shows every record again, on the same page. */}
          {fromTile ? (
            <div role="group" aria-label="The filter of a dashboard tile" className="flex flex-wrap items-center gap-2" data-tile-from={fromTile.tile}>
              <Badge tone="primary" icon="Filter">{fromTile.words ? `From ${fromTile.title}: ${fromTile.words}` : `From ${fromTile.title}`}</Badge>
              <Button variant="ghost" size="sm" icon="X" aria-label={`Clear the filter from ${fromTile.title}`}
                onClick={() => update(clearedTile)}>Clear</Button>
            </div>
          ) : null}
          {/* The saved views of the list's object (STU-AF-10b-2), over the shared ViewChips. */}
          {target && !draft ? (
            <StudioSavedViews key={studioStripKey(pkg, target.object, built.page.id, state.tab)} pkg={pkg} object={target.object} fields={bar.fields}
              allLabel={`All ${pluralOf(detail.objects.find((o) => o.name === target.object)?.label || target.object)}`}
              state={state} owner={controls.owner} update={update} />
          ) : null}
          <StudioFilterBar fields={bar.fields} chips={chipsOf(bar.fields)} searchKey={searchKeyOf(bar.fields)}
            bar={bar.value} layouts={bar.layouts} layout={bar.layout} lanes={bar.lanes}
            group={state.group ?? null} active={activeCount(bar.fields, bar.value)}
            onQ={(q) => update((s) => withQ(s, q))}
            onFilter={(k, v) => update((s) => withFilter(s, k, v))}
            onSort={(v) => update((s) => withSort(s, v))}
            onLayout={(l) => update((s) => withLayout(s, l))}
            onGroup={(g) => update((s) => withGroup(s, g))}
            onClear={() => update(clearedBar)} />
          </>
        ) : undefined} />}
      </div>
      </div>
      </StudioAppFrame>
    </StudioDataContext.Provider>
  );
}
