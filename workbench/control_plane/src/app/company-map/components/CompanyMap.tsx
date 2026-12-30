"use client";

/**
 * The Company map (MAP-2, task 5811, `proactive_agent.md` §13.10): the sales
 * stretch, from an enquiry to an order won, with the leaks below each stage.
 *
 * Interaction: a member opens the map, sees the money flow from Enquiries to
 * Orders won, and reads "Where to look first" beside it. A press on a leak (on
 * the canvas, or on its button below it) opens its panel. A press on a stage
 * opens the CRM view "Sales map" at that stage, with the same split and owner
 * filter (MAP-10). There the stage opens in the panel.
 * A row's act opens the records behind the leak, and "Ask Mira about this"
 * puts the leak in the chat. The canvas has no act of its own. On a phone the
 * stages are a list, and "Where to look first" follows it with the same acts.
 *
 * ⚠️ This file computes nothing. Each figure comes from the route, and
 * `../lib/companyMap.ts` holds the spec, the order of the panel and the words.
 */

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import LiveChart from "@/components/LiveChart";
import Button from "@/components/ui/Button";
import InfoTip from "@/components/ui/InfoTip";
import { SelectButton } from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useViewMode } from "@/components/ViewModeProvider";
import { theme } from "@/lib/charts/theme.mjs";
import { useNumberSystem } from "@/lib/numberSystem";
import { openAssistant } from "@/lib/shell/assistant";
import { useMode } from "@/lib/theme/surfaces";
import { type CachedResource, useCachedResource } from "@/lib/useCachedResource";
import { pushOnPlainClick } from "@/app/crm/lib/history";
import { getCompanyMap, getLeakRecords, mapKey, type MapRead } from "../lib/api";
import {
  allLeaks,
  askText,
  mapError,
  mapNotes,
  mapSpec,
  money,
  pagerText,
  panelRows,
  phoneStages,
  pickOf,
  recordHref,
  recordsEmpty,
  recordsKey,
  recordsView,
  slotOf,
  SPLITS,
  stagePanel,
  stripLine,
  type CompanyMapReport,
  type MapPick,
  type MapRecords,
  type PanelRow,
  type RecordsState,
  type RecordsView,
} from "../lib/companyMap";
import { parseStretch, salesMapHref, writeStretch, type StretchView } from "../lib/stretchUrl";

/** 12 px at each width (UX_RUBRIC.md U15), as the CRM's flow chart. */
const CHART_SCALE = 0.5;

/** The Company map: the Sales stretch today. A stage opens it in the CRM (D283, point 5). */
export default function CompanyMap() {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const { isMobile } = useViewMode();
  const read = parseStretch(new URLSearchParams(params.toString()));
  // A stage opens in the CRM, so a stage in an old link opens nothing here, and the next change stays on the map.
  const shown = read.pick?.kind === "stage" ? { ...read, pick: null } : read;

  // The URL follows what is open (M13): the split, the scope and the pick.
  const go = (view: StretchView) => {
    if (view.pick?.kind === "stage") return router.push(salesMapHref(view));
    const next = new URLSearchParams(params.toString());
    writeStretch(next, view);
    const q = next.toString();
    router.replace(q ? `${path}?${q}` : path, { scroll: false });
  };

  return (
    <div className="flex h-full min-h-0 flex-col" data-company-map="">
      <SalesStretch
        view={shown}
        onView={go}
        stagesLeave
        head={(report) => (
          <AppTopBar
            title="Company map"
            subtitle={report ? `Sales · last 12 months · ${report.scope === "owner" ? "the enquiries you own" : "every enquiry"}` : "Sales · last 12 months"}
            compact={isMobile}
          />
        )}
      />
    </div>
  );
}

/**
 * The Sales stretch: the ONE read and the ONE drawing (MAP-10, D283). The
 * Company map and the "Sales map" of the CRM both use it. Never copy it
 * (fence: `companyMap.test.ts`). The page owns the address and the top bar.
 */
export function SalesStretch({ view, onView, head, stagesLeave = false }: {
  view: StretchView;
  onView: (view: StretchView) => void;
  /** The top bar of the page, when the stretch is a page of its own. */
  head?: (report: CompanyMapReport | null) => ReactNode;
  /** True on the Company map: a press on a stage opens the app of the stretch, and the later stages show in grey. */
  stagesLeave?: boolean;
}) {
  const { isMobile } = useViewMode();
  const system = useNumberSystem();
  const { split, mine, pick } = view;
  const read = useCachedResource<MapRead>(mapKey(split, mine), () => getCompanyMap(split, mine));
  const answer = read.data?.on ? read.data.report : null;
  // An app shows its own stretch (D283, point 1). The grey stages of the books are on the map only.
  const report = useMemo(() => (answer && !stagesLeave ? { ...answer, later: [] } : answer), [answer, stagesLeave]);

  return (
    <>
      {head?.(report)}
      {read.data && !read.data.on ? null : (
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2">
        <SelectButton
          label="Split by"
          prefix="Split by"
          value={split}
          defaultValue="segment"
          widthClass="w-[11rem]"
          options={SPLITS.map((s) => ({ value: s.value, label: s.label }))}
          onChange={(v) => onView({ ...view, split: SPLITS.find((s) => s.value === v)?.value ?? "segment" })}
        />
        <Button
          variant="secondary"
          size="sm"
          selected={mine}
          aria-pressed={mine}
          onClick={() => onView({ ...view, mine: !mine })}
        >
          Only mine
        </Button>
        {report ? <Legend report={report} /> : null}
      </div>
      )}
      <Body
        read={read}
        report={report}
        pick={pick}
        phone={isMobile}
        system={system}
        mine={mine}
        stagesLeave={stagesLeave}
        onPick={(p) => onView({ ...view, pick: p })}
      />
    </>
  );
}

// ── The body: the off states, the canvas and the panel ─────────────────────

function Body({ read, report, pick, phone, system, mine, stagesLeave, onPick }: {
  read: CachedResource<MapRead>;
  report: CompanyMapReport | null;
  pick: MapPick | null;
  phone: boolean;
  system: "indian" | "international" | undefined;
  mine: boolean;
  stagesLeave: boolean;
  onPick: (pick: MapPick | null) => void;
}) {
  const panel = usePanelInView(pick, report !== null);
  if (read.loading && !read.data) {
    return <div className="p-4"><SkeletonRows count={6} label="Reading the map" /></div>;
  }
  if (read.data && !read.data.on) {
    return (
      <div className="p-6">
        <EmptyState icon="Network" message={mapError(read.data.status)} />
      </div>
    );
  }
  if (!report) {
    return (
      <div className="p-6" role="alert">
        <EmptyState
          icon="Network"
          message={mapError(undefined)}
          action={{ label: "Try again", onClick: read.refresh }}
        />
      </div>
    );
  }
  if (report.stages[0].records === 0) {
    return (
      <div className="p-6">
        <EmptyState
          icon="Network"
          message="No enquiries came in during the last 12 months."
          hint={mine ? "Only the enquiries you own show here. Turn off Only mine to see each enquiry." : "A lead or a deal that comes in shows here as an enquiry."}
        />
      </div>
    );
  }
  const strip = (
    <p className="border-b border-border px-4 py-2 text-xs text-foreground" role="status">{stripLine(report, system)}</p>
  );
  if (phone) {
    return (
      <div className="min-h-0 flex-1 overflow-y-auto">
        {strip}
        <PhoneList report={report} system={system} pick={pick} onPick={onPick} mine={mine} stagesLeave={stagesLeave} />
      </div>
    );
  }
  return (
    <>
      {strip}
      {/* The space decides, not the screen: the CRM rail takes a part of it. Under
          48rem the panel goes below the map, and `usePanelInView` brings it into view. */}
      <div className="@container min-h-0 flex-1">
      <div className="flex h-full flex-col overflow-y-auto @[48rem]:flex-row @[48rem]:overflow-hidden">
        <section className="min-w-0 shrink-0 p-4 @[48rem]:flex-1 @[48rem]:shrink @[48rem]:overflow-y-auto" aria-label="The flow of the sales stretch">
          <Canvas report={report} pick={pick} system={system} stagesLeave={stagesLeave} onPick={onPick} />
          <Notes report={report} />
        </section>
        <aside
          ref={panel}
          tabIndex={-1}
          className="shrink-0 border-y border-border bg-card p-4 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring @[48rem]:w-80 @[48rem]:overflow-y-auto @[48rem]:border-y-0 @[48rem]:border-l"
          aria-label="Where to look first"
        >
          <Panel report={report} pick={pick} system={system} mine={mine} onPick={onPick} />
        </aside>
      </div>
      </div>
    </>
  );
}

const HANDS = ["wheel", "touchstart", "pointerdown", "keydown"] as const;

/**
 * Where the panel is below the map, a press opens it out of view. So the
 * page scrolls to the panel, and the focus goes there with it: Tab then goes on
 * in the panel. An address that opens with a pick scrolls too, and moves no
 * focus. Beside the map, the panel is in view and nothing moves.
 */
function usePanelInView(pick: MapPick | null, drawn: boolean) {
  const ref = useRef<HTMLElement>(null);
  /** The pick that the page showed last. Null before the first map. */
  const shown = useRef<string | null>(null);
  const key = pick ? `${pick.kind}:${pick.key}` : "";
  useEffect(() => {
    const panel = ref.current;
    if (!drawn || !panel) return;
    const before = shown.current;
    shown.current = key;
    // A new split or "Only mine" draws the map again with the same pick. The member works at the top then.
    if (before === key) return;
    if (!key || !panel.parentElement || getComputedStyle(panel.parentElement).flexDirection !== "column") return;
    const show = () => panel.scrollIntoView({ block: "start" });
    show();
    if (before !== null) panel.focus({ preventScroll: true });
    // The chart and the records arrive a moment later and move the panel. Follow
    // them for 2 seconds, and stop at once when the member scrolls or types.
    const grow = new ResizeObserver(show);
    for (const part of panel.parentElement.children) grow.observe(part);
    const stop = () => {
      grow.disconnect();
      clearTimeout(timer);
      for (const e of HANDS) window.removeEventListener(e, stop);
    };
    const timer = setTimeout(stop, 2000);
    for (const e of HANDS) window.addEventListener(e, stop, { passive: true });
    return stop;
  }, [key, drawn]);
  return ref;
}

// ── The canvas ─────────────────────────────────────────────────────────────

function Canvas({ report, pick, system, stagesLeave, onPick }: {
  report: CompanyMapReport; pick: MapPick | null; system?: "indian" | "international"; stagesLeave: boolean; onPick: (p: MapPick | null) => void;
}) {
  const spec = useMemo(() => mapSpec(report, pick, system), [report, pick, system]);
  const leaks = allLeaks(report).filter((l) => l.records > 0);
  return (
    <div className="space-y-3">
      <LiveChart
        spec={spec}
        bare
        scale={CHART_SCALE}
        label="Money a year from enquiries to orders won, with the leaks of each stage"
        onPick={(i) => onPick(pickOf(report, i))}
      />
      {/* The keyboard path: a chart mark is no Tab stop. */}
      <div className="flex flex-wrap items-center gap-1.5" aria-label="Open a stage or a leak">
        <span className="text-xs text-muted-foreground">Open:</span>
        {report.stages.map((s) => (
          <Button key={s.key} variant="secondary" size="sm" selected={pick?.kind === "stage" && pick.key === s.key}
            aria-pressed={stagesLeave ? undefined : pick?.kind === "stage" && pick.key === s.key}
            icon={stagesLeave ? "ArrowUpRight" : undefined} title={stagesLeave ? `Open ${s.label} in the CRM` : undefined}
            onClick={() => onPick({ kind: "stage", key: s.key })}>
            {s.label}
          </Button>
        ))}
        {leaks.map((l) => (
          <Button key={l.key} variant="secondary" size="sm" selected={pick?.kind === "leak" && pick.key === l.key}
            aria-pressed={pick?.kind === "leak" && pick.key === l.key} onClick={() => onPick({ kind: "leak", key: l.key })}>
            {l.label}
          </Button>
        ))}
      </div>
    </div>
  );
}

function Legend({ report }: { report: CompanyMapReport }) {
  const mode = useMode();
  const t = theme(mode);
  const parts = report.stages[0].parts;
  return (
    <ul className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground" aria-label="The parts of the split">
      {parts.map((p) => {
        const slot = slotOf(p.key);
        return (
          <li key={p.key} className="flex items-center gap-1.5">
            <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: slot === undefined ? t.faint : t.series[slot] }} />
            {p.label}
          </li>
        );
      })}
      <li className="flex items-center gap-1.5">
        <span aria-hidden="true" className="h-2.5 w-4 shrink-0 rounded-sm border border-destructive/60" style={{ background: `repeating-linear-gradient(-45deg, ${t.faint} 0 2px, transparent 2px 5px)` }} />
        A leak
      </li>
      <li className="flex items-center gap-1">
        Width is money a year
        <InfoTip label="How the map is drawn">
          The width of each band is the money a year that passes through it, on one scale from end to end. A leak keeps the colours of the parts that it came from. A leak of a count has no width, because its value is not known yet.
        </InfoTip>
      </li>
    </ul>
  );
}

function Notes({ report }: { report: CompanyMapReport }) {
  return (
    <ul className="mt-4 space-y-1 text-xs text-muted-foreground" data-map-notes="">
      {mapNotes(report).map((n) => <li key={n}>{n}</li>)}
    </ul>
  );
}

// ── The panel ──────────────────────────────────────────────────────────────

function Panel({ report, pick, system, mine, onPick }: {
  report: CompanyMapReport; pick: MapPick | null; system?: "indian" | "international"; mine: boolean;
  onPick: (p: MapPick | null) => void;
}) {
  if (pick?.kind === "stage") {
    return <StagePanel report={report} stage={pick.key} system={system} mine={mine} onClose={() => onPick(null)} />;
  }
  return <LeakOrLook report={report} pick={pick} system={system} mine={mine} onPick={onPick} />;
}

/** The records of the picked leak, or the list of leaks: on a desktop and on a phone. */
function LeakOrLook({ report, pick, system, mine, onPick }: {
  report: CompanyMapReport; pick: MapPick | null; system?: "indian" | "international"; mine: boolean;
  onPick: (p: MapPick | null) => void;
}) {
  if (pick?.kind === "leak") {
    const row = panelRows(report, system).find((r) => r.key === pick.key);
    // The key opens a new list, at page 1, for another leak, scope or split.
    if (row) {
      return <LeakRecords key={recordsKey(row.key, mine, report.split)} report={report} row={row} mine={mine}
        system={system} onClose={() => onPick(null)} />;
    }
  }
  return <LookFirst report={report} system={system} onOpen={(key) => onPick({ kind: "leak", key })} />;
}

function LookFirst({ report, system, onOpen }: {
  report: CompanyMapReport; system?: "indian" | "international"; onOpen: (key: string) => void;
}) {
  const rows = panelRows(report, system);
  return (
    <div className="space-y-3">
      <div>
        <h2 className="text-sm font-semibold text-foreground">Where to look first</h2>
        <p className="text-xs text-muted-foreground">Leaks, the most money first · last 12 months</p>
      </div>
      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">Nothing leaks in this stretch over the last 12 months.</p>
      ) : (
        <ol className="space-y-3">
          {rows.map((row) => <LeakRow key={row.key} row={row} onOpen={onOpen} />)}
        </ol>
      )}
    </div>
  );
}

function LeakRow({ row, onOpen }: { row: PanelRow; onOpen: (key: string) => void }) {
  const mode = useMode();
  const t = theme(mode);
  return (
    <li className="space-y-1.5 border-t border-border pt-3 first:border-t-0 first:pt-0" data-leak-row={row.key}>
      <div className="flex items-baseline gap-2">
        <span className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${row.count ? "bg-warning/15 text-warning" : "bg-destructive/15 text-destructive"}`}>
          {row.rank}
        </span>
        <span className="min-w-0 flex-1 text-sm font-medium text-foreground">{row.label}</span>
        <span className="shrink-0 text-sm font-semibold tabular-nums text-foreground">{row.figure}</span>
      </div>
      <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted" role="img"
        aria-label={row.bar.map((b) => `${b.label} ${Math.round(b.share * 100)}%`).join(", ")}>
        {row.bar.map((b) => (
          <span key={b.key} className="h-full" style={{ width: `${b.share * 100}%`, background: b.slot === undefined ? t.faint : t.series[b.slot] }} />
        ))}
      </div>
      {row.why ? <p className="text-xs text-muted-foreground">{row.why}</p> : null}
      {row.count ? <p className="text-[11px] text-muted-foreground">A count: its value is not known yet.</p> : null}
      <Button variant="secondary" size="sm" icon="ExternalLink" onClick={() => onOpen(row.key)}>
        See the {row.records} {row.records === 1 ? "record" : "records"}
      </Button>
    </li>
  );
}

function AskMira({ text }: { text: string }) {
  return (
    <Button variant="primary" size="sm" icon="Sparkles" disabled={!text} onClick={() => openAssistant({ draft: text, fresh: true })}>
      Ask Mira about this
    </Button>
  );
}

function LeakRecords({ report, row, mine, system, onClose }: {
  report: CompanyMapReport; row: PanelRow; mine: boolean; system?: "indian" | "international"; onClose: () => void;
}) {
  const [page, setPage] = useState(1);
  const [state, setState] = useState<RecordsState>({ key: "", data: null, failed: false });
  const [attempt, setAttempt] = useState(0);
  const want = `${row.key}|${report.split}|${mine}|${page}|${attempt}`;
  useEffect(() => {
    const ctl = new AbortController();
    getLeakRecords(row.key, report.split, mine, page, undefined, ctl.signal)
      .then((data) => setState({ key: want, data, failed: false }))
      // The last page stays in the state, so a retry reads over it and not over a skeleton.
      .catch(() => { if (!ctl.signal.aborted) setState((s) => ({ key: want, data: s.data, failed: true })); });
    return () => ctl.abort();
    // `report` is a new object after a Refresh, so the list reads again with the figure above it.
  }, [row.key, report, mine, page, want]);
  return (
    <div className="space-y-3">
      <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={onClose}>Where to look first</Button>
      <div>
        <h2 className="text-sm font-semibold text-foreground">{row.label}</h2>
        <p className="text-xs text-muted-foreground">{row.figure} · last 12 months</p>
        {row.why ? <p className="mt-1 text-xs text-muted-foreground">{row.why}</p> : null}
        {row.key === "lost" ? <p className="mt-1 text-[11px] text-muted-foreground">Each quote shows the owner of its deal.</p> : null}
      </div>
      <AskMira text={askText(report, row.key, system)} />
      <RecordsBody view={recordsView(state, want)} page={page} report={report} label={row.label} mine={mine}
        system={system} onPage={setPage} onRetry={() => setAttempt((n) => n + 1)} />
    </div>
  );
}

/**
 * The list of a leak in each of its states. The skeleton is for the first read
 * only. On a page turn the old rows stay, dimmed and `aria-busy`, with the
 * pager, until the next page arrives (DESIGN_SYSTEM.md §9). A failed read puts
 * its alert above the old rows, which stay dimmed with the pager.
 */
export function RecordsBody({ view, page, report, label, mine, system, onPage, onRetry }: {
  view: RecordsView; page: number; report: CompanyMapReport; label: string; mine: boolean;
  system?: "indian" | "international"; onPage: (page: number) => void; onRetry: () => void;
}) {
  if (view.kind === "first") return <SkeletonRows count={5} label="Reading the records" />;
  const failed = view.kind === "failed";
  const alert = failed ? (
    <div role="alert" className="flex items-center gap-2 text-xs text-foreground">
      <p className="flex-1">The records did not load. Try again.</p>
      <Button variant="secondary" size="sm" onClick={onRetry}>Try again</Button>
    </div>
  ) : null;
  if (!view.data) return alert;
  const data = view.data;
  const busy = view.kind === "list" && view.busy;
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  return (
    <div className="space-y-3" aria-busy={busy} data-records-busy={busy ? "" : undefined}>
      {alert}
      <div className={`transition-opacity ${busy || failed ? "opacity-60" : ""}`}>
        <RecordList data={data} report={report} label={label} mine={mine} system={system} />
      </div>
      {pages > 1 ? (
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Back</Button>
          <span role="status">{pagerText(page, data.total, data.page_size, failed ? "failed" : busy ? "busy" : "here")}</span>
          <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
        </div>
      ) : null}
    </div>
  );
}

/** One page of the records of a leak, or the words of an empty list. */
export function RecordList({ data, report, label, mine, system }: {
  data: MapRecords; report: CompanyMapReport; label: string; mine: boolean; system?: "indian" | "international";
}) {
  // In the CRM a record is a view change of the open page, as each CRM link is (`crm/lib/history.ts`).
  const inCrm = usePathname() === "/crm";
  if (data.rows.length === 0) {
    return <p className="rounded-lg border border-border px-3 py-2 text-xs text-muted-foreground" data-records-empty="">{recordsEmpty(mine)}</p>;
  }
  return (
    <ul className="divide-y divide-border rounded-lg border border-border" aria-label={`The records of ${label}`}>
      {data.rows.map((r) => (
        <li key={`${r.kind}:${r.id}`} className="px-3 py-2">
          <Link prefetch={false} href={recordHref(r)} onClick={(e) => { if (inCrm) pushOnPlainClick(e, recordHref(r)); }} className="block min-w-0 truncate text-sm font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            {r.name || "Unnamed record"}
          </Link>
          <p className="truncate text-xs text-muted-foreground">
            {[r.stage, r.amount !== null ? money(r.amount, r.currency ?? report.currency, system) : null, r.owner_email]
              .filter(Boolean).join(" · ")}
          </p>
        </li>
      ))}
    </ul>
  );
}

function StagePanel({ report, stage, system, onClose, closeLabel = "Where to look first" }: {
  report: CompanyMapReport; stage: CompanyMapReport["stages"][number]["key"]; system?: "indian" | "international";
  mine: boolean; onClose: () => void;
  /** The words of the way back: the panel on a desktop, "Close" on a phone. */
  closeLabel?: string;
}) {
  const p = stagePanel(report, stage, system);
  const first = allLeaks(report).find((l) => l.at === stage && l.records > 0);
  return (
    <div className="space-y-4">
      <Button variant="ghost" size="sm" icon={closeLabel === "Close" ? "X" : "ArrowLeft"} onClick={onClose}>{closeLabel}</Button>
      <div>
        <h2 className="text-sm font-semibold text-foreground">{p.title}</h2>
        <p className="text-xs text-muted-foreground">{p.sub}</p>
        {p.fate ? <p className="mt-1 text-xs text-foreground" data-stage-fate="">{p.fate}</p> : null}
      </div>
      <section aria-label="Where it leaks">
        <h3 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Where it leaks</h3>
        {p.leaks.length === 0 ? (
          <p className="text-xs text-muted-foreground">Nothing leaks here in the last 12 months.</p>
        ) : (
          <ul className="space-y-1 text-xs">
            {p.leaks.map((l) => (
              <li key={l.label} className="flex justify-between gap-2">
                <span className="min-w-0 truncate text-foreground">{l.label}</span>
                <span className="shrink-0 tabular-nums text-foreground">{l.figure}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-label="What moves it">
        <h3 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">What moves it</h3>
        <ul className="space-y-1 text-xs text-foreground">
          {p.moves.map((m) => <li key={m}>{m}</li>)}
        </ul>
      </section>
      {first ? <AskMira text={askText(report, first.key, system)} /> : null}
    </div>
  );
}

// ── The phone: the stages as a list ────────────────────────────────────────

export function PhoneList({ report, system, pick, onPick, mine, stagesLeave = false }: {
  report: CompanyMapReport; system?: "indian" | "international"; pick: MapPick | null;
  onPick: (p: MapPick | null) => void; mine: boolean; stagesLeave?: boolean;
}) {
  const stages = phoneStages(report, system);
  return (
    <div className="space-y-2 p-3">
      <ol className="space-y-2" aria-label="The stages of the sales stretch">
        {stages.map((s) => {
          const open = pick?.kind === "stage" && pick.key === s.key;
          return (
            <li key={s.key} className={`rounded-xl border border-border bg-card p-3 ${s.grey ? "opacity-60" : ""}`}>
              {s.grey ? (
                <div>
                  <p className="text-sm font-medium text-muted-foreground">{s.label}</p>
                  {s.lines.map((l) => <p key={l} className="text-xs text-muted-foreground">{l}</p>)}
                </div>
              ) : (
                <button type="button" className="block w-full text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  aria-expanded={stagesLeave ? undefined : open} onClick={() => onPick(open ? null : { kind: "stage", key: s.key as "enquiries" | "quotes" | "won" })}>
                  <span className="flex items-baseline justify-between gap-2">
                    <span className="flex items-center gap-1 text-sm font-semibold text-foreground">
                      {s.label}
                      {stagesLeave ? <><Icon name="ArrowUpRight" className="h-3.5 w-3.5 text-muted-foreground" /><span className="sr-only">, open in the CRM</span></> : null}
                    </span>
                    <span className="text-sm font-semibold tabular-nums text-foreground">{s.figure}</span>
                  </span>
                  <span className="mt-1.5 block h-1.5 w-full overflow-hidden rounded-full bg-muted">
                    <span className="block h-full rounded-full bg-foreground/70" style={{ width: `${Math.max(2, s.share * 100)}%` }} />
                  </span>
                  {s.lines.map((l) => <span key={l} className="mt-1 block text-xs text-muted-foreground">{l}</span>)}
                  {s.leaks.map((l) => (
                    <span key={l.text} className={`mt-0.5 flex items-center gap-1 text-xs ${l.count ? "text-warning" : "text-destructive"}`}>
                      <Icon name="TriangleAlert" className="h-3 w-3" />{l.text}
                    </span>
                  ))}
                </button>
              )}
              {open ? (
                <div className="mt-3 border-t border-border pt-3">
                  <StagePanel report={report} stage={s.key as "enquiries" | "quotes" | "won"} system={system} mine={mine} onClose={() => onPick(null)} closeLabel="Close" />
                </div>
              ) : null}
            </li>
          );
        })}
      </ol>
      <section className="rounded-xl border border-border bg-card p-3" aria-label="Where to look first" data-phone-look="">
        <LeakOrLook report={report} pick={pick} system={system} mine={mine} onPick={onPick} />
      </section>
      <Notes report={report} />
    </div>
  );
}
