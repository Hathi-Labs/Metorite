"use client";

/**
 * The Agents view · the external jobs of one agent (WS-MCP AMR-6, task 4205,
 * `agent_coordination.md` §3.12.14).
 *
 * Reading this as: the jobs that an agent started outside Metorite, such as a
 * GitHub Actions run, a local CI run, the merge queue, a review or a release.
 * Each one says its kind, its state, its age and a link. The map row, the dock
 * and the phone sheet draw these parts.
 *
 * ⚠️ The job name is untrusted text, drawn as text. A link draws only when
 * `safeLink` kept it (http or https), and it opens with `noopener noreferrer`.
 * A job state draws the square and the word of its lens state, so it adds no
 * colour of its own.
 */
import Icon from "@/components/Icon";

import {
  type JobRow,
  type JobTally,
  JOB_ICON,
  JOB_KIND_ICONS,
  JOB_KIND_WORDS,
  JOB_STATE_WORDS,
  jobRowWords,
  jobWords,
} from "../lib/agentDownstream";
import { childStartedWhen } from "../lib/agentMap";
import { lensIcon } from "../lib/agentLenses";
import { Square } from "./AgentSquares";

export const JOBS_LABEL = "Jobs";

/** The words of the link of a job, for a reader. */
export const jobLinkLabel = (row: Pick<JobRow, "name" | "job">): string => `Open ${row.name} (${JOB_KIND_WORDS[row.job]})`;

/** The link of one job, or nothing when it has none. A click on it never opens the row. */
export function JobLink({ row, size = 12 }: { row: JobRow; size?: number }) {
  if (!row.link) return null;
  return (
    <a
      href={row.link}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={jobLinkLabel(row)}
      title={row.link}
      data-agent-job-link=""
      onClick={(e) => e.stopPropagation()}
      className="inline-flex shrink-0 items-center text-primary hover:underline"
    >
      <Icon name="ExternalLink" size={size} aria-hidden />
    </a>
  );
}

/**
 * The short form of the job part of a card foot: the open jobs, then the
 * failed ones beside the failed icon. A reader hears `jobWords` in its place.
 */
export function JobShort({ jobs }: { jobs: JobTally }) {
  if (jobs.running === 0 && jobs.failed === 0) return null;
  return (
    <span aria-hidden className="inline-flex items-center gap-0.5 tabular-nums" data-agent-job-count="">
      <Icon name={JOB_ICON} size={11} />
      {jobs.running > 0 ? <span>{jobs.running} running</span> : null}
      {jobs.failed > 0 ? (
        <span className="ml-0.5 inline-flex items-center gap-0.5 text-destructive" data-agent-job-failed="">
          <Icon name={lensIcon("failed")} size={11} />
          {jobs.failed}
        </span>
      ) : null}
    </span>
  );
}

/** One job on one line: the square of its state, its kind, its name, its state word and its age. */
export function JobLine({ row, nowMs, compact = false }: { row: JobRow; nowMs?: number; compact?: boolean }) {
  const when = nowMs === undefined ? "" : childStartedWhen(row.age, nowMs);
  return (
    <>
      <Square state={row.state} />
      <Icon name={JOB_KIND_ICONS[row.job]} size={12} className="shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0 truncate font-medium" title={jobRowWords(row, when)}>
        {row.name}
      </span>
      {compact ? null : (
        <span className="shrink-0 text-muted-foreground" data-agent-job-state={row.jobState}>
          {JOB_STATE_WORDS[row.jobState]}
        </span>
      )}
    </>
  );
}

/** Every job of one session, the most urgent first, for the dock and the phone sheet. */
export function AgentJobs({ rows, nowMs }: { rows: readonly JobRow[]; nowMs: number }) {
  if (rows.length === 0) return null;
  const tally: JobTally = {
    running: rows.filter((r) => r.jobState === "running" || r.jobState === "queued").length,
    failed: rows.filter((r) => r.jobState === "failed").length,
  };
  const head = [`${rows.length} ${rows.length === 1 ? "job" : "jobs"}`, jobWords(tally)].filter(Boolean).join(" · ");
  return (
    <section aria-label={JOBS_LABEL} className="flex flex-col gap-1" data-agent-jobs="">
      <h4 className="text-[11px] font-medium text-muted-foreground">{head}</h4>
      <ul>
        {rows.map((row) => {
          const when = childStartedWhen(row.age, nowMs);
          return (
            <li
              key={row.id}
              className="flex min-h-10 min-w-0 items-center gap-2 border-b border-border"
              data-agent-detail-job={row.jobState}
              aria-label={jobRowWords(row, when)}
            >
              <Square state={row.state} />
              <Icon name={JOB_KIND_ICONS[row.job]} size={13} className="shrink-0 text-muted-foreground" aria-hidden />
              <span className="flex min-w-0 flex-1 flex-col leading-tight">
                <span className="truncate text-sm font-medium text-foreground">{row.name}</span>
                <span className="truncate text-[11px] text-muted-foreground">
                  {JOB_KIND_WORDS[row.job]} · {JOB_STATE_WORDS[row.jobState]}
                </span>
              </span>
              <span className="shrink-0 text-[11px] text-muted-foreground">{when}</span>
              <JobLink row={row} />
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default AgentJobs;
