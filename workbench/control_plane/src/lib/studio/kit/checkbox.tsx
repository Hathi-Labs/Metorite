/**
 * Checkbox: the app's checkbox, which also takes `onCheckedChange(checked)`, the shadcn shape that Mira writes and
 * that the kit Switch takes (task 6673). Round 5 of the Studio build eval: a screen passed `onCheckedChange` to the
 * app's checkbox, which reads only `onChange`, so no checklist box could be ticked.
 *
 * `Checkbox` is one of main's kit names, so this file is in the class closure of main's sheet (`buildMainFrameCss`).
 * It imports the app's checkbox and nothing else, so main's sheet gains no class (review of PR 4897).
 *
 *     <Checkbox checked={done} onCheckedChange={setDone} aria-label="Done" />
 *     <Checkbox checked={all || (some && "indeterminate")} onCheckedChange={(v) => toggleAll(v === true)} />
 */
import type { ChangeEvent, ReactElement } from "react";

import AppCheckbox from "@/components/ui/Checkbox";
import type { CheckboxProps as AppCheckboxProps } from "@/components/ui/Checkbox";

export type KitCheckboxProps = Omit<AppCheckboxProps, "checked"> & {
  /** On, off, or the dash of a parent box (shadcn's "indeterminate"). */
  checked?: boolean | "indeterminate";
  /** The new checked value. `onChange` still works, and both run when both are given. */
  onCheckedChange?: (checked: boolean) => void;
};

export function Checkbox({ checked, indeterminate, onCheckedChange, onChange, ...rest }: KitCheckboxProps): ReactElement {
  const dash = checked === "indeterminate";
  const handle = onChange || onCheckedChange
    ? (e: ChangeEvent<HTMLInputElement>) => { onChange?.(e); onCheckedChange?.(e.currentTarget.checked); }
    : undefined;
  // A click on the dash ticks the box (the browser sets checked), so the handler reports true, as Radix does.
  return (
    <AppCheckbox {...rest} checked={dash ? false : checked} indeterminate={dash || indeterminate} onChange={handle} />
  );
}

export default Checkbox;
