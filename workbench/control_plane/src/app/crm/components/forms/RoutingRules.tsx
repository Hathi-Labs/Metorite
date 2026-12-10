"use client";

/**
 * Where the answers of a form go (CRM-FORMS WF-2b, task 5895): one place, or a
 * place that depends on the answer to a dropdown question. Each choice has one
 * row with its pipeline, its stage and its owner. "Anything else" is the place
 * of the form, so the caller passes those pickers as `children`, and they show
 * in both modes. The rules are in `lib/forms/routing.ts`.
 */

import { useId, useState } from "react";

import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { openStages, type FormModel } from "../../lib/forms/editorState";
import {
  ANYTHING_ELSE,
  pipelinesFor,
  ruleRows,
  rulesOn,
  setRule,
  spotIn,
  startRules,
  switchQuestion,
  switchQuestions,
  type RoutingIssue,
} from "../../lib/forms/routing";
import type { FormsLists, Routing, RoutingRule } from "../../lib/forms/types";

export const NO_DROPDOWN = "A dropdown question picks the pipeline, and this form has none yet.";
export const ADD_DROPDOWN = "Add a dropdown question";
export const NO_PIPELINE_YET = "Your company has no lead pipeline yet, so there is nothing to pick from.";
export const OWNER_OF_FORM = "Owner of the form";
const SAME = `Same as "${ANYTHING_ELSE}"`;
const LABEL = "block text-xs font-medium text-foreground";

/** One line for a company with one pipeline. With no lead pipeline, the picker says so. */
export function OnePipeline({ target, lists }: { target: string; lists: FormsLists }) {
  const all = pipelinesFor(target, lists);
  if (all.length !== 1) return null;
  const deal = target === "deal";
  return (
    <p className="text-xs text-muted-foreground">
      Your company has one {deal ? "deal" : "lead"} pipeline.{" "}
      <a
        href={`/crm?tab=settings&section=${deal ? "stages" : "lead-statuses"}`}
        target="_blank"
        rel="noopener noreferrer"
        className="font-medium text-primary hover:underline"
      >
        Make another in the CRM settings
      </a>
    </p>
  );
}

function Rule({
  choice,
  rule,
  gone,
  target,
  lists,
  locked,
  issues,
  onChange,
}: {
  choice: string;
  rule: RoutingRule | null;
  gone: boolean;
  target: string;
  lists: FormsLists;
  locked: boolean;
  issues: string[];
  onChange: (patch: Partial<RoutingRule> | null) => void;
}) {
  const uid = useId();
  const pipelines = pipelinesFor(target, lists);
  const stages = openStages(pipelines.find((p) => p.id === rule?.pipeline_id));
  return (
    <li className="space-y-2 rounded-lg border border-border bg-background p-3" data-forms-rule={choice}>
      <p className="break-words text-sm text-foreground">
        If the answer is <span className="font-medium">{`"${choice}"`}</span>
      </p>
      {gone ? null : (
        <div className="grid gap-2 sm:grid-cols-2">
          <div className="space-y-1">
            <label htmlFor={`${uid}-pipe`} className={LABEL}>Pipeline</label>
            <SelectButton
              id={`${uid}-pipe`}
              label={`Pipeline for "${choice}"`}
              value={rule?.pipeline_id ?? ""}
              defaultValue=""
              options={[{ value: "", label: SAME }, ...pipelines.map((p) => ({ value: p.id, label: p.name }))]}
              onChange={(v) => onChange(v ? spotIn(v, target, lists) : null)}
              prompt="Pick a pipeline"
              disabled={locked}
              widthClass="w-full"
            />
          </div>
          {rule && target === "deal" ? (
            <div className="space-y-1">
              <label htmlFor={`${uid}-stage`} className={LABEL}>Stage</label>
              <SelectButton
                id={`${uid}-stage`}
                label={`Stage for "${choice}"`}
                value={rule.stage_id ?? ""}
                options={stages.map((s) => ({ value: s.id, label: s.name }))}
                onChange={(stage_id) => onChange({ stage_id })}
                prompt="Pick a stage"
                disabled={locked}
                widthClass="w-full"
              />
            </div>
          ) : null}
          {rule ? (
            <div className="space-y-1">
              <label htmlFor={`${uid}-owner`} className={LABEL}>Owner</label>
              <SelectButton
                id={`${uid}-owner`}
                label={`Owner for "${choice}"`}
                value={rule.owner_rule?.email ?? ""}
                defaultValue=""
                options={[
                  { value: "", label: OWNER_OF_FORM },
                  ...lists.owners.map((o) => ({ value: o.email, label: o.name ?? o.email, keywords: o.email })),
                ]}
                onChange={(email) => onChange({ owner_rule: email ? { kind: "member", email } : null })}
                prompt="Pick an owner"
                filterAbove={8}
                disabled={locked}
                widthClass="w-full"
              />
            </div>
          ) : null}
        </div>
      )}
      {issues.map((m) => (
        <p key={m} className="text-xs text-destructive" role="alert">
          {m}
        </p>
      ))}
      {gone ? (
        <Button variant="secondary" size="sm" icon="Trash2" disabled={locked} onClick={() => onChange(null)}>
          Remove this rule
        </Button>
      ) : null}
    </li>
  );
}

export default function RoutingRules({
  model,
  lists,
  locked,
  issues,
  onStart,
  onChange,
  onAddQuestion,
  children,
}: {
  model: FormModel;
  lists: FormsLists;
  /** A closed form. */
  locked: boolean;
  /** `routingIssues`. They show at once, because a change of the choices makes one. */
  issues: RoutingIssue[];
  /** Turn the rules on. */
  onStart: (model: FormModel) => void;
  /** New rules, or null for one place. */
  onChange: (routing: Routing | null) => void;
  onAddQuestion: () => void;
  /** The pickers of the form's own place. */
  children: React.ReactNode;
}) {
  const uid = useId();
  // "Depends on an answer" with no dropdown question to start from.
  const [wants, setWants] = useState(false);
  const routing = model.routing ?? null;
  const questions = switchQuestions(model.fields);
  const nothing = pipelinesFor(model.target, lists).length === 0;
  const ready = questions.length > 0 && !nothing;
  const depends = routing !== null || wants;
  const pick = (depend: boolean) => {
    if (locked || depend === depends) return;
    setWants(depend);
    if (!depend) onChange(null);
    else if (ready) onStart(startRules(model, lists));
  };
  return (
    <div className="space-y-3" data-forms-routing="">
      <Tabs
        tabs={[
          { id: "one", label: "One place", disabled: locked },
          { id: "depends", label: "Depends on an answer", disabled: locked },
        ]}
        activeTab={depends ? "depends" : "one"}
        onTabChange={(id) => pick(id === "depends")}
        variant="segmented"
        chrome="inline"
      />
      {depends && !routing && !ready ? (
        nothing ? (
          <p className="text-xs text-muted-foreground">{NO_PIPELINE_YET}</p>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs text-muted-foreground">{NO_DROPDOWN}</p>
            <Button variant="secondary" size="sm" icon="Plus" disabled={locked} onClick={onAddQuestion}>
              {ADD_DROPDOWN}
            </Button>
          </div>
        )
      ) : null}
      {depends && (routing || ready) ? (
        <div className="space-y-1">
          <label htmlFor={`${uid}-question`} className={LABEL}>Use the answer to</label>
          <SelectButton
            id={`${uid}-question`}
            label="Use the answer to"
            value={switchQuestion(model)?.key ?? ""}
            options={questions.map((f) => ({ value: f.key, label: f.label.trim() || "A question with no label" }))}
            onChange={(key) => onChange(rulesOn(model, key, lists) ?? routing)}
            prompt="Pick a question"
            disabled={locked || !ready}
            widthClass="w-full sm:w-72"
          />
          <p className="text-xs text-muted-foreground">You write its choices under Fields.</p>
        </div>
      ) : null}
      {routing ? (
        <>
          {issues.filter((i) => i.choice === undefined).map((i) => (
            <p key={i.message} className="text-xs text-destructive" role="alert">
              {i.message}
            </p>
          ))}
          <ul className="space-y-2">
            {ruleRows(model).map((row) => (
              <Rule
                key={row.choice}
                {...row}
                target={model.target}
                lists={lists}
                locked={locked}
                issues={issues.filter((i) => i.choice === row.choice).map((i) => i.message)}
                onChange={(patch) => onChange(setRule(routing, row.choice, patch))}
              />
            ))}
          </ul>
        </>
      ) : null}
      {routing ? (
        <div className="space-y-2 rounded-lg border border-border bg-background p-3" data-forms-rule-else="">
          <p className="text-sm font-medium text-foreground">{ANYTHING_ELSE}</p>
          {children}
        </div>
      ) : (
        children
      )}
      <OnePipeline target={model.target} lists={lists} />
    </div>
  );
}
