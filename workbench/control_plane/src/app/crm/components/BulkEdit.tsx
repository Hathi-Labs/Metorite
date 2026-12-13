"use client";

/**
 * The bulk edit of a list (CRX 6c, task 6130, crm_complete.md §12 6c).
 *
 * A CRM admin ticks rows, or "Select all 214 leads of this filter". A bar over
 * the list then offers "Assign owner" and "Edit a field". The dialog asks for one
 * value, says how many records will change and how many will not, runs it, and
 * offers one Undo. With `CRM_BULK_EDIT_ORGS` off, the page mounts none of this.
 *
 * The run lives on the server, so a closed dialog does not stop it. Its Undo is
 * in the Change history too.
 */

import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import ProgressBar from "@/components/ui/ProgressBar";
import SelectButton from "@/components/ui/SelectButton";
import { failureWords } from "@/lib/failureWords";
import { invalidate } from "@/lib/dataCache";

import { TRY_AGAIN } from "../lib/api";
import * as be from "../lib/bulkEdit";
import type { BulkRun, Picked } from "../lib/bulkEdit";
import { checkValue, formValue, isEmptyValue } from "../lib/fieldLayout";
import { fieldOptions, type FieldDef } from "../lib/fields";
import type { CrmOwner } from "../lib/filterBar";
import type { EntitySlug } from "../lib/types";
import FieldInput from "./FieldInput";

const OWNER = "owner_email";
const POLL_MS = 1000;

/** What the dialog changes. */
export type BulkWhat = "owner" | "field" | "tag";
const TITLES: Record<BulkWhat, string> = { owner: "Assign owner", field: "Edit a field", tag: "Add or remove a tag" };
const isTag = (key: string) => key.startsWith("~tag.");

/** The bar over the list, while a row is ticked. */
export function BulkBar({
  entity,
  picked,
  total,
  filtered,
  onAll,
  onClear,
  onEdit,
  tags = false,
}: {
  entity: EntitySlug;
  picked: Picked;
  total: number;
  filtered: boolean;
  onAll: () => void;
  onClear: () => void;
  onEdit: (what: BulkWhat) => void;
  /** The company has the tags on (CRX 6e). */
  tags?: boolean;
}) {
  return (
    <div
      role="region"
      aria-label="Selected records"
      data-guide="crm.bulk-bar"
      className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border bg-secondary/40 px-4 py-2"
    >
      <p className="text-xs font-medium text-foreground" role="status">
        {be.selectedText(picked, total, entity)}
      </p>
      {be.atCap(picked) && <p className="text-xs text-muted-foreground">{be.CAP_TEXT}</p>}
      {!picked.all && total > picked.ids.length && (
        <Button variant="ghost" size="sm" onClick={onAll}>
          {be.selectAllText(total, entity, filtered)}
        </Button>
      )}
      <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
        <Button variant="secondary" size="sm" icon="UserRound" onClick={() => onEdit("owner")}>
          Assign owner
        </Button>
        <Button variant="secondary" size="sm" icon="Pencil" onClick={() => onEdit("field")}>
          Edit a field
        </Button>
        {tags && (
          <Button variant="secondary" size="sm" icon="Tag" onClick={() => onEdit("tag")}>
            Tags
          </Button>
        )}
        <Button variant="ghost" size="sm" onClick={onClear}>
          Clear
        </Button>
      </div>
    </div>
  );
}

/** One change, from the check to the Undo. Props only, so a test reads it. */
export function BulkSteps({
  run,
  owner,
  busy,
  onAct,
  onBack,
  onClose,
}: {
  run: BulkRun;
  /** It changes the owner. */
  owner: boolean;
  busy: boolean;
  onAct: (act: "start" | "stop" | "undo") => void;
  onBack: () => void;
  onClose: () => void;
}) {
  const change = run.counts.change ?? 0;
  return (
    <div className="space-y-3 text-sm">
      <p className="break-words font-medium text-foreground">{run.title}</p>
      {run.state === "draft" && (
        <>
          <ul className="space-y-1 text-foreground" aria-label="What will change">
            {be.planLines(run).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">{be.quietText(owner)} You can undo it for 30 days.</p>
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" disabled={change === 0} loading={busy} onClick={() => onAct("start")}>
              {be.startText(run)}
            </Button>
            <Button variant="ghost" size="sm" disabled={busy} onClick={onBack}>
              Back
            </Button>
          </div>
        </>
      )}
      {run.state === "running" && (
        <>
          <ProgressBar
            percent={run.total ? (100 * run.done) / run.total : 0}
            label={run.title}
            detail={be.progressText(run)}
          />
          <div className="flex flex-wrap items-center gap-2">
            {run.paused && (
              <Button size="sm" disabled={busy} onClick={() => onAct("start")}>
                Continue
              </Button>
            )}
            <Button variant="secondary" size="sm" disabled={busy} onClick={() => onAct("stop")}>
              Stop
            </Button>
            <p className="text-xs text-muted-foreground" role="status">
              {run.paused
                ? "It paused. Nothing is lost."
                : "You can close this. The change goes on, and the Change history has its Undo."}
            </p>
          </div>
        </>
      )}
      {(run.state === "done" || run.state === "undone") && (
        <>
          <p className="text-foreground" role="status">
            {be.resultText(run)}
          </p>
          {run.left_out.length > 0 && (
            <ul className="max-h-48 divide-y divide-border/60 overflow-y-auto rounded-lg border border-border text-xs" aria-label="Records that did not change">
              {run.left_out.map((r, i) => (
                <li key={i} className="flex flex-wrap gap-x-2 px-3 py-2">
                  <span className="text-foreground">{r.name}</span>
                  <span className="text-muted-foreground">{r.why}</span>
                </li>
              ))}
              {(run.counts.bad ?? 0) > run.left_out.length && (
                <li className="px-3 py-2 text-muted-foreground">
                  And {((run.counts.bad ?? 0) - run.left_out.length).toLocaleString("en-US")} more.
                </li>
              )}
            </ul>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={onClose}>
              Done
            </Button>
            {run.can_undo && run.state === "done" && (
              <Button variant="secondary" size="sm" icon="Undo2" loading={busy} onClick={() => onAct("undo")}>
                Undo
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default function BulkDialog({
  entity,
  what,
  picked,
  total,
  query,
  filters = [],
  owners,
  onClose,
  onChanged,
}: {
  entity: EntitySlug;
  /** "owner" asks for the new owner at once. "field" and "tag" ask what to change first. */
  what: BulkWhat;
  picked: Picked;
  total: number;
  /** The query string of the list on screen. */
  query: string;
  /** The filters in force, in words (`filterWords`). */
  filters?: readonly string[];
  owners: ReadonlyArray<CrmOwner> | null;
  /** `changed`: the records changed, so the ticks go. */
  onClose: (changed: boolean) => void;
  /** Records changed, so the page reads its list again. */
  onChanged: () => void;
}) {
  const [fields, setFields] = useState<FieldDef[] | null>(null);
  const [key, setKey] = useState(what === "owner" ? OWNER : "");
  const [value, setValue] = useState<unknown>(null);
  const [run, setRun] = useState<BulkRun | null>(null);
  // The list reads again after the change, so its total can move. This one stays.
  const [chosen] = useState(() => be.selectedText(picked, total, entity, filters));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wrong, setWrong] = useState<string | null>(null);

  useEffect(() => {
    let gone = false;
    be.bulkFields(entity)
      .then((found) => !gone && setFields(found))
      .catch((exc) => !gone && setError(failureWords(exc, TRY_AGAIN)));
    return () => {
      gone = true;
    };
  }, [entity]);

  // While it runs, the dialog asks how far it is.
  const runningId = run?.state === "running" ? run.id : null;
  useEffect(() => {
    if (!runningId) return;
    let timer: ReturnType<typeof setTimeout>;
    let gone = false;
    const ask = async () => {
      try {
        const next = await be.getBulk(runningId);
        if (gone) return;
        setRun(next);
        if (next.state !== "running") return;
      } catch {
        // A lost read is not a lost run. The next read tells.
      }
      if (!gone) timer = setTimeout(ask, POLL_MS);
    };
    timer = setTimeout(ask, 300);
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, [runningId]);

  const ended = run?.state === "done" || run?.state === "undone" ? `${run.id}:${run.state}` : null;
  useEffect(() => {
    if (!ended) return;
    invalidate("crm:");
    onChanged();
    // Once for each end. `onChanged` is a new function at each draw of the page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ended]);

  const work = async (doing: () => Promise<BulkRun | null>) => {
    setBusy(true);
    setError(null);
    try {
      setRun(await doing());
    } catch (exc) {
      setError(failureWords(exc, TRY_AGAIN));
    } finally {
      setBusy(false);
    }
  };
  const def = fields?.find((f) => f.key === key) ?? null;
  const empty = value === null || value === undefined || isEmptyValue(value);
  const check = () => {
    if (!def || empty) return;
    const problem = key === OWNER ? null : checkValue(def, value);
    setWrong(problem);
    if (!problem) void work(() => be.makeBulk(entity, picked, query, key, value));
  };
  const drop = async () => {
    if (run?.state === "draft") await be.removeBulk(run.id).catch(() => undefined);
    return null;
  };
  // A call is on its way. The dialog stays until it knows what came of it, so a
  // run that started is never taken for a draft.
  const close = () => {
    if (busy) return;
    if (run?.state === "draft") void drop();
    onClose(run !== null && run.state !== "draft");
  };
  const members = (owners ?? []).filter((o) => o.member);
  const pick = (next: string) => {
    const found = fields?.find((f) => f.key === next);
    setKey(next);
    setWrong(null);
    setValue(found && next !== OWNER ? (formValue(found, null) ?? null) : null);
  };

  return (
    <Modal
      open
      onClose={close}
      title={run?.state === "undone" ? "Undone" : TITLES[what]}
      description={chosen}
      size="sm"
      closeLabel="Close"
      className="max-h-[85vh]"
    >
      <div className="space-y-3 p-4">
        {error && (
          <p className="text-xs text-destructive" role="alert">
            {error}
          </p>
        )}
        {run ? (
          <BulkSteps
            run={run}
            owner={key === OWNER}
            busy={busy}
            onAct={(act) => void work(() => be.bulkAct[act](run.id))}
            onBack={() => void work(drop)}
            onClose={close}
          />
        ) : fields === null ? (
          !error && (
            <p className="text-xs text-muted-foreground" role="status">
              Loading…
            </p>
          )
        ) : (
          <>
            {what !== "owner" && (
              <SelectButton
                label={what === "tag" ? "What to do" : "Field"}
                prompt={what === "tag" ? "Add or remove" : "Pick a field"}
                value={key}
                options={fields
                  .filter((f) => isTag(f.key) === (what === "tag"))
                  .map((f) => ({ value: f.key, label: f.label }))}
                filterAbove={10}
                widthClass="w-full"
                onChange={pick}
              />
            )}
            {key === OWNER ? (
              <SelectButton
                label="New owner"
                prompt="Pick a member"
                value={typeof value === "string" ? value : ""}
                options={members.map((o) => ({ value: o.email, label: o.name || o.email, hint: o.name ? o.email : undefined }))}
                filterAbove={8}
                widthClass="w-full"
                onChange={setValue}
              />
            ) : isTag(key) ? (
              <SelectButton
                label="Tag"
                prompt="Pick a tag"
                value={typeof value === "string" ? value : ""}
                options={fieldOptions(def).map((o) => ({ value: o.value, label: o.label }))}
                filterAbove={8}
                widthClass="w-full"
                onChange={setValue}
              />
            ) : (
              def && (
                <FieldInput
                  key={def.key}
                  def={def}
                  value={value}
                  error={wrong}
                  onChange={(next) => {
                    setValue(next);
                    setWrong(null);
                  }}
                />
              )
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" disabled={!def || empty} loading={busy} onClick={check}>
                Check
              </Button>
              <Button variant="ghost" size="sm" disabled={busy} onClick={close}>
                Cancel
              </Button>
              <p className="basis-full text-xs text-muted-foreground">
                The check changes nothing. It counts what will change.
              </p>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
