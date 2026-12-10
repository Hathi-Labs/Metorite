/**
 * Select, with the parts of shadcn/ui (STU-CF-R1), on `SelectButton` of the app: a button and a
 * list that draws in the document of the frame. The parts name the options. `Select` reads them
 * and draws the one control.
 *
 *     <Select value={v} onValueChange={setV}>
 *       <SelectTrigger className="w-48"><SelectValue placeholder="Pick a stage" /></SelectTrigger>
 *       <SelectContent>
 *         <SelectItem value="open">Open</SelectItem>
 *         <SelectItem value="won">Won</SelectItem>
 *       </SelectContent>
 *     </Select>
 */
import { Children, isValidElement } from "react";
import type { ReactElement, ReactNode } from "react";

import { splitWidth } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import type { SelectOption } from "@/components/ui/SelectButton";

import { flatten, textOf, useControllable } from "./cx";

export interface SelectProps {
  value?: string;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  disabled?: boolean;
  children?: ReactNode;
}

export interface SelectTriggerProps {
  className?: string;
  "aria-label"?: string;
  children?: ReactNode;
}

export interface SelectValueProps {
  /** The words when nothing is picked. */
  placeholder?: string;
}

export interface SelectContentProps {
  children?: ReactNode;
}

export interface SelectItemProps {
  value: string;
  disabled?: boolean;
  children?: ReactNode;
}

export interface SelectGroupProps {
  children?: ReactNode;
}

export interface SelectLabelProps {
  children?: ReactNode;
}

// The parts only name things. `Select` reads their props, so they draw nothing themselves.
export function SelectTrigger(props: SelectTriggerProps): ReactElement {
  return <>{props.children}</>;
}

export function SelectValue(props: SelectValueProps): ReactElement {
  return <>{props.placeholder}</>;
}

export function SelectContent(props: SelectContentProps): ReactElement {
  return <>{props.children}</>;
}

export function SelectItem(props: SelectItemProps): ReactElement {
  return <>{props.children}</>;
}

export function SelectGroup(props: SelectGroupProps): ReactElement {
  return <>{props.children}</>;
}

export function SelectLabel(props: SelectLabelProps): ReactElement {
  return <>{props.children}</>;
}

/** The options that a tree of Select parts names, in order. A SelectGroup with a SelectLabel makes a heading. */
export function collectOptions(children: ReactNode, heading?: string): SelectOption[] {
  const out: SelectOption[] = [];
  Children.forEach(children, (el) => {
    if (!isValidElement(el)) return;
    const props = el.props as { children?: ReactNode; value?: string; disabled?: boolean };
    if (el.type === SelectItem) {
      const value = String(props.value ?? "");
      out.push({ value, label: textOf(props.children) || value, disabled: props.disabled, group: heading });
    } else if (el.type === SelectGroup) {
      const label = flatten(props.children).find((x) => x.type === SelectLabel);
      out.push(...collectOptions(props.children, label ? textOf(label) : heading));
    } else if (props.children != null) {
      out.push(...collectOptions(props.children, heading));
    }
  });
  return out;
}

export function Select({ value, defaultValue = "", onValueChange, disabled, children }: SelectProps): ReactElement {
  const [current, setCurrent] = useControllable<string>(value, defaultValue, onValueChange);
  const all = flatten(children);
  const trigger = all.find((el) => el.type === SelectTrigger);
  const triggerProps = (trigger?.props ?? {}) as SelectTriggerProps;
  const valuePart = flatten(triggerProps.children).find((el) => el.type === SelectValue);
  const placeholder = (valuePart?.props as SelectValueProps | undefined)?.placeholder;
  const content = all.find((el) => el.type === SelectContent);
  const options = collectOptions((content?.props as SelectContentProps | undefined)?.children ?? children);
  const { width, rest } = splitWidth(triggerProps.className ?? "");
  return (
    <SelectButton
      label={triggerProps["aria-label"] ?? placeholder ?? "Select"}
      prompt={placeholder}
      value={current}
      options={options}
      onChange={setCurrent}
      disabled={disabled}
      widthClass={width || "w-full"}
      className={rest}
    />
  );
}
