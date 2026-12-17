"use client";

/**
 * The date of the bar as a button (CAL-UX-2). A press opens a small month to
 * jump to a day. A dot marks a day that has something in it.
 *
 * Fence: `DateMenu.test.tsx`.
 */
import { useEffect, useState } from "react";

import Icon from "@/components/Icon";
import AnchoredPanel from "@/components/ui/AnchoredPanel";
import { dayKeyOf, monthCells } from "../lib/calendarBar";

const WEEKDAYS = ["M", "T", "W", "T", "F", "S", "S"];

export function MiniMonth({
  month,
  selected,
  marked,
  onPick,
  onStep,
}: {
  month: Date;
  selected: Date;
  marked: ReadonlySet<string>;
  onPick: (d: Date) => void;
  onStep: (dir: 1 | -1) => void;
}) {
  const today = dayKeyOf(new Date());
  const sel = dayKeyOf(selected);
  return (
    <div className="w-64 p-2" role="dialog" aria-label="Pick a day">
      <div className="mb-1 flex items-center justify-between">
        <button type="button" aria-label="Earlier month" onClick={() => onStep(-1)} className="rounded-md p-1 text-muted-foreground hover:bg-secondary">
          <Icon name="ChevronLeft" className="h-3.5 w-3.5" />
        </button>
        <b className="text-xs">{month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</b>
        <button type="button" aria-label="Later month" onClick={() => onStep(1)} className="rounded-md p-1 text-muted-foreground hover:bg-secondary">
          <Icon name="ChevronRight" className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="grid grid-cols-7 gap-0.5 text-center text-xs">
        {WEEKDAYS.map((w, i) => (
          <span key={i} className="py-1 text-muted-foreground">{w}</span>
        ))}
        {monthCells(month).map((c) => (
          <button
            key={c.key}
            type="button"
            aria-label={c.date.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}
            aria-current={c.key === today ? "date" : undefined}
            aria-pressed={c.key === sel}
            onClick={() => onPick(c.date)}
            className={[
              "tech-transition relative rounded-md py-1.5",
              c.key === sel ? "bg-primary text-primary-foreground" : c.inMonth ? "text-foreground hover:bg-secondary" : "text-muted-foreground/50 hover:bg-secondary",
              c.key === today && c.key !== sel ? "font-semibold text-primary" : "",
            ].join(" ")}
          >
            {c.date.getDate()}
            {marked.has(c.key) && <span data-has-events className="absolute bottom-0.5 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-current" />}
          </button>
        ))}
      </div>
    </div>
  );
}

export function DateMenu({
  title,
  anchor,
  marked,
  onPick,
}: {
  title: string;
  anchor: Date;
  marked: ReadonlySet<string>;
  onPick: (d: Date) => void;
}) {
  const [open, setOpen] = useState(false);
  const [month, setMonth] = useState(anchor);
  const [btn, setBtn] = useState<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      const el = e.target as HTMLElement | null;
      if (btn?.contains(el) || el?.closest("[role=dialog]")) return;
      setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        btn?.focus();
      }
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open, btn]);
  return (
    <>
      <button
        ref={setBtn}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => {
          setMonth(anchor);
          setOpen((v) => !v);
        }}
        className="tech-transition inline-flex items-center gap-1 whitespace-nowrap rounded-md px-2 py-1 text-xs font-medium text-foreground hover:bg-secondary"
      >
        {title}
        <Icon name="ChevronDown" className="h-3 w-3" />
      </button>
      <AnchoredPanel anchor={btn} open={open}>
        <MiniMonth
          month={month}
          selected={anchor}
          marked={marked}
          onStep={(d) => setMonth((m) => new Date(m.getFullYear(), m.getMonth() + d, 1))}
          onPick={(d) => {
            setOpen(false);
            onPick(d);
          }}
        />
      </AnchoredPanel>
    </>
  );
}
