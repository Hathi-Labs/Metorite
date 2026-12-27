"use client";

/**
 * Many lines in a capture box (WS-64 PF-3b, `one_projects_app.md` §9f.6 item 9).
 *
 * A paste of several lines makes one row for each. Each row holds its words and
 * its own capture line, so each one says where it goes. One Enter files them
 * all, and the one toast has the one Undo. A row is a `useCaptureLine`, so a
 * row and a box can never differ.
 *
 * The first 20 lines show. The others wait, and they come after the first ones
 * are in.
 */
import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type RefObject } from "react";

import type { PanelLayer } from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

import { type CaptureLineState, MAX_LINES } from "../lib/captureLine";
import { useCaptureLine } from "../lib/useCaptureLine";
import { type FileResult, useTaskStore } from "../lib/taskStore";
import { CaptureLine } from "./CaptureLine";

interface Row {
  key: number;
  text: string;
}

function CaptureRow({ row, n, layer, first, busy, onLine, onText, onRemove, onKey }: {
  row: Row;
  n: number;
  layer?: PanelLayer;
  first: boolean;
  busy: boolean;
  onLine: (key: number, line: CaptureLineState | null) => void;
  onText: (key: number, text: string) => void;
  onRemove: (key: number) => void;
  onKey: (e: KeyboardEvent<HTMLInputElement>, n: number) => void;
}) {
  const { key, text } = row;
  const goes = useCaptureLine({ text, setText: (next) => onText(key, next) });
  const { line } = goes;
  useEffect(() => {
    onLine(key, line);
  });
  useEffect(() => () => onLine(key, null), [key, onLine]);
  const box = useRef<HTMLDivElement>(null);
  return (
    <div role="group" aria-label={`Task ${n}`} className="flex flex-col gap-0.5 py-1.5" data-testid="capture-row">
      <div className="flex items-center gap-1">
        <div ref={box} className="min-w-0 flex-1">
          <Input
            inputSize="md"
            className="w-full max-sm:min-h-11"
            autoFocus={first}
            value={text}
            disabled={busy}
            aria-label={`Task ${n}`}
            data-capture-row={n}
            onChange={(e) => onText(key, e.target.value)}
            onKeyDown={(e) => {
              if (goes.onTab(e)) return;
              onKey(e, n);
            }}
          />
        </div>
        <Button type="button" variant="ghost" size="icon" icon="X" className="max-sm:min-h-11 max-sm:min-w-11" aria-label={`Leave out task ${n}`} disabled={busy} onClick={() => onRemove(key)} />
      </div>
      {goes.show ? (
        <CaptureLine control={goes} layer={layer} hint={false} onDone={() => box.current?.querySelector("input")?.focus()} />
      ) : null}
    </div>
  );
}

/** The lines that are not in yet, and whether a save runs, for a host that can take the rows away. */
export interface RowsNow {
  lines: string[];
  busy: boolean;
}

export function CaptureRows({ lines, nowRef, layer, onClose, onFiled, className = "" }: {
  /** The lines of the paste, from `linesOf`. Read once. */
  lines: readonly string[];
  /** Kept up to date here, and read by the host. */
  nowRef?: RefObject<RowsNow>;
  /** `top` inside Quick Capture, which paints over a popover. */
  layer?: PanelLayer;
  /** The rows are gone: put the caret back in the box. */
  onClose: () => void;
  /** *n* tasks are saved. The filing has its own toast, and "kept" has none. */
  onFiled?: (n: number, how: FileResult) => void;
  className?: string;
}) {
  const [rows, setRows] = useState<Row[]>(() => lines.slice(0, MAX_LINES).map((text, key) => ({ key, text })));
  const [later, setLater] = useState<readonly string[]>(() => lines.slice(MAX_LINES));
  const [busy, setBusy] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const known = useRef(new Map<number, CaptureLineState>());
  const onLine = useCallback((key: number, line: CaptureLineState | null) => {
    if (line) known.current.set(key, line);
    else known.current.delete(key);
  }, []);

  useEffect(() => {
    if (!nowRef) return;
    nowRef.current = { lines: [...rows.map((r) => r.text), ...later].filter((t) => t.trim()), busy };
    return () => {
      nowRef.current = { lines: [], busy: false };
    };
  }, [nowRef, rows, later, busy]);

  /** Show the next lines of the paste, or close. */
  const next = () => {
    if (!later.length) return onClose();
    const from = (rows.at(-1)?.key ?? 0) + 1;
    setRows(later.slice(0, MAX_LINES).map((text, i) => ({ key: from + i, text })));
    setLater(later.slice(MAX_LINES));
  };
  const count = rows.filter((r) => r.text.trim()).length;
  const file = async () => {
    if (busy || !count) return;
    const wanted = rows.flatMap((r) => known.current.get(r.key) ?? []).filter((l) => l.title);
    if (!wanted.length) return;
    setBusy(true);
    const how = await useTaskStore.getState().fileMany(wanted);
    setBusy(false);
    // Nothing is saved, and the failure toast says so. The rows keep the words.
    if (how === "failed") return;
    onFiled?.(wanted.length, how);
    next();
  };
  const remove = (key: number) => {
    if (rows.length === 1) return next();
    setRows((all) => all.filter((r) => r.key !== key));
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>, n: number) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void file();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const to = n + (e.key === "ArrowDown" ? 1 : -1);
      list.current?.querySelector<HTMLInputElement>(`[data-capture-row="${to}"]`)?.focus();
    }
  };
  return (
    <div className={`flex flex-col gap-1.5 ${className}`} data-testid="capture-rows">
      <div ref={list} className="max-h-[50vh] divide-y divide-border overflow-y-auto">
        {rows.map((row, i) => (
          <CaptureRow
            key={row.key}
            row={row}
            n={i + 1}
            layer={layer}
            first={i === 0}
            busy={busy}
            onLine={onLine}
            onText={(key, text) => setRows((all) => all.map((r) => (r.key === key ? { ...r, text } : r)))}
            onRemove={remove}
            onKey={onKey}
          />
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" icon="CornerDownLeft" className="max-sm:min-h-11" disabled={busy || !count} onClick={() => void file()}>
          {busy ? "Adding…" : `Add ${count} ${count === 1 ? "task" : "tasks"}`}
        </Button>
        <Button type="button" variant="ghost" size="sm" className="max-sm:min-h-11" disabled={busy} onClick={onClose}>
          Cancel
        </Button>
        {later.length ? (
          <span className="text-xs text-muted-foreground">
            {later.length} more {later.length === 1 ? "line comes" : "lines come"} after these.
          </span>
        ) : null}
      </div>
    </div>
  );
}
