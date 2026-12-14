"use client";

/**
 * The Funnel screen of the Reports tab (CRX 4d, task 6059). It replaces the old
 * funnel only for an org on `CRM_FUNNEL_ORGS` (`GET /crm/mode` says `funnel`).
 *
 * The route is `GET /crm/reports/funnel/v2`. ⚠️ **This file computes nothing.**
 * Each count, percent and median comes from the route. `../lib/funnel.ts`
 * holds the choices and the wording, and `crmFunnel.test.ts` tests them.
 *
 * Interaction: a member picks a funnel, a date range, a source and an owner,
 * and sees the steps with their counts. A click on the "dropped" line of a step
 * opens the records that stopped there, with their lost reasons.
 *
 * With `saved` (CRX 5e), the member saves the funnel on show with a name, and a
 * press of its chip puts each choice back. `SavedFunnelsBar.tsx` draws the chips.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import Icon from "@/components/Icon";
import { ModeSwitch } from "@/components/ModeSwitch";
import Button from "@/components/ui/Button";
import InfoTip from "@/components/ui/InfoTip";
import { Input } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { Switch } from "@/components/ui/Switch";
import { CrmError, getFunnelDropped, getFunnelV2 } from "../lib/api";
import FlowScreen from "./FlowScreen";
import { pushOnPlainClick } from "../lib/history";
import {
  ANYONE,
  barPercent,
  dropLine,
  firstRange,
  footnoteLines,
  funnelChoices,
  funnelError,
  dateLine,
  funnelRows,
  funnelTotals,
  idleText,
  medianLine,
  movesFromLine,
  noSourceNotice,
  percentText,
  rangeDays,
  RANGE_OPTIONS,
  recordHref,
  shownChoice,
  type FunnelBasis,
  type FunnelDropped,
  type FunnelPick,
  type FunnelQuery,
  type FunnelReportV2,
  type FunnelStep,
  type RangeKey,
} from "../lib/funnel";
import { ME } from "../lib/filterBar";
import { FIRST_CHOICES, goneText, pickOf, savedChoice, withFresh, type FunnelChoices, type SavedFunnel } from "../lib/savedFunnels";
import { useSavedFunnels } from "../lib/useSavedViews";
import { useLeadPipelines, useOwners } from "../lib/useCrmMode";
import { useValueGroups } from "../lib/useValueGroups";
import { sourceChoices } from "../lib/valueGroups";
import type { DealPipeline } from "../lib/types";
import SavedFunnelsBar from "./SavedFunnelsBar";

type Read =
  | { state: "loading" }
  | { state: "error"; message: string; mirror: boolean; key: string }
  | { state: "ready"; report: FunnelReportV2; key: string; query: FunnelQuery; failed?: string };

export default function FunnelScreen({
  pipelines,
  pipelineId,
  reloadToken = 0,
  flow = false,
  saved = null,
  mirror = false,
}: {
  pipelines: DealPipeline[] | null;
  /** The pipeline at the top of the Reports tab, or null for all of them. */
  pipelineId: string | null;
  /** One more for each press of Refresh. It reads the funnel again. */
  reloadToken?: number;
  /** CRX 5c: the flow charts under the funnel, with its choices. For an org on `CRM_FLOW_ORGS`. */
  flow?: boolean;
  /** CRX 5e: the saved funnels, or null for an org off `CRM_SAVED_FUNNELS_ORGS`. */
  saved?: {
    /** The saved funnel of the link, or null. */
    id: string | null;
    isAdmin: boolean;
    me: string | null;
    onOpen: (id: string | null) => void;
  } | null;
  /** CRX 7b: a Mirror CRM that may read its moves. The screen opens at "All time". */
  mirror?: boolean;
}) {
  const { pipelines: leadPipelines, loading: leadsLoading } = useLeadPipelines(true);
  const owners = useOwners(true);
  const choices = useMemo(() => funnelChoices(pipelines, leadPipelines), [pipelines, leadPipelines]);
  const [picked, setPicked] = useState<FunnelPick | null>(null);
  const { funnels: listed, error: listError, refresh: refreshFunnels } = useSavedFunnels(saved !== null);
  const [fresh, setFresh] = useState<SavedFunnel | null>(null);
  const funnels = useMemo(() => withFresh(listed ?? [], fresh), [listed, fresh]);
  const savedId = saved?.id ?? null;
  const active = savedId ? (funnels.find((f) => f.id === savedId) ?? null) : null;
  // While the pick is the one of the saved funnel, a pipeline that is gone shows no funnel.
  const onSaved = active !== null && picked?.value === pickOf(active.filters) && picked.under === pipelineId;
  const choice = onSaved ? savedChoice(choices, active) : shownChoice(choices, picked, pipelineId);
  const [range, setRange] = useState<RangeKey>(() => firstRange(mirror));
  const [sourceText, setSourceText] = useState("");
  const [source, setSource] = useState("");
  // CRX 2b: the known sources, the groups first. With no list, the source is free text.
  const groups = useValueGroups(true, true);
  const sources = sourceChoices(groups.body, sourceText, choice !== null && choice.deal === choice.pipeline);
  const { refresh: refreshSources } = groups;
  useEffect(() => {
    if (reloadToken > 0) refreshSources();
    if (reloadToken > 0) refreshFunnels();
  }, [reloadToken, refreshSources, refreshFunnels]);
  const [owner, setOwner] = useState(ANYONE);
  const [recordedOnly, setRecordedOnly] = useState(false);
  const [basis, setBasis] = useState<FunnelBasis>("previous");
  const [read, setRead] = useState<Read>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  // The zone of the last answer. The days of a range are days of that zone (contract of 4c).
  const [zone, setZone] = useState<string | undefined>(undefined);

  // CRX 5e: a saved funnel that opens puts each choice back.
  const [applied, setApplied] = useState<string | null>(null);
  const apply = useCallback(
    (f: Omit<FunnelChoices, "pipeline" | "chain">, pick: FunnelPick | null) => {
      setPicked(pick);
      setRange(f.range);
      setSourceText(f.source);
      setSource(f.source);
      setOwner(f.owner);
      setRecordedOnly(f.recorded_only);
      setBasis(f.basis);
    },
    [],
  );
  const applySaved = (f: SavedFunnel) => {
    apply(f.filters, { value: pickOf(f.filters), under: pipelineId });
    setApplied(f.id);
  };
  // Only another saved funnel puts its choices on the screen. A new read of the list does not.
  if (active && applied !== active.id) applySaved(active);
  if (!savedId && applied) setApplied(null);
  // The first read is the one of the saved funnel, and never of another funnel before it.
  const opening = savedId !== null && (active ? applied !== active.id : listed === undefined && !listError);
  const lost = savedId !== null && !active && !opening;

  // A typed source reads after the member stops typing. A picked one reads at once.
  useEffect(() => {
    const t = setTimeout(() => setSource(sourceText), 500);
    return () => clearTimeout(t);
  }, [sourceText]);

  const query: FunnelQuery | null = useMemo(() => {
    if (!choice) return null;
    const days = rangeDays(range, new Date(), zone);
    return {
      pipeline: choice.pipeline, chain: choice.chain, from: days.from, to: days.to,
      source, owner, recordedOnly,
    };
  }, [choice, range, source, owner, recordedOnly, zone]);
  // A Refresh is a new read of the same question, so it fades the old numbers too.
  const queryKey = query ? `${JSON.stringify(query)}#${reloadToken}` : "";

  useEffect(() => {
    // Wait for the lead pipelines, so the first read is the one of the funnel on show.
    if (!query || leadsLoading) return;
    if (opening) return;
    const ctl = new AbortController();
    setRead((r) => (r.state === "ready" ? r : { state: "loading" }));
    getFunnelV2(query, ctl.signal)
      .then((report) => {
        setZone(report.zone);
        setRead({ state: "ready", report, key: queryKey, query });
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted) return;
        const err = e instanceof CrmError ? e : null;
        const message = funnelError(err?.status, err?.code, err?.message ?? "");
        const mirror = err?.status === 409;
        // A Refresh that failed keeps the numbers of the same question, with a line that says so.
        setRead((r) =>
          r.state === "ready" && !mirror && JSON.stringify(r.query) === JSON.stringify(query)
            ? { ...r, key: queryKey, failed: message }
            : { state: "error", message, mirror, key: queryKey },
        );
      });
    return () => ctl.abort();
    // `queryKey` stands for `query`, and `attempt` is the retry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryKey, attempt, leadsLoading, opening]);

  const screen: FunnelChoices | null =
    choice && !opening
      ? { pipeline: choice.pipeline, chain: choice.chain, range, source: sourceText, owner, recorded_only: recordedOnly, basis }
      : null;
  // Each part of the saved funnel that is gone, while the screen still asks for it.
  const warnings = active && !opening
    ? [
        onSaved ? goneText(active, "pipeline") : null,
        owner === active.filters.owner ? goneText(active, "owner") : null,
        sourceText === active.filters.source ? goneText(active, "source") : null,
      ].filter((m): m is string => m !== null)
    : [];

  const ownerOptions = useMemo(
    () => [
      { value: ANYONE, label: "Anyone" },
      { value: ME, label: "Me" },
      ...(owners ?? []).map((o) => ({ value: o.email, label: o.name || o.email })),
      // A saved funnel can name an owner who left. The picker still says who.
      ...(owner && owner !== ME && owners && !owners.some((o) => o.email === owner) ? [{ value: owner, label: owner }] : []),
    ],
    [owners, owner],
  );

  const controls = (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2" data-funnel-controls="">
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Funnel
        <SelectButton
          label="Funnel"
          value={choice?.value ?? ""}
          options={choices.map((c) => ({ value: c.value, label: c.label, group: c.group }))}
          onChange={(value) => setPicked({ value, under: pipelineId })}
          widthClass="w-56"
        />
      </label>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Dates
        <SelectButton
          label="Dates"
          value={range}
          options={RANGE_OPTIONS}
          defaultValue="all"
          onChange={(v) => setRange(v as RangeKey)}
          widthClass="w-40"
        />
      </label>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Source
        {sources || groups.loading ? (
          <SelectButton
            label="Lead source"
            value={sourceText}
            options={sources ?? [{ value: "", label: "All sources" }]}
            disabled={!sources}
            onChange={(v) => {
              setSourceText(v);
              setSource(v);
            }}
            filterAbove={8}
            widthClass="w-40"
          />
        ) : (
          <Input
            inputSize="sm"
            value={sourceText}
            placeholder="All sources"
            aria-label="Lead source"
            onChange={(e) => setSourceText(e.target.value)}
            className="w-36"
          />
        )}
      </label>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Owner
        <SelectButton
          label="Owner"
          value={owner}
          options={ownerOptions}
          defaultValue={ANYONE}
          onChange={setOwner}
          widthClass="w-40"
        />
      </label>
      <div className="sm:ml-auto">
        <ModeSwitch<FunnelBasis>
          modes={[
            { id: "previous", icon: "ArrowRight", label: "Step to step" },
            { id: "start", icon: "ChevronsRight", label: "From start" },
          ]}
          mode={basis}
          onPick={setBasis}
          label="Percent of"
        />
      </div>
    </div>
  );

  return (
    <>
    <section
      className="rounded-xl border border-border bg-card p-4 sm:p-5"
      data-crm-funnel=""
      aria-label="Funnel"
    >
      {saved ? (
        <SavedFunnelsBar
          funnels={funnels}
          active={active}
          screen={screen}
          isAdmin={saved.isAdmin}
          me={saved.me}
          onOpen={(id) => {
            if (id === null) apply(FIRST_CHOICES, null);
            saved.onOpen(id);
          }}
          onSaved={(f) => {
            setFresh(f);
            if (f) applySaved(f);
          }}
          onReset={() => active && applySaved(active)}
        />
      ) : null}
      <h2 className="text-sm font-semibold text-foreground">Funnel</h2>
      <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground">
        How far records came, and where they dropped off.
        <InfoTip label="How the funnel is worked out">
          A record counts at the furthest step it reached. A step shows the share of the step before, or of the first step. Won and Lost stand apart from the steps.
        </InfoTip>
      </p>
      <div className="mt-4 space-y-4">
        {controls}
        {lost || warnings.length > 0 ? (
          <div role="status" className="flex items-start gap-3 rounded-lg border border-warning/40 bg-warning/10 p-3" data-funnel-gone="">
            <Icon name="AlertTriangle" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
            <div className="min-w-0 flex-1 space-y-1 break-words text-xs text-foreground">
              {lost ? (
                <p>
                  {listError
                    ? "The saved funnels did not load, so this is the standard funnel."
                    : "That saved funnel is gone, or it is private to another member. This is the standard funnel."}
                </p>
              ) : null}
              {warnings.map((m) => <p key={m}>{m}</p>)}
            </div>
            {lost && listError ? (
              <Button variant="secondary" size="sm" onClick={refreshFunnels}>
                Try again
              </Button>
            ) : null}
          </div>
        ) : null}
        {opening ? (
          <SkeletonRows count={5} label="Opening the saved funnel" />
        ) : !choice && onSaved ? null : !choice ? (
          <Empty>No pipeline to read yet.</Empty>
        ) : read.state === "loading" || leadsLoading ? (
          <SkeletonRows count={5} label="Reading the funnel" />
        ) : read.state === "error" && read.key === queryKey ? (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-warning/40 bg-warning/10 p-3">
            <Icon name="AlertTriangle" className="h-3.5 w-3.5 text-warning" />
            <p className="min-w-0 flex-1 text-xs text-foreground">{read.message}</p>
            {!read.mirror && (
              <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
                Try again
              </Button>
            )}
          </div>
        ) : read.state === "error" ? (
          <SkeletonRows count={5} label="Reading the funnel" />
        ) : (
          <>
          {read.failed && read.key === queryKey ? (
            <div role="alert" className="flex flex-wrap items-center gap-3 text-xs text-foreground" data-funnel-stale="">
              <p className="min-w-0 flex-1">{read.failed} These are the numbers from before.</p>
              <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
                Try again
              </Button>
            </div>
          ) : null}
          <FunnelBody
            report={read.report}
            query={read.query}
            busy={read.key !== queryKey}
            readKey={read.key}
            basis={basis}
            recordedOnly={recordedOnly}
            onRecordedOnly={setRecordedOnly}
          />
          </>
        )}
      </div>
    </section>
    {/* The first answer of the funnel gives the zone of a day, so the charts wait for it. */}
    {flow && choice && query && !leadsLoading && (read.state === "ready" || (read.state === "error" && !read.mirror)) ? (
      <FlowScreen query={query} queryKey={queryKey} />
    ) : null}
    </>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-6 text-center text-xs text-muted-foreground">{children}</p>;
}

function FunnelBody({
  report,
  query,
  busy,
  readKey,
  basis,
  recordedOnly,
  onRecordedOnly,
}: {
  report: FunnelReportV2;
  query: FunnelQuery;
  /** The controls name another funnel than this answer. The numbers stay, faded, until the new ones come. */
  busy: boolean;
  /** The read of this answer. A new one reads an open list of records again. */
  readKey: string;
  basis: FunnelBasis;
  recordedOnly: boolean;
  onRecordedOnly: (next: boolean) => void;
}) {
  const rows = funnelRows(report.steps);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const noSource = noSourceNotice(report);
  const totals = funnelTotals(report);
  const movesFrom = movesFromLine(report);
  return (
    <div className={`space-y-4 ${busy ? "pointer-events-none opacity-60" : ""}`} aria-busy={busy || undefined}>
      <p className="text-xs text-muted-foreground" data-funnel-dates="">
        {dateLine(report)}
      </p>
      {movesFrom ? (
        <p className="text-xs text-muted-foreground" data-funnel-moves-from="">
          {movesFrom}
        </p>
      ) : null}
      {noSource ? (
        <Empty>{noSource}</Empty>
      ) : report.entered === 0 ? (
        <Empty>No record entered this funnel in these dates.</Empty>
      ) : (
        <>
          <ul className="space-y-3" data-funnel-steps="">
            {rows.map((step) => (
              <StepRow
                key={step.key}
                step={step}
                rows={rows}
                basis={basis}
                idleAfterDays={report.idle_after_days}
                open={openKey === step.key}
                onToggle={() => setOpenKey(openKey === step.key ? null : step.key)}
                query={query}
                readKey={readKey}
              />
            ))}
          </ul>
          <p className="text-xs text-muted-foreground" data-funnel-totals="">
            Won {totals.won} · Lost {totals.lost} · Still open {totals.open}. Each line that says
            “dropped” opens the records that stopped there.
          </p>
        </>
      )}
      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3 text-xs text-muted-foreground">
        <Switch checked={recordedOnly} onChange={onRecordedOnly} label="Recorded moves only" />
        <span>Recorded moves only</span>
      </div>
      <ul className="space-y-1 text-xs text-muted-foreground" data-funnel-footnote="">
        {footnoteLines(report).map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}

function StepRow({
  step,
  rows,
  basis,
  idleAfterDays,
  open,
  onToggle,
  query,
  readKey,
}: {
  step: FunnelStep;
  rows: readonly FunnelStep[];
  basis: FunnelBasis;
  idleAfterDays: number;
  open: boolean;
  onToggle: () => void;
  query: FunnelQuery;
  readKey: string;
}) {
  const pct = percentText(basis === "previous" ? step.percent_of_previous : step.percent_of_start);
  const median = medianLine(step);
  const line = dropLine(step, idleAfterDays);
  return (
    <li data-funnel-step={step.key}>
      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 sm:grid-cols-[9rem_minmax(0,1fr)_13rem]">
        <span className="order-1 min-w-0 break-words text-xs font-medium text-foreground sm:pt-0.5">
          {step.label}
        </span>
        <span className="order-2 min-w-0 text-right text-xs tabular-nums text-foreground sm:order-3 sm:text-left">
          <span className="text-sm font-semibold">{step.reached}</span>
          {pct && (
            <span className="ml-1 text-muted-foreground">
              {pct}
              <span className="hidden sm:inline">{basis === "previous" ? " of the step before" : " of the start"}</span>
            </span>
          )}
          {median && (
            <span className="hidden text-xs text-muted-foreground sm:block">{median}</span>
          )}
        </span>
        <span className="order-3 col-span-2 mt-1 h-2.5 overflow-hidden rounded-full bg-secondary sm:order-2 sm:col-span-1">
          <span
            className="block h-full rounded-full bg-primary"
            style={{ width: `${barPercent(step, rows)}%` }}
          />
        </span>
        {median && (
          <span className="order-4 col-span-2 text-xs text-muted-foreground sm:hidden">
            {median}
          </span>
        )}
      </div>
      {line && (
        <div className="mt-1 sm:ml-[9.75rem]">
          <Button
            variant="text"
            size="sm"
            aria-expanded={open}
            title="Open the records that stopped here"
            onClick={onToggle}
            className="!h-auto !min-h-0 max-w-full !whitespace-normal !px-0 text-left"
          >
            <span className="text-xs text-muted-foreground">
              <span className="text-primary">{line.split(" · ")[0]}</span>
              {line.includes(" · ") && ` · ${line.split(" · ").slice(1).join(" · ")}`}
            </span>
          </Button>
        </div>
      )}
      {open && <Dropped key={readKey} step={step} query={query} />}
    </li>
  );
}

function Dropped({ step, query }: { step: FunnelStep; query: FunnelQuery }) {
  const [pages, setPages] = useState<FunnelDropped[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [message, setMessage] = useState("");
  const [more, setMore] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const asked = useRef("");
  useEffect(() => {
    const key = JSON.stringify([query, step.key, more, attempt]);
    if (asked.current === key) return;
    asked.current = key;
    setState("loading");
    getFunnelDropped(query, step.key, more)
      .then((page) => {
        setPages((p) => (more === 1 ? [page] : [...p, page]));
        setState("ready");
      })
      .catch((e: unknown) => {
        const err = e instanceof CrmError ? e : null;
        setMessage(funnelError(err?.status, err?.code, err?.message ?? ""));
        setState("error");
      });
  }, [query, step.key, more, attempt]);
  const rows = pages.flatMap((p) => p.rows);
  const total = pages[0]?.total ?? 0;
  return (
    <div
      className="mt-2 rounded-lg border border-border bg-background p-2 sm:ml-[9.75rem]"
      data-funnel-dropped={step.key}
    >
      {state === "error" && rows.length === 0 ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 p-2">
          <p className="min-w-0 flex-1 text-xs text-foreground">{message}</p>
          <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
            Try again
          </Button>
        </div>
      ) : rows.length === 0 ? (
        state === "loading" ? (
          <SkeletonRows count={3} label="Reading the records" />
        ) : (
          <Empty>No record stopped here.</Empty>
        )
      ) : (
        <>
          <ul className="divide-y divide-border">
            {rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-2 py-1.5 text-xs">
                <a
                  href={recordHref(r)}
                  onClick={(e) => pushOnPlainClick(e, recordHref(r))}
                  className="min-w-0 break-words font-medium text-primary hover:underline"
                >
                  {r.name}
                </a>
                <span className="text-muted-foreground">
                  {r.state === "lost" ? `Lost: ${r.lost_reason ?? "Not recorded"}` : "Still open"}
                  {" · "}
                  {r.stage}
                  {r.deal_name ? ` · deal ${r.deal_name}` : ""}
                </span>
                {r.state === "open" && (
                  <span className={r.idle ? "text-warning" : "text-muted-foreground"}>{idleText(r)}</span>
                )}
                {r.estimated && <span className="text-muted-foreground">estimated</span>}
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between gap-2 px-2 pt-2 text-xs text-muted-foreground">
            <span>
              {rows.length} of {total}
            </span>
            {state === "error" && (
              <span role="alert" className="text-foreground">{message}</span>
            )}
            {rows.length < total && (
              <Button
                variant="secondary"
                size="sm"
                loading={state === "loading"}
                onClick={() => (state === "error" ? setAttempt((n) => n + 1) : setMore((n) => n + 1))}
              >
                {state === "error" ? "Try again" : "Show more"}
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}
