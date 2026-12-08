/**
 * OverflowTip (STU-CF-R1, task 5554): a text on one line that ends in an ellipsis, with the whole text in a
 * tooltip. The tooltip shows only when the line cuts the text. `DataTable` and the `truncate` cell use it.
 */
import { useRef, useState } from "react";
import type { ReactElement, ReactNode } from "react";

import { cx } from "./cx";
import { kitProps } from "./kitProps";
import type { PartSpec } from "./kitProps";

const OVERFLOW_TIP: PartSpec = {
  known: ["children", "className"],
  aliases: { text: "children", label: "children", content: "children", value: "children" },
  hint: "Use children: <OverflowTip>{text}</OverflowTip>.",
};

/** A text on one line. The whole text shows in a tooltip, and only when the line cuts it. `text` works for the children. */
export function OverflowTip(raw: { children?: ReactNode; className?: string; text?: ReactNode }): ReactElement {
  const { children, className } = kitProps("OverflowTip", raw, OVERFLOW_TIP);
  const el = useRef<HTMLSpanElement | null>(null);
  const [tip, setTip] = useState<string | undefined>(undefined);
  return (
    <span
      ref={el}
      title={tip}
      onPointerEnter={() => {
        const node = el.current;
        setTip(node && node.scrollWidth > node.clientWidth ? (node.textContent ?? undefined) : undefined);
      }}
      className={cx("block max-w-full truncate", className)}
    >
      {children}
    </span>
  );
}
