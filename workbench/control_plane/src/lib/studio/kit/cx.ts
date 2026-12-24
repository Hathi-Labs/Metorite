/**
 * Small helpers that the parts of the studio kit share (STU-CF-R1, task 5547).
 *
 * The kit gives a custom screen the names and props of shadcn/ui, so an AI model writes good UI
 * the first time. Each part draws with the own parts and tokens of the app, so it follows the
 * colour mode, the density and the accent. A part reads no network and no router, and it
 * draws only inside the document of the frame. `frameBuild.ts` refuses a part that does.
 */
import { Children, cloneElement, isValidElement, useState } from "react";
import type { HTMLAttributes, ReactElement, ReactNode } from "react";

/** The props of a plain block part. */
export type KitDivProps = HTMLAttributes<HTMLDivElement>;

/** Join class names. A false value drops out. */
export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

/** The text of a node, as a screen reader hears it. */
export function textOf(node: ReactNode): string {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement(node)) return textOf((node.props as { children?: ReactNode }).children);
  return "";
}

/** Each element of `children` at any depth, through fragments and plain wrappers, in order. */
export function flatten(children: ReactNode): ReactElement[] {
  const out: ReactElement[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement(child)) return;
    out.push(child);
    const inner = (child.props as { children?: ReactNode }).children;
    if (inner != null) out.push(...flatten(inner));
  });
  return out;
}

/** A state that the caller may own: `value` set means controlled, `defaultValue` seeds the rest. */
export function useControllable<T>(
  value: T | undefined,
  defaultValue: T,
  onChange?: (next: T) => void,
): [T, (next: T) => void] {
  const [own, setOwn] = useState<T>(defaultValue);
  const current = value === undefined ? own : value;
  return [
    current,
    (next: T) => {
      if (value === undefined) setOwn(next);
      onChange?.(next);
    },
  ];
}

type Handler = (...args: never[]) => void;

/**
 * The `asChild` of shadcn: the part gives its props to the one child instead of drawing an
 * element of its own. A handler of the child runs first, and then the handler of the part.
 */
export function mergeInto(child: ReactElement, props: Record<string, unknown>): ReactElement {
  const own = child.props as Record<string, unknown>;
  const merged: Record<string, unknown> = { ...props, ...own };
  for (const key of Object.keys(props)) {
    const mine = props[key];
    const theirs = own[key];
    if (/^on[A-Z]/.test(key) && typeof mine === "function" && typeof theirs === "function") {
      merged[key] = (...args: never[]) => {
        (theirs as Handler)(...args);
        (mine as Handler)(...args);
      };
    }
  }
  return cloneElement(child, merged);
}
