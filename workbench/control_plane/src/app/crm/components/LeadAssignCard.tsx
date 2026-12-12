"use client";

/**
 * Settings, Who gets new leads (CRX 10b, task 6195): a CRM admin sets, for each lead
 * list, the rules that give a new lead its owner, in order. The first rule that fits
 * wins. An owner that a person picks always wins, and a lead that exists keeps its
 * owner. The page mounts it with `CRM_LEAD_ASSIGN_ORGS` on only.
 */

import { useId, useState } from "react";

import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Input } from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import { put } from "@/lib/dataCache";
import { failureWords } from "@/lib/failureWords";
import { useCachedResource } from "@/lib/useCachedResource";

import { TRY_AGAIN } from "../lib/api";
import type { CrmOwner } from "../lib/filterBar";
import {
  MATCH_OPTIONS,
  RULES_MAX,
  SOURCE_OPTIONS,
  VALUE_MAX,
  draftChanged,
  draftOf,
  draftProblem,
  matchWords,
  moveRule,
  newRule,
  readRules,
  saveRules,
  LEAD_ASSIGN_KEY,
  type AssignRule,
  type AssignRules,
  type DraftRule,
  type RuleField,
} from "../lib/leadAssign";
import { DEFAULT_LEAD_LIST_LABEL } from "../lib/pipelines";
import { useLeadPipelines, useOwners } from "../lib/useCrmMode";
import { Card, STATE_ROW } from "./SettingsCards";

const NOTE =
  "A new lead with no owner goes to the first rule that fits it. An owner that a person picks always wins, and a lead that exists keeps its owner.";

function ownerName(owners: CrmOwner[], email: string | null): string {
  if (!email) return "nobody";
  return owners.find((o) => o.email.toLowerCase() === email.toLowerCase())?.name ?? email;
}

export type RuleRowProps = {
  rule: DraftRule;
  index: number;
  count: number;
  saved: AssignRule | null;
  members: CrmOwner[];
  busy: boolean;
  onChange: (rule: DraftRule) => void;
  onMove: (step: -1 | 1) => void;
  onRemove: () => void;
};

function RuleRow({ rule, index, count, saved, members, busy, onChange, onMove, onRemove }: RuleRowProps) {
  const uid = useId();
  const n = index + 1;
  const memberOptions = members.map((m) => ({ value: m.email, label: m.name ?? m.email }));
  return (
    <li className="space-y-3 px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3 className="min-w-0 flex-1 basis-40 text-xs font-semibold text-foreground">
          Rule {n} · {matchWords(rule)}
        </h3>
        <div className="flex shrink-0 items-center gap-1">
          <Button variant="ghost" size="sm" disabled={busy || index === 0} onClick={() => onMove(-1)} aria-label={`Move rule ${n} up`}>
            Up
          </Button>
          <Button variant="ghost" size="sm" disabled={busy || index === count - 1} onClick={() => onMove(1)} aria-label={`Move rule ${n} down`}>
            Down
          </Button>
          <Button variant="ghost" size="sm" disabled={busy} onClick={onRemove} aria-label={`Remove rule ${n}`}>
            Remove
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <label htmlFor={`${uid}-match`} className="block text-xs font-medium text-foreground">
            Which leads
          </label>
          <SelectButton
            id={`${uid}-match`}
            label={`Which leads, rule ${n}`}
            value={rule.field ?? "rest"}
            options={MATCH_OPTIONS}
            disabled={busy}
            widthClass="w-48"
            onChange={(v) => {
              const field = (v === "rest" ? null : v) as RuleField;
              onChange({ ...rule, field, value: field === "source" ? SOURCE_OPTIONS[0].value : field ? rule.value : "" });
            }}
          />
        </div>
        {rule.field === "lead_source" && (
          <div className="min-w-0 flex-1 basis-40 space-y-1">
            <label htmlFor={`${uid}-value`} className="block text-xs font-medium text-foreground">
              Lead source
            </label>
            <Input
              id={`${uid}-value`}
              value={rule.value}
              maxLength={VALUE_MAX}
              placeholder="Expo"
              disabled={busy}
              onChange={(e) => onChange({ ...rule, value: e.target.value })}
            />
          </div>
        )}
        {rule.field === "source" && (
          <div className="space-y-1">
            <label htmlFor={`${uid}-source`} className="block text-xs font-medium text-foreground">
              Came from
            </label>
            <SelectButton
              id={`${uid}-source`}
              label={`Came from, rule ${n}`}
              value={rule.value}
              options={SOURCE_OPTIONS}
              disabled={busy}
              widthClass="w-40"
              onChange={(value) => onChange({ ...rule, value })}
            />
          </div>
        )}
      </div>
      <Tabs
        tabs={[
          { id: "member", label: "One member" },
          { id: "turn", label: "Take turns" },
        ]}
        activeTab={rule.kind}
        onTabChange={(id) =>
          onChange({ ...rule, kind: id === "member" ? "member" : "turn", emails: id === "member" ? rule.emails.slice(0, 1) : rule.emails })
        }
        variant="segmented"
        chrome="inline"
      />
      {rule.kind === "member" ? (
        <div className="space-y-1">
          <label htmlFor={`${uid}-owner`} className="block text-xs font-medium text-foreground">
            Owner
          </label>
          <SelectButton
            id={`${uid}-owner`}
            label={`Owner, rule ${n}`}
            value={rule.emails[0] ?? ""}
            options={memberOptions}
            disabled={busy}
            widthClass="w-full sm:w-72"
            onChange={(email) => onChange({ ...rule, emails: [email] })}
          />
        </div>
      ) : (
        <fieldset className="space-y-1.5">
          <legend className="text-xs font-medium text-foreground">Members who take turns</legend>
          {members.map((m) => (
            <label key={m.email} className="flex items-center gap-2 text-sm text-foreground">
              <Checkbox
                checked={rule.emails.includes(m.email)}
                disabled={busy}
                onChange={(e) =>
                  onChange({
                    ...rule,
                    emails: e.target.checked ? [...rule.emails, m.email] : rule.emails.filter((x) => x !== m.email),
                  })
                }
              />
              {m.name ?? m.email}
            </label>
          ))}
        </fieldset>
      )}
      {saved && saved.kind === "turn" && rule.kind === "turn" && (
        <p className="text-xs text-muted-foreground">Next lead goes to {ownerName(members, saved.next)}.</p>
      )}
    </li>
  );
}

export type LeadAssignViewProps = {
  lists: { value: string; label: string }[];
  list: string;
  onList: (value: string) => void;
  saved: AssignRule[] | null;
  draft: DraftRule[];
  members: CrmOwner[];
  busy: boolean;
  error: string | null;
  done: string | null;
  onRetry: () => void;
  onDraft: (rules: DraftRule[]) => void;
  onSave: () => void;
};

/** The card, drawn from props only. */
export function LeadAssignView({
  lists,
  list,
  onList,
  saved,
  draft,
  members,
  busy,
  error,
  done,
  onRetry,
  onDraft,
  onSave,
}: LeadAssignViewProps) {
  const uid = useId();
  const problem = draftProblem(draft);
  const changed = saved !== null && draftChanged(saved, draft);
  const memberEmails = members.map((m) => m.email);
  return (
    <Card title="Who gets new leads" note={NOTE}>
      {lists.length > 1 && (
        <div className="space-y-1 border-b border-border/60 px-4 py-3">
          <label htmlFor={`${uid}-list`} className="block text-xs font-medium text-foreground">
            Lead list
          </label>
          <SelectButton id={`${uid}-list`} label="Lead list" value={list} options={lists} disabled={busy} widthClass="w-64" onChange={onList} />
        </div>
      )}
      {error && (
        <div className={STATE_ROW} role="alert">
          <span className="text-destructive">{error}</span>
          {saved === null && (
            <Button size="sm" variant="secondary" onClick={onRetry}>
              Retry
            </Button>
          )}
        </div>
      )}
      {saved === null ? (
        !error && (
          <p className={STATE_ROW} role="status">
            Loading…
          </p>
        )
      ) : (
        <>
          {draft.length === 0 ? (
            <p className="px-4 py-3 text-xs text-muted-foreground">
              No rules yet. Each new lead goes to the person who adds it. Add a rule to share the leads.
            </p>
          ) : (
            <ul className="divide-y divide-border/60">
              {draft.map((rule, index) => (
                <RuleRow
                  key={rule.key}
                  rule={rule}
                  index={index}
                  count={draft.length}
                  saved={saved.find((s) => s.id === rule.id) ?? null}
                  members={members}
                  busy={busy}
                  onChange={(next) => onDraft(draft.map((r, i) => (i === index ? next : r)))}
                  onMove={(step) => onDraft(moveRule(draft, index, step))}
                  onRemove={() => onDraft(draft.filter((_, i) => i !== index))}
                />
              ))}
            </ul>
          )}
          <div className="flex flex-wrap items-center gap-2 border-t border-border/60 px-4 py-3">
            <Button
              variant="secondary"
              size="sm"
              disabled={busy || draft.length >= RULES_MAX}
              onClick={() => onDraft([...draft, newRule(memberEmails)])}
            >
              Add a rule
            </Button>
            <Button size="sm" disabled={busy || !changed || problem !== null} onClick={onSave}>
              {busy ? "Saving…" : "Save rules"}
            </Button>
            {changed && problem && <span className="text-xs text-destructive">{problem}</span>}
            {!changed && done && (
              <span className="text-xs text-muted-foreground" role="status">
                {done}
              </span>
            )}
          </div>
        </>
      )}
    </Card>
  );
}

export default function LeadAssignCard() {
  const { pipelines } = useLeadPipelines(true);
  const owners = useOwners(true);
  const members = (owners ?? []).filter((o) => o.member);
  const [list, setList] = useState("");
  const pipelineId = list || null;
  const key = `${LEAD_ASSIGN_KEY}:${list || "default"}`;
  const read = useCachedResource<AssignRules>(key, () => readRules(pipelineId));
  const saved = read.data?.rules ?? null;
  // Null until the admin edits, so the draft is the saved list with no effect.
  const [edits, setEdits] = useState<DraftRule[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const draft = edits ?? (saved ? draftOf(saved) : []);

  const lists = [
    { value: "", label: DEFAULT_LEAD_LIST_LABEL },
    ...(pipelines ?? []).map((p) => ({ value: p.id, label: p.name })),
  ];

  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <LeadAssignView
        lists={lists}
        list={list}
        onList={(value) => {
          setList(value);
          setEdits(null);
          setError(null);
          setDone(null);
        }}
        saved={saved}
        draft={draft}
        members={members}
        busy={busy}
        error={error ?? read.error}
        done={done}
        onRetry={read.refresh}
        onDraft={(next) => {
          setEdits(next);
          setDone(null);
        }}
        onSave={async () => {
          setBusy(true);
          setError(null);
          try {
            put(key, await saveRules(pipelineId, draft));
            setEdits(null);
            setDone("Saved. New leads follow these rules.");
          } catch (exc) {
            setError(failureWords(exc, TRY_AGAIN));
          } finally {
            setBusy(false);
          }
        }}
      />
    </div>
  );
}
