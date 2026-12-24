"use client";

/**
 * Settings → Targets (CRX rung 9c, task 6151, crm_complete.md §15).
 *
 * Interaction: a CRM admin picks a month or a quarter, picks who (the company
 * or one member), the pipeline and the currency, types a won amount and presses
 * "Set target". The line shows at once with its percent of the won amount, and
 * the mark offers Undo. "Change" edits the amount of one line, and "Clear"
 * removes it. Each write is one row of the Change history.
 *
 * ⚠️ This file computes nothing. The server sends each line with its won side
 * and its percent, and `lib/targets.ts` holds the words. Only an admin reaches
 * the section (`settingsSections.ts`), and the route checks the admin again.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import ProgressBar from "@/components/ui/ProgressBar";
import SaveMark, { type SaveMarkProps } from "@/components/ui/SaveMark";
import SelectButton from "@/components/ui/SelectButton";
import { useAction } from "@/lib/useAction";
import { useCachedResource } from "@/lib/useCachedResource";

import { TRY_AGAIN } from "../lib/api";
import {
  AMOUNT_HINT,
  CLEAR_LABEL,
  NO_TARGETS,
  PERIOD_OPTIONS,
  SET_LABEL,
  TARGETS_NOTE,
  TARGETS_TITLE,
  apartText,
  keyOf,
  parseAmount,
  periodLabel,
  pipelineOptions,
  pipelineText,
  readTargets,
  TARGET_CALLS,
  setSpec,
  shiftPeriod,
  targetSentence,
  targetsKey,
  whoOptions,
  whoText,
  wonDealsText,
  type Money,
  type TargetKey,
  type TargetLine,
  type TargetPeriod,
  type TargetsBody,
} from "../lib/targets";
import { useCompactMoney } from "../lib/useCompactMoney";
import { useOwners, usePipelines } from "../lib/useCrmMode";
import { Card, STATE_ROW } from "./SettingsCards";

/** What the card can do. The caller owns the writes. */
export type TargetHandlers = {
  onPeriod: (period: TargetPeriod) => void;
  /** -1: the period before. 1: the period after. */
  onShift: (step: -1 | 1) => void;
  /** Set `amount` on `key`. `before` is the amount of now, for Undo. Null clears. */
  onSet: (key: TargetKey, amount: number | null, before: number | null, who: string) => void;
};

function LineRow({
  body,
  line,
  disabled,
  money,
  onSet,
}: {
  body: TargetsBody;
  line: TargetLine;
  disabled: boolean;
  money: Money;
  onSet: TargetHandlers["onSet"];
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [bad, setBad] = useState(false);
  const who = whoText(line);
  const apart = apartText(line, money);
  const id = `target-${line.id}`;
  const save = () => {
    const amount = parseAmount(draft ?? "");
    if (amount === "bad") {
      setBad(true);
      return;
    }
    setBad(false);
    setDraft(null);
    if (amount !== line.amount) onSet(keyOf(body, line), amount, line.amount, who);
  };
  return (
    <li className="space-y-2 px-4 py-3" data-target-line={line.id}>
      <div className="flex flex-wrap items-center gap-2">
        <p className="min-w-0 flex-1 basis-40 break-words text-sm text-foreground">
          {who}
          <span className="ml-2 text-xs text-muted-foreground">
            {pipelineText(line)} · {line.currency}
          </span>
        </p>
        {draft === null ? (
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <Button variant="ghost" size="sm" disabled={disabled} onClick={() => setDraft(String(line.amount))}>
              Change
            </Button>
            <Button
              variant="ghost"
              size="sm"
              disabled={disabled}
              aria-label={`Clear the target of ${who}`}
              onClick={() => onSet(keyOf(body, line), null, line.amount, who)}
            >
              {CLEAR_LABEL}
            </Button>
          </div>
        ) : (
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              save();
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") setDraft(null);
            }}
          >
            <Input
              inputSize="sm"
              className="w-32"
              inputMode="decimal"
              value={draft}
              autoFocus
              aria-label={`The target of ${who}, in ${line.currency}`}
              aria-invalid={bad || undefined}
              aria-describedby={bad ? `${id}-bad` : undefined}
              onChange={(e) => setDraft(e.target.value)}
            />
            <Button size="sm" type="submit" disabled={disabled}>
              Save
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setDraft(null)}>
              Cancel
            </Button>
            {bad && (
              <p id={`${id}-bad`} className="w-full text-xs text-destructive">
                {AMOUNT_HINT}
              </p>
            )}
          </form>
        )}
      </div>
      <ProgressBar
        percent={line.percent}
        label={`The target of ${who}`}
        detail={`${targetSentence(line, money)} · ${wonDealsText(line.won_deals)}`}
        valueText={`${line.percent}%`}
      />
      {apart && <p className="text-xs text-muted-foreground">{apart}</p>}
    </li>
  );
}

function NewTarget({
  body,
  whos,
  pipelines,
  disabled,
  onSet,
  result,
}: {
  body: TargetsBody;
  whos: Array<{ value: string; label: string }>;
  pipelines: Array<{ value: string; label: string }>;
  disabled: boolean;
  onSet: TargetHandlers["onSet"];
  /** The mark of the last write, with its Undo. */
  result: React.ReactNode;
}) {
  const [who, setWho] = useState("");
  const [pipeline, setPipeline] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [amount, setAmount] = useState("");
  const [bad, setBad] = useState(false);
  const submit = () => {
    const value = parseAmount(amount);
    if (value === "bad" || value === null) {
      setBad(true);
      return;
    }
    setBad(false);
    const key: TargetKey = {
      period: body.period,
      start: body.start,
      owner_email: who || null,
      pipeline_id: pipeline || null,
      currency: currency.trim().toUpperCase() || "INR",
    };
    const held = body.lines.find(
      (l) => l.owner_email === key.owner_email && l.pipeline_id === key.pipeline_id && l.currency === key.currency,
    );
    onSet(key, value, held ? held.amount : null, whos.find((w) => w.value === who)?.label ?? who);
    setAmount("");
  };
  return (
    <form
      className="flex flex-wrap items-end gap-2 px-4 py-3"
      aria-label="Set a target"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <p className="w-full text-xs text-muted-foreground">
        Set a target for {periodLabel(body.period, body.start)}. A target for the same person, pipeline and currency changes its amount.
      </p>
      <SelectButton label="For" value={who} options={whos} defaultValue="" widthClass="w-44" disabled={disabled} onChange={setWho} />
      <SelectButton
        label="Pipeline"
        value={pipeline}
        options={pipelines}
        defaultValue=""
        widthClass="w-40"
        disabled={disabled}
        onChange={setPipeline}
      />
      <Input
        inputSize="md"
        className="w-20"
        aria-label="Currency"
        maxLength={3}
        value={currency}
        onChange={(e) => setCurrency(e.target.value)}
      />
      <Input
        inputSize="md"
        className="w-36"
        inputMode="decimal"
        placeholder="Won amount"
        aria-label="Won amount"
        aria-invalid={bad || undefined}
        aria-describedby={bad ? "target-new-bad" : undefined}
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
      />
      <Button size="md" type="submit" icon="Target" disabled={disabled}>
        {SET_LABEL}
      </Button>
      {result}
      {bad && (
        <p id="target-new-bad" className="w-full text-xs text-destructive">
          {AMOUNT_HINT}
        </p>
      )}
    </form>
  );
}

/** The card, drawn from what the caller holds. A test renders it. */
export function TargetsView({
  body,
  period,
  error,
  loading = false,
  onRetry,
  busy,
  money,
  whos,
  pipelines,
  mark,
  handlers,
}: {
  body?: TargetsBody;
  period: TargetPeriod;
  error: string | null;
  loading?: boolean;
  onRetry: () => void;
  busy: boolean;
  money: Money;
  whos: Array<{ value: string; label: string }>;
  pipelines: Array<{ value: string; label: string }>;
  mark: SaveMarkProps["action"];
  handlers: TargetHandlers;
}) {
  const controls = (
    <div className="flex flex-wrap items-center gap-2">
      <SelectButton
        label="Period"
        value={period}
        options={PERIOD_OPTIONS}
        defaultValue="month"
        widthClass="w-32"
        onChange={(next) => handlers.onPeriod(next as TargetPeriod)}
      />
      <Button size="icon-sm" variant="ghost" icon="ChevronLeft" aria-label="The period before" disabled={!body} onClick={() => handlers.onShift(-1)} />
      <span className="min-w-28 text-center text-xs font-medium text-foreground" aria-live="polite">
        {body ? periodLabel(body.period, body.start) : ""}
      </span>
      <Button size="icon-sm" variant="ghost" icon="ChevronRight" aria-label="The period after" disabled={!body} onClick={() => handlers.onShift(1)} />
    </div>
  );
  return (
    <Card title={TARGETS_TITLE} note={TARGETS_NOTE} stack action={controls}>
      {!body && error && !loading ? (
        <div className={STATE_ROW} role="alert">
          <span className="text-destructive">{error || TRY_AGAIN}</span>
          <Button size="sm" variant="secondary" onClick={onRetry}>
            Retry
          </Button>
        </div>
      ) : !body ? (
        <p className={STATE_ROW} role="status">
          Loading the targets…
        </p>
      ) : (
        <div className="divide-y divide-border/60">
          {body.lines.length === 0 ? (
            <p className={STATE_ROW}>{NO_TARGETS}</p>
          ) : (
            <ul className="divide-y divide-border/60" aria-label={`Targets of ${periodLabel(body.period, body.start)}`}>
              {body.lines.map((line) => (
                <LineRow key={line.id} body={body} line={line} disabled={busy} money={money} onSet={handlers.onSet} />
              ))}
            </ul>
          )}
          <NewTarget body={body} whos={whos} pipelines={pipelines} disabled={busy} onSet={handlers.onSet}
            result={<SaveMark action={mark} />} />
        </div>
      )}
    </Card>
  );
}

/** Settings → Targets. Admin only: the page draws it for an admin of a Native CRM. */
export default function TargetsCard() {
  const [period, setPeriod] = useState<TargetPeriod>("month");
  const [start, setStart] = useState<string | null>(null);
  const read = useCachedResource<TargetsBody>(targetsKey(period, start), () => readTargets(period, start));
  const owners = useOwners(true);
  const { pipelines } = usePipelines(true);
  const money = useCompactMoney();
  const save = useAction();
  const body = read.data && read.data.period === period ? read.data : undefined;

  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <TargetsView
        body={body}
        period={period}
        error={read.error}
        loading={read.loading}
        onRetry={read.refresh}
        busy={save.phase === "running"}
        money={money}
        whos={whoOptions(owners)}
        pipelines={pipelineOptions(pipelines)}
        mark={save}
        handlers={{
          onPeriod: (next) => {
            setPeriod(next);
            setStart(body ? body.start : start);
          },
          onShift: (step) => {
            if (body) setStart(shiftPeriod(body.period, body.start, step));
          },
          onSet: (key, amount, before, who) => void save.run(setSpec(TARGET_CALLS, key, amount, before, who)),
        }}
      />
    </div>
  );
}
