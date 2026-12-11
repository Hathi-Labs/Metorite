"use client";

/**
 * Explore, under the Reports tab (CRX 9a, task 6149). For an org on
 * `CRM_EXPLORE_ORGS` (`GET /crm/mode` says `explore`).
 *
 * Interaction: a member picks a kind of record, a measure, a group and the
 * filters, and sees one chart with a table under it. A press on a bar or on a
 * row opens the records behind it, in the list, with the same filters. The
 * address of the page holds each choice, so a copied link opens the same report.
 *
 * ⚠️ **This file computes nothing.** Each number is the answer of
 * `GET /crm/aggregate`, and `../lib/explore.ts` holds the parameters, the rows
 * and the wording. The filters are the filter bar of the lists (`FilterBar`).
 * The chart is the one renderer (`LiveChart`). Two currencies never add up:
 * each has its own chart and its own column.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import LiveChart from "@/components/LiveChart";
import Button from "@/components/ui/Button";
import InfoTip from "@/components/ui/InfoTip";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { CrmError, getAggregate } from "../lib/api";
import {
  BUCKET_OPTIONS,
  CHART_SCALE,
  chartNote,
  clearRecordFilters,
  columnWord,
  backToReports,
  drillScope,
  isRefusal,
  startAgain,
  NO_LINK_OTHER,
  currencyNote,
  drill,
  emptyFieldNote,
  entityOptions,
  exploreCharts,
  exploreError,
  exploreFields,
  fitBucket,
  exploreKey,
  exploreQuery,
  exploreRows,
  exploreTitle,
  groupOptions,
  groupValue,
  hasFilters,
  isEmpty,
  latestOnly,
  measureOptions,
  omittedNote,
  unfit,
  withEntity,
  withGroup,
  withMeasure,
  type AggregateBody,
  type ExploreChoice,
  type ExploreRow,
} from "../lib/explore";
import type { CrmOwner } from "../lib/filterBar";
import { chipsFor } from "../lib/filters";
import { showPicker } from "../lib/pipelines";
import { reportPipelineId, reportPipelineOptions } from "../lib/reportPipeline";
import type { DealPipeline, Status } from "../lib/types";
import { pushOnPlainClick, pushView } from "../lib/history";
import { useFieldDefs, useSourceLabels } from "../lib/useCrmMode";
import { viewHref, type CrmView } from "../lib/urlState";
import FilterBar from "./FilterBar";

type Read =
  | { state: "loading" }
  | { state: "ready"; body: AggregateBody; key: string; failed?: string; refused?: boolean }
  | { state: "error"; message: string; key: string; refused: boolean };

export default function ExploreScreen({
  view: shown,
  choice: asked,
  onChange,
  owners = null,
  mirror = false,
  reloadToken = 0,
  pipelines = null,
  pipelinesLoading = false,
  statuses,
}: {
  /** The view of the page. Its filters are the filters of the report. */
  view: CrmView;
  choice: ExploreChoice;
  onChange: (next: CrmView) => void;
  owners?: ReadonlyArray<CrmOwner> | null;
  mirror?: boolean;
  /** One more for each press of Refresh. It reads the report again. */
  reloadToken?: number;
  /** The deal pipelines. With two or more, a deal report has a Pipeline picker. */
  pipelines?: DealPipeline[] | null;
  /** True while the pipelines load: a deal report waits, so its first read has the right pipeline. */
  pipelinesLoading?: boolean;
  /** The stages of the leads and of the deals, for the Stage control of the filter bar. */
  statuses: { leads: Status[]; deals: Status[] };
}) {
  // A pipeline that this company does not have, or a lone pipeline, narrows nothing (as on the Reports tab).
  const view: CrmView = { ...shown, pipelineId: reportPipelineId(pipelines, shown.pipelineId) };
  const { defs, loading: defsLoading } = useFieldDefs(asked.entity);
  // The names that the source gives each kind of record: the filter bar says "Filter existing sites".
  const labels = useSourceLabels(true);
  const fields = useMemo(() => exploreFields(defs), [defs]);
  // A date field needs a bucket and a value field takes none, or the route refuses the request.
  const choice = fitBucket(asked, defs ? fields : null);
  const problem = unfit(choice, defs ? fields : null);
  const query = useMemo(() => exploreQuery(choice, view), [choice, view]);
  const key = exploreKey(query);
  const [read, setRead] = useState<Read>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const gate = useRef(latestOnly());

  useEffect(() => {
    // A choice that cannot be a request reads nothing: the screen says why.
    if (problem) return;
    // Wait for what the request depends on: the pipelines of a deal report, and the type of a group field.
    if ((choice.entity === "deals" && pipelinesLoading) || (choice.groupField && defsLoading)) return;
    const ticket = gate.current.next();
    const ctl = new AbortController();
    getAggregate(query, ctl.signal)
      .then((body) => {
        if (gate.current.isNewest(ticket)) setRead({ state: "ready", body, key });
      })
      .catch((e: unknown) => {
        if (ctl.signal.aborted || !gate.current.isNewest(ticket)) return;
        const err = e instanceof CrmError ? e : null;
        const message = exploreError(err?.status, err?.message ?? "");
        const refused = isRefusal(err?.status);
        // The same question again keeps its numbers, with a line that says so.
        setRead((r) => (r.state === "ready" && r.key === key ? { ...r, failed: message, refused } : { state: "error", message, key, refused }));
      });
    return () => ctl.abort();
    // `key` stands for `query`, `attempt` is the retry, and `reloadToken` is Refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, attempt, reloadToken, problem, pipelinesLoading, defsLoading]);

  const set = (next: ExploreChoice) => onChange({ ...view, explore: next });
  const body = read.state === "ready" ? read.body : null;
  // A slow answer dims the numbers of the old choice. They never pass for the new one.
  const busy = !problem && read.state === "ready" && read.key !== key;
  const title = exploreTitle(choice, body, defs);
  const measures = measureOptions(choice.entity, fields);
  const groups = [
    ...groupOptions(choice.entity),
    ...fields.groups.map((d) => ({ value: `field:${d.key}`, label: d.label })),
  ];
  const dated = choice.groupField !== null && choice.bucket !== null;
  // The list of deals shows one pipeline at a time. A report over all of them opens no one list.
  const scope = drillScope(choice, view, pipelines, body);
  const opener = (key: string | null | undefined) => drill(choice, view, key, fields, scope);
  // The Stage control narrows the report as it narrows the list. The Converted chip does not: a report never counts a converted lead.
  const stages = chipsFor(choice.entity, statuses[choice.entity === "leads" ? "leads" : "deals"], view, mirror ? "mirror" : "native").filter((c) => c.id !== "converted");

  return (
    <div className="pb-askbar flex-1 space-y-4 overflow-y-auto p-4 sm:p-6" data-crm-explore="">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-foreground">Explore</h2>
          <p className="text-xs text-muted-foreground">
            Pick what to count, how to measure it and how to group it. Press a bar to open its records.
          </p>
        </div>
        <Button variant="secondary" size="sm" icon="ArrowLeft" onClick={() => onChange(backToReports(view))}>
          Back to reports
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2" role="group" aria-label="What to show">
        <span className="text-xs text-muted-foreground">Show</span>
        <SelectButton
          label="Records"
          value={choice.entity}
          options={entityOptions()}
          defaultValue=""
          onChange={(value) => onChange(withEntity({ ...view, explore: choice }, value as ExploreChoice["entity"]))}
          widthClass="w-40"
        />
        <SelectButton
          label="Measure"
          value={choice.measure}
          options={measures}
          defaultValue="count"
          onChange={(value) => set(withMeasure(choice, value, fields))}
          widthClass="w-56"
        />
        {choice.measure === "sum" || choice.measure === "avg" ? (
          <SelectButton
            label="Number field"
            value={choice.field ?? ""}
            options={fields.numbers.map((d) => ({ value: d.key, label: d.label }))}
            defaultValue=""
            onChange={(value) => set({ ...choice, field: value || null })}
            widthClass="w-48"
          />
        ) : null}
        <span className="text-xs text-muted-foreground">grouped by</span>
        <SelectButton
          label="Group by"
          value={groupValue(choice)}
          options={[{ value: "", label: "No group (one number)" }, ...groups]}
          defaultValue=""
          onChange={(value) => set(withGroup(choice, value, fields))}
          widthClass="w-48"
        />
        {dated ? (
          <SelectButton
            label="Bucket"
            value={choice.bucket ?? "month"}
            options={BUCKET_OPTIONS}
            defaultValue="month"
            onChange={(value) => set({ ...choice, bucket: value as ExploreChoice["bucket"] })}
            widthClass="w-36"
          />
        ) : null}
        {choice.entity === "deals" && pipelines && showPicker(pipelines) ? (
          <SelectButton
            label="Pipeline"
            value={view.pipelineId ?? ""}
            options={reportPipelineOptions(pipelines)}
            defaultValue=""
            onChange={(id) => onChange({ ...view, pipelineId: id || null, statusId: null })}
            widthClass="w-48"
          />
        ) : null}
        {fields.left.length > 0 ? (
          <span className="flex items-center gap-1 text-xs text-muted-foreground">
            {fields.left.length} {fields.left.length === 1 ? "field cannot" : "fields cannot"} be grouped
            <InfoTip label="Why some fields cannot be grouped">
              <ul className="space-y-1">
                {fields.left.map((f) => (
                  <li key={f.key}>
                    <span className="font-medium">{f.label}.</span> {f.why}
                  </li>
                ))}
              </ul>
            </InfoTip>
          </span>
        ) : null}
      </div>

      <FilterBar
        entity={choice.entity}
        labels={labels}
        view={view}
        onChange={onChange}
        owners={owners}
        search
        stages={stages}
        fieldDefs={defs}
        mirror={mirror}
        count={body?.records ?? null}
      />

      <section
        className="min-w-0 rounded-xl border border-border bg-card p-4 sm:p-5"
        aria-label={title}
        aria-busy={busy || undefined}
      >
        <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        {problem ? (
          <p role="alert" className="mt-3 text-xs text-foreground">
            {problem}{" "}
            <Button variant="text" size="none" onClick={() => onChange(startAgain(view, choice))}>
              Start again
            </Button>
          </p>
        ) : read.state === "loading" || (read.state === "error" && read.key !== key) ? (
          <div className="mt-4">
            <SkeletonRows count={6} label="Reading the numbers" />
          </div>
        ) : read.state === "error" ? (
          <div role="alert" className="mt-3 flex flex-wrap items-center gap-3 text-xs text-foreground">
            <p className="min-w-0 flex-1">{read.message}</p>
            {read.refused ? (
              <Button variant="secondary" size="sm" onClick={() => onChange(startAgain(view, choice))}>
                Start again
              </Button>
            ) : (
              <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
                Try again
              </Button>
            )}
          </div>
        ) : (
          <div className={`mt-3 space-y-4 ${busy ? "pointer-events-none opacity-60" : ""}`}>
            {read.failed && !busy ? (
              <div role="alert" className="flex flex-wrap items-center gap-3 text-xs text-foreground">
                <p className="min-w-0 flex-1">{read.failed} These are the numbers from before.</p>
                {read.refused ? (
                  <Button variant="secondary" size="sm" onClick={() => onChange(startAgain(view, choice))}>
                    Start again
                  </Button>
                ) : (
                  <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
                    Try again
                  </Button>
                )}
              </div>
            ) : null}
            <Result
              body={read.body}
              title={title}
              open={opener}
              filtered={hasFilters(view)}
              onClear={() => onChange({ ...clearRecordFilters(view), explore: choice })}
              column={columnWord(choice, body, defs)}
            />
          </div>
        )}
      </section>
    </div>
  );
}

function Result({
  body,
  title,
  open,
  filtered,
  onClear,
  column,
}: {
  body: AggregateBody;
  title: string;
  open: (key: string | null | undefined) => ReturnType<typeof drill>;
  filtered: boolean;
  onClear: () => void;
  /** The head of the number column when the answer holds no money. */
  column: string;
}) {
  if (isEmpty(body)) {
    return (
      <div className="space-y-2 py-6 text-center text-xs text-muted-foreground">
        <p>{filtered ? "No record matches these filters." : "There are no records of this kind yet."}</p>
        {filtered ? (
          <Button variant="secondary" size="sm" onClick={onClear}>
            Clear the filters
          </Button>
        ) : null}
      </div>
    );
  }
  const charts = exploreCharts(body);
  const { rows, other, total, heads } = exploreRows(body);
  const grouped = body.groups.length > 0 && Boolean(body.group_by || body.group_field);
  // Each row that opens no list says why, once, in words.
  const whys = grouped ? [...new Set(rows.map((r) => open(r.key).why).filter(Boolean))] : [];
  const notes = [currencyNote(body), omittedNote(body), chartNote(body), emptyFieldNote(body), ...whys].filter(Boolean) as string[];
  return (
    <>
      {grouped
        ? charts.map((c) => (
            <div key={c.currency ?? "all"} data-explore-chart="">
              {c.currency && charts.length > 1 ? <p className="text-xs font-medium text-foreground">{c.currency}</p> : null}
              <div aria-hidden="true">
                <LiveChart
                  bare
                  spec={c.spec}
                  scale={CHART_SCALE}
                  onPick={(i) => {
                    const target = open(body.groups[i]?.key);
                    if (target.view) pushView(viewHref(target.view));
                  }}
                />
              </div>
            </div>
          ))
        : null}
      <div
        tabIndex={0}
        role="region"
        aria-label={`${title}, as a table`}
        className="overflow-x-auto rounded-lg border border-border focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
        data-explore-table=""
      >
        <table className="w-full text-xs">
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr className="text-muted-foreground">
              <th scope="col" className="px-2 py-1.5 text-left font-normal">
                {grouped ? "Group" : "Whole set"}
              </th>
              {heads.map((h) => (
                <th key={h ?? "n"} scope="col" className="px-2 py-1.5 text-right font-normal">
                  {h ?? column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {grouped
              ? rows.map((r, i) => <Line key={`${r.key ?? "none"}-${i}`} row={r} target={open(r.key)} />)
              : null}
            {grouped && other ? <Line row={other} target={{ view: null, why: NO_LINK_OTHER }} /> : null}
            <Line row={total} target={open(undefined)} total />
          </tbody>
        </table>
      </div>
      {notes.length > 0 ? (
        <ul className="space-y-1 text-xs text-muted-foreground" data-explore-notes="">
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : null}
    </>
  );
}

/** One row. The label opens the records behind it, or says why it cannot. */
function Line({ row, target, total = false }: { row: ExploreRow; target: ReturnType<typeof drill>; total?: boolean }) {
  const href = target.view ? viewHref(target.view) : null;
  return (
    <tr className={`border-t border-border ${total ? "font-medium text-foreground" : ""}`}>
      <th scope="row" className="break-words px-2 py-1 text-left font-normal text-foreground">
        {href ? (
          <a
            href={href}
            onClick={(e) => pushOnPlainClick(e, href)}
            title="Open the records"
            className="text-primary hover:underline pointer-coarse:inline-block pointer-coarse:min-h-10 pointer-coarse:leading-10"
          >
            {row.label}
          </a>
        ) : (
          <span title={target.why ?? undefined}>{row.label}</span>
        )}
      </th>
      {row.cells.map((c) => (
        <td key={c.currency ?? "n"} className="px-2 py-1 text-right tabular-nums text-foreground">
          {c.text}
        </td>
      ))}
    </tr>
  );
}
