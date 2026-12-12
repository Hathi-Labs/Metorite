"use client";

/**
 * "Where do submissions go?" (WF-2c, task 5896): a Lead, a Deal, or a module that the company made.
 *
 * A company with no module sees the two buttons of before. With a module, the place is one list, so twenty
 * modules fit in a narrow pane and on a phone. A form whose module is gone says so, and the member picks
 * another place here. A closed form takes no answers, so the picker is off then (WF-2a).
 *
 * WF-2d (task 5897): the list ends with "New module" for a CRM admin whose company may make one.
 */

import Tabs from "@/components/Tabs";
import SelectButton, { type SelectOption } from "@/components/ui/SelectButton";
import { GONE_PLACE, isModuleTarget } from "../../lib/forms/editorState";
import type { FormTargetDef } from "../../lib/forms/types";
import { PLACE_LOCKED } from "./LeadPipelinePicker";

export const PLACE_LABEL = "Send each answer to";
export const CRM_GROUP = "CRM";
export const MODULES_GROUP = "Your modules";
/** The last row of the list. It is an act and not a place, so the form keeps its place until the module is made. */
export const NEW_MODULE = "new-module";
export const NEW_MODULE_LABEL = "New module";

/** The list: Lead, Deal and each module. A form whose module is gone keeps a row for it, so the list never lies. */
export function placeOptions(targets: readonly FormTargetDef[], target: string, canMake = false): SelectOption[] {
  const has = (id: string) => targets.some((t) => t.target_id === id);
  const options: SelectOption[] = [
    { value: "lead", label: "Lead", group: CRM_GROUP },
    ...(has("deal") ? [{ value: "deal", label: "Deal", group: CRM_GROUP }] : []),
    ...targets.filter((t) => isModuleTarget(t.target_id)).map((t) => ({ value: t.target_id, label: t.label, group: MODULES_GROUP })),
  ];
  if (isModuleTarget(target) && !has(target)) options.push({ value: target, label: GONE_PLACE, group: MODULES_GROUP });
  if (canMake) options.push({ value: NEW_MODULE, label: NEW_MODULE_LABEL, icon: "Plus", group: MODULES_GROUP });
  return options;
}

export default function PlacePicker({
  id,
  target,
  targets,
  locked,
  onPick,
  onNew,
}: {
  id: string;
  target: string;
  targets: readonly FormTargetDef[];
  locked: boolean;
  onPick: (target: string) => void;
  /** Open the "New module" dialog. Absent: the list has no such row. */
  onNew?: () => void;
}) {
  const dealTargetDef = targets.some((t) => t.target_id === "deal");
  const asList = !!onNew || isModuleTarget(target) || targets.some((t) => isModuleTarget(t.target_id));
  const pick = (next: string) => {
    if (next === NEW_MODULE) {
      if (!locked) onNew?.();
      return;
    }
    if (locked || next === target || (next === "deal" && !dealTargetDef)) return;
    onPick(next);
  };
  return (
    <>
      {asList ? (
        <div className="space-y-1">
          <label htmlFor={id} className="block text-xs font-medium text-foreground">
            {PLACE_LABEL}
          </label>
          <SelectButton id={id} label={PLACE_LABEL} value={target} options={placeOptions(targets, target, !!onNew)} onChange={pick} disabled={locked} containFocus={!!onNew} widthClass="w-full @md:w-72" />
        </div>
      ) : (
        <Tabs
          tabs={[
            { id: "lead", label: "Lead", disabled: locked },
            { id: "deal", label: "Deal", disabled: !dealTargetDef || locked },
          ]}
          activeTab={target}
          onTabChange={pick}
          variant="segmented"
          chrome="inline"
        />
      )}
      {!dealTargetDef ? <p className="text-xs text-muted-foreground">Deals are not available for forms yet.</p> : null}
      {locked ? <p className="text-xs text-muted-foreground">{PLACE_LOCKED}</p> : null}
    </>
  );
}
