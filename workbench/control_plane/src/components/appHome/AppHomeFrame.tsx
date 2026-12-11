"use client";

/**
 * The App Home frame (AH-1, `navigation_shell.md` §4.6.2, D253).
 *
 * One page for an app with many parts: the header, up to 4 numbers, up to 12
 * places, up to 5 rows that need the member and up to 6 recent rows. An app
 * gives each region its own read, and the frame draws it.
 *
 * The rules (§4.6.3):
 *
 * - **The frame computes nothing.** It draws the values of the reads. It
 *   counts no row and sums no figure. "See all" carries no count.
 * - **Each region fails alone.** Each has its own loading, empty and error
 *   state, and its own error boundary. One failed read never blanks the page.
 * - **An empty region teaches.** It says what is empty and gives one next act.
 *   An empty Needs me says "All clear".
 * - **The phone shows one column, in the spec order.** The numbers scroll in
 *   one row there.
 * - **One look.** Parts from `components/ui/`, and the tokens only.
 *
 * The frame is a page under the app's `AppTopBar`, so its title is an `<h2>`
 * (`PageHeader`) and each region title is an `<h3>`.
 *
 * AH-6 (§4.6.9b): the frame draws in the canvas of its app's own page, beside
 * the app's side navigation (`appHomeView.tsx`). Its title is
 * "<App> dashboard".
 *
 * Fence: `appHome.test.tsx`.
 */
import Link from "next/link";
import { Component, type ErrorInfo, type ReactNode } from "react";

import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import { PageHeader } from "@/components/PageHeader";
import Button from "@/components/ui/Button";
import { CardTile } from "@/components/ui/CardTile";
import { Skeleton, SkeletonRows } from "@/components/ui/Skeleton";
import { StatTile } from "@/components/ui/StatTile";

import {
  dashboardName,
  HOME_LIMITS,
  HOME_LIST_ANCHOR,
  NEEDS_CLEAR,
  regionError,
  regionView,
  type HomeEmpty,
  type HomeNumber,
  type HomePlace,
  type HomeRow,
  type RegionRead,
} from "./model";

// ── The parts each region shares ────────────────────────────────────────────

/** A render fault in one region draws that region's error, and no other. */
class RegionBoundary extends Component<{ what: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(`app home: the ${this.props.what} region failed`, error, info.componentStack);
  }

  render(): ReactNode {
    return this.state.failed ? <RegionError message={regionError(this.props.what)} /> : this.props.children;
  }
}

export function RegionError({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div data-home-error="" role="status" className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-card p-3 text-sm text-muted-foreground">
      <Icon name="AlertCircle" size={16} className="shrink-0 text-destructive" aria-hidden />
      <span className="min-w-0 flex-1 break-words">{message}</span>
      {retry ? (
        <Button variant="secondary" size="sm" icon="RotateCw" onClick={retry}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}

function RegionEmpty({ empty, tone = "muted" }: { empty: HomeEmpty; tone?: "muted" | "success" }) {
  return (
    <div data-home-empty="" className="rounded-xl border border-dashed border-border">
      <EmptyState
        icon={tone === "success" ? "CheckCircle2" : "Sparkles"}
        tone={tone}
        message={empty.message}
        hint={empty.hint}
        action={empty.action}
        className="p-5"
      />
    </div>
  );
}

/** A region: its title, its link to the full page, and its body. */
function Region({
  id,
  title,
  more,
  children,
}: {
  id: "places" | "needs" | "recent" | "list" | "own";
  title: string;
  /** The link to all rows, shown when the region holds more than it draws. */
  more?: { label: string; href: string } | null;
  children: ReactNode;
}) {
  const head = id === "list" ? HOME_LIST_ANCHOR : `app-home-${id}`;
  return (
    <section data-home-region={id} aria-labelledby={head} className="flex min-w-0 flex-col gap-2">
      <div className="flex min-w-0 items-baseline justify-between gap-2">
        <h3 id={head} className="text-sm font-semibold text-foreground">
          {title}
        </h3>
        {more ? (
          <Link data-home-more="" href={more.href} className="cc-link shrink-0 rounded-sm text-xs text-primary hover:underline">
            {more.label}
          </Link>
        ) : null}
      </div>
      {children}
    </section>
  );
}

// ── Header ──────────────────────────────────────────────────────────────────

export interface HomeHeaderProps {
  /**
   * The app name. The header says "<app> dashboard" (`dashboardName`, AH-6),
   * so no app names its Home in its own words.
   */
  app: string;
  /** One sentence about the state of the app for this member, from a read. */
  sentence?: string;
  /** True while the sentence's read runs and there is no sentence yet. */
  loading?: boolean;
  /** The sentence's read failed. The name and the job still show. */
  error?: string | null;
  /** The one main job of the app (§4.6.2: one main job). */
  job?: { label: string; icon?: string; onClick: () => void };
  /** A small control beside the job, such as "Open on" (§4.6.5). */
  aside?: ReactNode;
}

export function HomeHeader({ app, sentence, loading = false, error = null, job, aside }: HomeHeaderProps) {
  let subtitle: ReactNode = sentence;
  // Words, not a skeleton bar: `PageHeader` draws the subtitle in a `<p>`,
  // and a bar is a `<div>`, which a `<p>` may not hold.
  if (sentence === undefined && loading) subtitle = "Loading the summary…";
  else if (sentence === undefined && error) subtitle = regionError("the summary");
  return (
    <div data-home-region="header">
      <PageHeader
        title={dashboardName(app)}
        subtitle={subtitle}
        className="mb-0"
        actions={
          job || aside ? (
            <>
              {aside}
              {job ? (
                <Button icon={job.icon ?? "Plus"} onClick={job.onClick}>
                  {job.label}
                </Button>
              ) : null}
            </>
          ) : undefined
        }
      />
    </div>
  );
}

// ── Numbers ─────────────────────────────────────────────────────────────────

export function HomeNumbers({
  read,
  empty,
  wrap = false,
}: {
  read: RegionRead<HomeNumber>;
  empty: HomeEmpty;
  /** Two tiles to a row that wraps on a phone, in place of one row that scrolls (CRM 1c). */
  wrap?: boolean;
}) {
  const row = wrap ? NUMBERS_WRAP : NUMBERS_ROW;
  const cell = wrap ? NUMBER_CELL_WRAP : NUMBER_CELL;
  const view = regionView(read, HOME_LIMITS.numbers);
  let body: ReactNode;
  if (view.kind === "loading") {
    body = (
      <div role="status" aria-busy="true" aria-label="Loading numbers" className={row}>
        {Array.from({ length: HOME_LIMITS.numbers }, (_, i) => (
          <Skeleton key={i} className={`h-20 ${cell}`} />
        ))}
      </div>
    );
  } else if (view.kind === "error") {
    body = <RegionError message={view.message} retry={read.refresh} />;
  } else if (view.kind === "empty") {
    body = <RegionEmpty empty={empty} />;
  } else {
    body = (
      <div data-home-numbers="" className={row}>
        {view.shown.map((n) => (
          <div key={n.key} className={cell}>
            <StatTile
              href={n.href}
              countUp={false}
              s={{
                label: n.label,
                value: n.value,
                unit: n.unit,
                delta: n.delta,
                deltaLabel: n.deltaLabel,
                period: n.period,
                good: n.good,
                icon: n.icon,
              }}
            />
          </div>
        ))}
      </div>
    );
  }
  return (
    <section data-home-region="numbers" aria-label="Numbers" className="min-w-0">
      {body}
    </section>
  );
}

/**
 * One scrolling row on a phone (§4.6.3 rule 9), four columns on a wide page.
 * The width of the page decides, not of the window, because the shell rail
 * takes room (DESIGN_SYSTEM §6).
 */
const NUMBERS_ROW = "flex min-w-0 snap-x gap-3 overflow-x-auto pb-1 @2xl:grid @2xl:grid-cols-4 @2xl:overflow-visible @2xl:pb-0";
// One tile in the row. A narrow row shows two tiles and a part of the third,
// so the member sees that the row scrolls (§4.6.3 rule 9). A wide row is a
// grid of four, and the basis then has no effect.
const NUMBER_CELL = "min-w-0 shrink-0 basis-[40%] snap-start @2xl:basis-auto";
// The wrapping form (CRM 1c): two columns on a phone, four on a wide page. No
// tile is cut by the edge, and none hides behind a scroll.
const NUMBERS_WRAP = "grid min-w-0 grid-cols-2 gap-3 @2xl:grid-cols-4";
const NUMBER_CELL_WRAP = "min-w-0";

// ── Places ──────────────────────────────────────────────────────────────────

export function HomePlaces({
  read,
  title,
  all,
  empty,
}: {
  read: RegionRead<HomePlace>;
  /** The region title, such as "Spaces". */
  title: string;
  /** The page of every place, as "All spaces". */
  all: { label: string; href: string };
  empty: HomeEmpty;
}) {
  const view = regionView(read, HOME_LIMITS.places);
  let body: ReactNode;
  if (view.kind === "loading") {
    body = (
      <div role="status" aria-busy="true" aria-label={`Loading ${title.toLowerCase()}`} className={PLACES_GRID}>
        {Array.from({ length: 3 }, (_, i) => (
          <Skeleton key={i} className="h-20 w-full" />
        ))}
      </div>
    );
  } else if (view.kind === "error") {
    body = <RegionError message={view.message} retry={read.refresh} />;
  } else if (view.kind === "empty") {
    body = <RegionEmpty empty={empty} />;
  } else {
    body = (
      <ul data-home-places="" className={PLACES_GRID}>
        {view.shown.map((p) => (
          <li key={p.key} className="min-w-0">
            <CardTile href={p.href} title={p.title} line={p.line} icon={p.icon} detail={p.detail} />
          </li>
        ))}
      </ul>
    );
  }
  return (
    <Region id="places" title={title} more={view.kind === "ready" && view.more ? all : null}>
      {body}
    </Region>
  );
}

const PLACES_GRID = "grid min-w-0 grid-cols-1 gap-3 @lg:grid-cols-2 @4xl:grid-cols-3";

// ── Needs me and Recent ────────────────────────────────────────────────────

function Rows({ rows, name }: { rows: readonly HomeRow[]; name: string }) {
  return (
    <ul data-home-rows={name} className="flex min-w-0 flex-col rounded-xl border border-border bg-card p-1 glass:border-transparent glass:bg-secondary">
      {rows.map((r) => (
        <li key={r.key} className="min-w-0">
          <Link
            href={r.href}
            className="cc-link flex min-w-0 items-center gap-2 rounded-lg px-2 py-2 text-sm hover:bg-muted/40"
          >
            {r.icon ? <Icon name={r.icon} size={14} className="shrink-0 text-muted-foreground" aria-hidden /> : null}
            {r.sub ? (
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-foreground">{r.title}</span>
                <span className="truncate text-xs text-muted-foreground">{r.sub}</span>
              </span>
            ) : (
              <span className="min-w-0 flex-1 truncate text-foreground">{r.title}</span>
            )}
            {r.meta ? <span className="shrink-0 text-xs text-muted-foreground">{r.meta}</span> : null}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function RowRegion({
  id,
  title,
  read,
  limit,
  all,
  empty,
  tone,
  door,
}: {
  id: "needs" | "recent" | "list";
  title: string;
  read: RegionRead<HomeRow>;
  limit: number;
  all: string;
  empty: HomeEmpty;
  tone?: "muted" | "success";
  /**
   * A door to the page that owns the full answer, shown in each state in the
   * place of "See all" (AH-5: "Full reports"). Its page lists more than the
   * region, so it carries no count.
   */
  door?: { label: string; href: string };
}) {
  const view = regionView(read, limit);
  let body: ReactNode;
  if (view.kind === "loading") body = <SkeletonRows count={3} label={`Loading ${title.toLowerCase()}`} />;
  else if (view.kind === "error") body = <RegionError message={view.message} retry={read.refresh} />;
  else if (view.kind === "empty") body = <RegionEmpty empty={empty} tone={tone} />;
  else
    body = (
      <>
        <Rows rows={view.shown} name={id} />
        {read.note ? (
          <p data-home-note="" role="status" className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Icon name="AlertCircle" size={14} className="mt-px shrink-0 text-destructive" aria-hidden />
            <span className="min-w-0 break-words">{read.note}</span>
          </p>
        ) : null}
      </>
    );
  const more = door ?? (view.kind === "ready" && view.more ? { label: "See all", href: all } : null);
  return (
    <Region id={id} title={title} more={more}>
      {body}
    </Region>
  );
}

export function HomeNeeds({ read, all, empty = NEEDS_CLEAR }: { read: RegionRead<HomeRow>; all: string; empty?: HomeEmpty }) {
  return <RowRegion id="needs" title="Needs me" read={read} limit={HOME_LIMITS.needs} all={all} empty={empty} tone="success" />;
}

export function HomeRecent({
  read,
  all,
  empty,
  door,
}: {
  read: RegionRead<HomeRow>;
  all: string;
  empty: HomeEmpty;
  /** A fixed door in the place of "See all", such as "Full reports" (AH-5). */
  door?: { label: string; href: string };
}) {
  return <RowRegion id="recent" title="Recent" read={read} limit={HOME_LIMITS.recent} all={all} empty={empty} door={door} />;
}

/**
 * A region that the app draws itself, such as the pinned funnels of the CRM
 * (CRX 5e). The frame gives it the title and the place. The app passes it as `own`.
 */
export function HomeOwn({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Region id="own" title={title}>
      {children}
    </Region>
  );
}

/**
 * The props of the optional list under the places (AH-3). An app may draw one
 * short list there, such as the projects that need attention (§4.6.7). Its
 * title is the anchor of a number tile that opens it: `app-home-list`.
 */
export interface HomeListProps {
  title: string;
  read: RegionRead<HomeRow>;
  /** The most rows it draws. The app passes a larger limit to show every row. */
  limit: number;
  all: string;
  empty: HomeEmpty;
  tone?: "muted" | "success";
}

export function HomeList({ title, read, limit, all, empty, tone }: HomeListProps) {
  return <RowRegion id="list" title={title} read={read} limit={limit} all={all} empty={empty} tone={tone} />;
}

// ── The frame ───────────────────────────────────────────────────────────────

export interface AppHomeFrameProps {
  header: HomeHeaderProps;
  numbers: { read: RegionRead<HomeNumber>; empty: HomeEmpty; wrap?: boolean };
  places: { read: RegionRead<HomePlace>; title: string; all: { label: string; href: string }; empty: HomeEmpty };
  /** An optional short list under the places (AH-3), such as "Need attention". */
  list?: HomeListProps;
  /** An optional region of the app's own under the places (`HomeOwn`). It fails alone, as each region. */
  own?: { what: string; node: ReactNode } | null;
  needs: { read: RegionRead<HomeRow>; all: string; empty?: HomeEmpty };
  recent: { read: RegionRead<HomeRow>; all: string; empty: HomeEmpty; door?: { label: string; href: string } };
}

/**
 * The five regions, in the spec order, in one column. A wide page puts Needs
 * you and Recent side by side, and keeps the order for a screen reader. An
 * app's optional list sits under the places, before Needs me.
 */
export function AppHomeFrame({ header, numbers, places, list, own, needs, recent }: AppHomeFrameProps) {
  return (
    <div data-app-home="" className="@container flex min-w-0 flex-col gap-5">
      <RegionBoundary what="the header">
        <HomeHeader {...header} />
      </RegionBoundary>
      <RegionBoundary what="the numbers">
        <HomeNumbers {...numbers} />
      </RegionBoundary>
      <RegionBoundary what={places.title.toLowerCase()}>
        <HomePlaces {...places} />
      </RegionBoundary>
      {list ? (
        <RegionBoundary what={list.title.toLowerCase()}>
          <HomeList {...list} />
        </RegionBoundary>
      ) : null}
      {own ? <RegionBoundary what={own.what}>{own.node}</RegionBoundary> : null}
      <div className="grid min-w-0 grid-cols-1 gap-5 @4xl:grid-cols-2">
        <RegionBoundary what="what needs you">
          <HomeNeeds {...needs} />
        </RegionBoundary>
        <RegionBoundary what="recent changes">
          <HomeRecent {...recent} />
        </RegionBoundary>
      </div>
    </div>
  );
}

export default AppHomeFrame;
