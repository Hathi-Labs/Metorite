"use client";

/**
 * Settings → Import data (CRX 6a, task 2735, crm_complete.md §12 6a).
 *
 * A CRM admin of a Native CRM, while `CRM_IMPORT_ORGS` holds the company, picks
 * a file, checks which column goes to which field, sees the new rows, the
 * duplicates and the rows with a problem, and presses "Import 12 leads". The
 * card then shows the progress, the result and one Undo.
 *
 * The rows live on the server, so a reload opens the import that is not
 * finished. `lib/importData.ts` holds the words and the calls. `ImportView`
 * takes props only, so a test reads its markup.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ProgressBar from "@/components/ui/ProgressBar";
import SelectButton from "@/components/ui/SelectButton";
import { failureWords } from "@/lib/failureWords";

import { TRY_AGAIN } from "../lib/api";
import * as im from "../lib/importData";
import type { ImportEntity, ImportPatch, ImportRow, ImportRun } from "../lib/importData";
import * as tg from "../lib/tags";
import type { Tag } from "../lib/tags";
import { useTags } from "../lib/useTags";
import { TagSearch } from "./RecordTags";
import { Card, STATE_ROW } from "./SettingsCards";

export type ImportHandlers = {
  onEntity: (entity: ImportEntity) => void;
  onFile: (file: File) => void;
  onSheet: (sheet: string) => void;
  onPatch: (patch: ImportPatch) => void;
  /** The tag of each record: one that is there, a new name, or null for none. */
  onTag: (pick: { tag_id: string } | { name: string } | null) => void;
  onStart: (run: ImportRun) => void;
  onStop: (run: ImportRun) => void;
  onUndo: (run: ImportRun) => void;
  onRemove: (run: ImportRun) => void;
  onDownload: (run: ImportRun) => void;
  onOpen: (run: ImportRun | null) => void;
};

const PART = "space-y-2 px-4 py-3";
const PART_TITLE = "text-xs font-medium text-foreground";
const TONES = { new: "success", match: "warning", bad: "destructive" } as const;
const WORDS = { new: "New", match: "Duplicate", bad: "Problem" } as const;

/** The hidden file input behind a Button, as each upload of the app. Products (CRX 10f-1) uses it too. */
export function FileButton({
  label,
  busy,
  onFile,
  accept = im.FILE_TYPES,
}: {
  label: string;
  busy: boolean;
  onFile: (file: File) => void;
  /** The file types that the picker offers. */
  accept?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        accept={accept}
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) onFile(file);
        }}
      />
      <Button icon="Upload" size="sm" loading={busy} onClick={() => input.current?.click()}>
        {label}
      </Button>
    </>
  );
}

function RowList({ rows, total }: { rows: ImportRow[]; total: number }) {
  return (
    <ul className="divide-y divide-border/60 rounded-lg border border-border">
      {rows.map((r) => (
        <li key={r.n} className="flex flex-wrap gap-x-2 px-3 py-2 text-xs">
          <span className="text-muted-foreground">Row {r.n}</span>
          {r.name && <span className="min-w-0 break-words text-foreground">{r.name}</span>}
          <span className="min-w-0 basis-full break-words text-muted-foreground sm:basis-auto">
            {r.why}
          </span>
        </li>
      ))}
      {total > rows.length && (
        <li className="px-3 py-2 text-xs text-muted-foreground">
          And {im.numberText(total - rows.length)} more. Download the rows to see each one.
        </li>
      )}
    </ul>
  );
}

/** A list of rows that opens on a click. A short one starts open. */
function Rows({ title, rows, total }: { title: string; rows: ImportRow[]; total: number }) {
  // Null until a click. The list changes with each answer, so its size decides.
  const [picked, setPicked] = useState<boolean | null>(null);
  const open = picked ?? rows.length <= 5;
  if (rows.length === 0) return null;
  return (
    <section className={PART} aria-label={title}>
      <div className="flex items-center justify-between gap-2">
        <h3 className={PART_TITLE}>{title}</h3>
        <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setPicked(!open)}>
          {open ? "Hide" : "Show"}
        </Button>
      </div>
      {open && <RowList rows={rows} total={total} />}
    </section>
  );
}

function Draft({
  run,
  busy,
  tags,
  tagsOff,
  handlers,
}: {
  run: ImportRun;
  busy: boolean;
  /** The tags of the company (CRX 6e). Null: no tag can be put on. */
  tags: readonly Tag[] | null;
  /** The company has no tags now. */
  tagsOff: boolean;
  handlers: ImportHandlers;
}) {
  const plan = run.plan;
  if (!plan) return null;
  // With an answer missing, each date or number reads as a problem. So the card
  // asks first, and it shows what the rows become after the answer.
  const ready = plan.questions.every((q) => q.answer !== null);
  const fields = [
    { value: "", label: im.LEAVE_OUT },
    ...plan.fields.map((f) => ({ value: f.key, label: f.label })),
  ];
  return (
    <div className="divide-y divide-border/60">
      <section className={`${PART} flex flex-wrap items-center gap-2 space-y-0`} aria-label="The file">
        <p className="min-w-0 flex-1 basis-40 break-words text-sm text-foreground">
          {run.file_name}
          <span className="ml-2 text-xs text-muted-foreground">
            {im.fileText(run)}
          </span>
        </p>
        {run.sheets.length > 1 && (
          <SelectButton
            label="Sheet"
            prefix="Sheet:"
            value={run.sheet ?? ""}
            options={run.sheets.map((s) => ({ value: s, label: s }))}
            disabled={busy}
            onChange={handlers.onSheet}
          />
        )}
      </section>
      {plan.before && (
        <p className={`${PART} text-xs text-warning`} role="note">
          You imported this file before. Each row that is already there shows as a duplicate.
        </p>
      )}
      <section className={PART} aria-label="Columns">
        <h3 className={PART_TITLE}>Where each column goes</h3>
        <ul className="divide-y divide-border/60 rounded-lg border border-border">
          {plan.columns.map((c, i) => (
            <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
              <div className="min-w-0 flex-1 basis-40">
                <p className="break-words text-xs text-foreground">{c.heading}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {c.samples.join(" · ") || "No values"}
                </p>
              </div>
              <SelectButton
                label={`Field of ${c.heading}`}
                value={c.field ?? ""}
                defaultValue=""
                options={fields}
                filterAbove={10}
                disabled={busy}
                widthClass="max-w-[14rem]"
                onChange={(value) => handlers.onPatch({ mapping: im.mapWith(plan, i, value) })}
              />
            </li>
          ))}
        </ul>
      </section>
      {plan.questions.map((q) => (
        <section key={q.kind} className={PART} aria-label={im.questionText(q)}>
          <h3 className={PART_TITLE}>{im.questionText(q)}</h3>
          <div className="flex flex-wrap items-center gap-2" role="radiogroup">
            {im.questionChoices(q).map((choice) => (
              <Button
                key={choice.value}
                variant="secondary"
                size="sm"
                role="radio"
                aria-checked={q.answer === choice.value}
                selected={q.answer === choice.value}
                disabled={busy}
                onClick={() => handlers.onPatch(im.answerPatch(q, choice.value))}
              >
                {choice.label}
              </Button>
            ))}
            {q.by === "file" && (
              <span className="text-xs text-muted-foreground">Your file answers this. Change it when it is wrong.</span>
            )}
          </div>
        </section>
      ))}
      {ready && plan.shown.length > 0 && (
        <section className={PART} aria-label="First rows">
          <h3 className={PART_TITLE}>The first rows, as they come in</h3>
          <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Result</th>
                  {plan.shown.map((label, i) => (
                    <th key={i} className="whitespace-nowrap px-3 py-2 font-medium">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {plan.preview.map((r) => (
                  <tr key={r.n}>
                    <td className="px-3 py-2">
                      <Badge tone={TONES[r.outcome]} className="text-xs">
                        {WORDS[r.outcome]}
                      </Badge>
                    </td>
                    {r.cells.map((cell, i) => (
                      <td key={i} className="max-w-48 truncate px-3 py-2 text-foreground" title={cell}>
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {ready && <section className={PART} aria-label="What the import does">
        <dl className="grid grid-cols-3 gap-2">
          {im.planCounts(plan).map((c) => (
            <div key={c.key} className="rounded-lg border border-border px-3 py-2">
              <dt className="text-xs text-muted-foreground">{c.label}</dt>
              <dd className="text-base font-semibold text-foreground">{im.numberText(c.n)}</dd>
            </div>
          ))}
        </dl>
        {(plan.counts.companies ?? 0) > 0 && (
          <p className="text-xs text-muted-foreground">
            {im.countText(plan.counts.companies, "organizations")} will be added with these people.
          </p>
        )}
        {(plan.counts.noted ?? 0) > 0 && (
          <p className="text-xs text-muted-foreground">
            {im.notedText(plan.counts.noted)}
          </p>
        )}
        {plan.currencies.length > 0 && (
          <p className="text-xs text-muted-foreground">{im.currencyText(plan.currencies)}</p>
        )}
        {(plan.counts.match ?? 0) > 0 && (
          <div className="flex flex-wrap items-center gap-2" role="radiogroup" aria-label="Duplicates">
            <span className="text-xs text-muted-foreground">For a duplicate:</span>
            {(["skip", "update"] as const).map((value) => (
              <Button
                key={value}
                variant="secondary"
                size="sm"
                role="radio"
                aria-checked={run.on_match === value}
                selected={run.on_match === value}
                disabled={busy}
                onClick={() => handlers.onPatch({ on_match: value })}
              >
                {value === "skip" ? "Leave it as it is" : "Update it"}
              </Button>
            ))}
          </div>
        )}
      </section>}
      {ready && <Rows title="Duplicates" rows={plan.matches} total={plan.counts.match ?? 0} />}
      {ready && <Rows title="Rows with a problem" rows={plan.problems} total={plan.counts.bad ?? 0} />}
      {tagsOff && run.tag_id && (
        <p className={`${PART} text-xs text-warning`} role="note">
          {im.NO_TAGS}
        </p>
      )}
      {tags !== null && (
        <section className={PART} aria-label="Tag">
          <h3 className={PART_TITLE}>Tag these {im.ENTITY_CHOICES.find((c) => c.value === run.entity)?.label.toLowerCase() ?? "records"}</h3>
          <div className="max-w-64">
            <TagSearch
              tags={tags}
              value={run.tag_id ? (tags.find((t) => t.id === run.tag_id) ?? { id: run.tag_id, name: "A deleted tag", color: "gray" }) : null}
              disabled={busy}
              onPick={handlers.onTag}
            />
          </div>
          <p className="text-xs text-muted-foreground">
            {run.on_match === "update" && (plan.counts.match ?? 0) > 0
              ? "Each record that this import adds or updates gets the tag."
              : "Each record that this import adds gets the tag. You can leave this empty."}
          </p>
        </section>
      )}
      <footer className="flex flex-wrap items-center gap-2 px-4 py-3">
        <Button
          size="sm"
          disabled={busy || Boolean(plan.blocked)}
          loading={busy}
          onClick={() => handlers.onStart(run)}
        >
          {ready ? im.startLabel(run) : "Import"}
        </Button>
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => handlers.onRemove(run)}>
          Cancel
        </Button>
        {ready && im.hasReport(run) && (
          <Button variant="ghost" size="sm" icon="Download" onClick={() => handlers.onDownload(run)}>
            {im.reportLabel(run)}
          </Button>
        )}
        <p className="basis-full text-xs text-muted-foreground lg:ml-auto lg:basis-auto" role="status">
          {plan.blocked || im.QUIET_NOTE}
        </p>
      </footer>
    </div>
  );
}

function Running({ run, busy, handlers }: { run: ImportRun; busy: boolean; handlers: ImportHandlers }) {
  return (
    <div className={PART}>
      <p className="break-words text-sm text-foreground">{run.file_name}</p>
      <ProgressBar
        percent={run.total ? (100 * run.done) / run.total : 0}
        label={`Import of ${run.file_name}`}
        detail={im.progressText(run)}
      />
      <div className="flex flex-wrap items-center gap-2">
        {run.paused && (
          <Button size="sm" disabled={busy} onClick={() => handlers.onStart(run)}>
            Continue
          </Button>
        )}
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => handlers.onStop(run)}>
          Stop
        </Button>
        <p className="text-xs text-muted-foreground" role="status">
          {run.paused ? "It paused. Nothing is lost." : "You can leave this page. The import goes on."}
        </p>
      </div>
    </div>
  );
}

function EndedActions({ run, busy, handlers }: { run: ImportRun; busy: boolean; handlers: ImportHandlers }) {
  const wrote = (run.counts.made || 0) + (run.counts.changed || 0) > 0;
  const canUndo = run.state === "done" && run.can_undo && wrote;
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-1">
      {canUndo ? (
        <Button variant="secondary" size="sm" icon="Undo2" disabled={busy} onClick={() => handlers.onUndo(run)}>
          Undo
        </Button>
      ) : null}
      {run.state === "done" && wrote && (
        <Button variant="ghost" size="sm" href={im.listHref(run.entity)}>
          See the {im.entityName(run.entity).toLowerCase()}
        </Button>
      )}
      {run.state === "done" && im.hasReport(run) && (
        <Button
          variant="ghost"
          size="sm"
          icon="Download"
          aria-label={`${im.reportLabel(run)}: ${run.file_name}`}
          onClick={() => handlers.onDownload(run)}
        >
          {im.reportLabel(run)}
        </Button>
      )}
    </div>
  );
}

/** The card, drawn from props only. */
export function ImportView({
  runs,
  run,
  entity,
  loading = false,
  error = null,
  busy = false,
  tags = null,
  tagsOff = false,
  handlers,
}: {
  /** The imports of the company, the newest first. Null before the first answer. */
  runs: ImportRun[] | null;
  /** The import on screen, or null for the start. */
  run: ImportRun | null;
  entity: ImportEntity;
  loading?: boolean;
  error?: string | null;
  busy?: boolean;
  /** The tags of the company (CRX 6e). Null: no tag can be put on. */
  tags?: readonly Tag[] | null;
  /** The company has no tags now. A draft can hold one from before. */
  tagsOff?: boolean;
  handlers: ImportHandlers;
}) {
  const [all, setAll] = useState(false);
  const past = (runs ?? []).filter((r) => r.id !== run?.id);
  const listed = all ? past : past.slice(0, PAST_SHOWN);
  return (
    <>
      <Card
        title={im.IMPORT_TITLE}
        note={im.IMPORT_NOTE}
        stack
        action={
          run && (run.state === "done" || run.state === "undone") ? (
            <Button variant="secondary" size="sm" onClick={() => handlers.onOpen(null)}>
              Import another file
            </Button>
          ) : undefined
        }
      >
        {error && (
          <p className="px-4 pt-3 text-xs text-destructive" role="alert">
            {error}
          </p>
        )}
        {loading ? (
          <p className={STATE_ROW} role="status">
            Loading…
          </p>
        ) : !run ? (
          <div className={PART}>
            <div className="flex flex-wrap items-center gap-2">
              <SelectButton
                label="What the file holds"
                prefix="The file holds:"
                value={entity}
                options={im.ENTITY_CHOICES}
                widthClass="max-w-[18rem]"
                disabled={busy}
                onChange={(value) => handlers.onEntity(value as ImportEntity)}
              />
              <FileButton label="Choose a file" busy={busy} onFile={handlers.onFile} />
            </div>
            <p className="text-xs text-muted-foreground">{im.FILE_LIMITS} The first row holds the headings.</p>
          </div>
        ) : run.state === "draft" ? (
          <Draft run={run} busy={busy} tags={tags} tagsOff={tagsOff} handlers={handlers} />
        ) : run.state === "running" ? (
          <Running run={run} busy={busy} handlers={handlers} />
        ) : (
          <div className={PART}>
            <p className="break-words text-sm text-foreground">{run.file_name}</p>
            <p className="text-xs text-foreground" role="status">
              {im.resultText(run)}
            </p>
            <EndedActions run={run} busy={busy} handlers={handlers} />
          </div>
        )}
      </Card>
      {past.length > 0 && (
        <Card title="Earlier imports">
          <ul className="divide-y divide-border/60">
            {listed.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
                <div className="min-w-0 flex-1 basis-48">
                  <p className="break-words text-sm text-foreground">
                    {r.file_name}
                    <Badge tone={r.state === "done" ? "success" : "neutral"} className="ml-2 text-xs">
                      {im.stateText(r)}
                    </Badge>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {im.fileText(r)} · {im.whenText(r)}
                  </p>
                  {(r.state === "done" || r.state === "undone") && (
                    <p className="text-xs text-foreground">{im.resultText(r)}</p>
                  )}
                </div>
                {r.state === "done" || r.state === "undone" ? (
                  <EndedActions run={r} busy={busy} handlers={handlers} />
                ) : (
                  <Button variant="secondary" size="sm" disabled={busy} onClick={() => handlers.onOpen(r)}>
                    Open
                  </Button>
                )}
              </li>
            ))}
          </ul>
          {past.length > listed.length && (
            <div className="border-t border-border/60 px-4 py-2">
              <Button variant="ghost" size="sm" onClick={() => setAll(true)}>
                Show all {past.length}
              </Button>
            </div>
          )}
        </Card>
      )}
    </>
  );
}

/** The earlier imports that the card lists before a click. */
const PAST_SHOWN = 5;
const POLL_MS = 1000;

export default function ImportCard({ startWith = "leads" }: { startWith?: ImportEntity }) {
  const [runs, setRuns] = useState<ImportRun[] | null>(null);
  const [run, setRun] = useState<ImportRun | null>(null);
  const [entity, setEntity] = useState<ImportEntity>(startWith);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const file = useRef<File | null>(null);
  const tagList = useTags();

  const act = useCallback(async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (exc) {
      setError(failureWords(exc, TRY_AGAIN));
    } finally {
      setBusy(false);
    }
  }, []);

  // The first read. An import that is not finished opens by itself.
  useEffect(() => {
    let gone = false;
    void (async () => {
      try {
        const found = await im.listImports();
        const open = im.unfinished(found);
        const full = open ? await im.getImport(open.id) : null;
        if (gone) return;
        setRun((now) => now ?? full);
        setRuns(found);
      } catch (exc) {
        if (!gone) {
          setRuns([]);
          setError(failureWords(exc, TRY_AGAIN));
        }
      }
    })();
    return () => {
      gone = true;
    };
  }, []);

  // While it runs, the card asks how far it is.
  const runningId = run?.state === "running" ? run.id : null;
  useEffect(() => {
    if (!runningId) return;
    let timer: ReturnType<typeof setTimeout>;
    let gone = false;
    const ask = async () => {
      try {
        const next = await im.getImport(runningId);
        if (gone) return;
        setRun(next);
        if (next.state !== "running") {
          im.wakeCrm();
          return;
        }
      } catch {
        // A lost read is not a lost import. The next read tells.
      }
      if (!gone) timer = setTimeout(ask, POLL_MS);
    };
    timer = setTimeout(ask, POLL_MS);
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, [runningId]);

  // The next step is shorter than the plan, so it starts at the top. Without this
  // the progress stays above the screen.
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => {
    top.current?.scrollTo?.({ top: 0 });
  }, [run?.id, run?.state]);

  const refresh = async () => setRuns(await im.listImports());
  const send = (picked: File, sheet?: string) =>
    act(async () => {
      if (picked.size > im.MAX_FILE_BYTES) throw new Error(im.TOO_LARGE);
      const old = run?.state === "draft" ? run : null;
      const next = await im.uploadImport(old?.entity ?? entity, picked, sheet);
      file.current = picked;
      setRun(next);
      if (old) await im.removeImport(old.id).catch(() => undefined);
      await refresh();
    });

  const handlers: ImportHandlers = {
    onEntity: setEntity,
    onFile: (picked) => void send(picked),
    onSheet: (sheet) => {
      if (file.current) void send(file.current, sheet);
      else setError("Cancel, and choose the file again to read another sheet.");
    },
    onPatch: (patch) => run && void act(async () => setRun(await im.patchImport(run.id, patch))),
    onTag: (pick) =>
      run &&
      void act(async () => {
        const made = pick && "name" in pick ? await tg.makeTag(pick.name) : null;
        if (made) tg.tagsChanged();
        const id = made?.id ?? (pick && "tag_id" in pick ? pick.tag_id : "");
        setRun(await im.patchImport(run.id, { tag_id: id }));
      }),
    onStart: (r) => void act(async () => setRun(await im.startImport(r.id))),
    onStop: (r) =>
      void act(async () => {
        setRun(await im.stopImport(r.id));
        im.wakeCrm();
      }),
    onUndo: (r) =>
      void act(async () => {
        const next = await im.undoImport(r);
        im.wakeCrm();
        if (run?.id === r.id) setRun(next);
        await refresh();
      }),
    onRemove: (r) =>
      void act(async () => {
        await im.removeImport(r.id);
        setRun(null);
        await refresh();
      }),
    onDownload: (r) => void act(() => im.downloadReport(r.id)),
    onOpen: (r) =>
      void act(async () => {
        setRun(r ? await im.getImport(r.id) : null);
        await refresh();
      }),
  };

  return (
    <div ref={top} className="pb-askbar flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <ImportView
        runs={runs}
        run={run}
        entity={entity}
        loading={runs === null}
        error={error}
        busy={busy}
        tags={tagList.tags}
        tagsOff={!tagList.on && !tagList.unknown}
        handlers={handlers}
      />
    </div>
  );
}
