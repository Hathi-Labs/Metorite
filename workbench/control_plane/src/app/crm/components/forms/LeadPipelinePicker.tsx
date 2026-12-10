"use client";

/**
 * The lead pipeline of a form (task 5892). It shows when the form makes Leads.
 * "No pipeline" is a choice, and it saves `lead_pipeline_id: null`. An org with
 * no lead pipeline sees one muted line and a link to the CRM settings, where
 * pipelines are made. The route answers 409 `form_live` to a move once the form is live or has
 * answers, so the picker is off then, with the reason.
 */

import SelectButton from "@/components/ui/SelectButton";
import type { DealPipeline } from "../../lib/types";

export const NO_PIPELINE = "No pipeline";
export const NO_LEAD_PIPELINES = "Your company has no lead pipeline yet.";
export const PLACE_LOCKED = "This form is live or has answers, so you cannot change where answers go. Make a new form to send them somewhere else.";

export default function LeadPipelinePicker({
  id,
  pipelines,
  value,
  locked,
  onChange,
}: {
  id: string;
  pipelines: DealPipeline[];
  value: string | null;
  locked: boolean;
  onChange: (value: string | null) => void;
}) {
  if (pipelines.length === 0) {
    return (
      <p className="text-xs text-muted-foreground">
        {NO_LEAD_PIPELINES}{" "}
        <a href="/crm?tab=settings&section=lead-statuses" target="_blank" rel="noopener noreferrer" className="font-medium text-primary hover:underline">
          Make one in the CRM settings
        </a>
      </p>
    );
  }
  const sorted = [...pipelines].sort((a, b) => a.position - b.position);
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-xs font-medium text-foreground">
        Lead pipeline
      </label>
      <SelectButton
        id={id}
        label="Lead pipeline"
        value={value ?? ""}
        options={[{ value: "", label: NO_PIPELINE }, ...sorted.map((p) => ({ value: p.id, label: p.name }))]}
        onChange={(v) => onChange(v || null)}
        disabled={locked}
        widthClass="w-full sm:w-72"
      />
    </div>
  );
}
