"use client";

/**
 * The ONE line of notices above the Calendar grid (CAL-UX-3). It shows the
 * most important notice with its one button, and "N more" opens the rest in a
 * small panel. The line has a fixed height, so a notice that changes does not
 * move the grid. When the last notice goes away while the pointer is on the
 * line, the line stays blank until the pointer leaves, so the grid does not
 * slide under the pointer.
 *
 * Fence: `NoticeLine.test.tsx`.
 */
import { useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import AnchoredPanel from "@/components/ui/AnchoredPanel";

import { moreWords, splitNotices, type Notice } from "../lib/notices";

/** The height of the line, in the tokens of the app. Fixed, so the grid stays still. */
export const NOTICE_LINE_HEIGHT = "h-[5.25rem] md:h-10";

function Words({ n }: { n: Notice }) {
  return (
    <>
      {n.text}
      {n.strong && <strong className="font-semibold">{n.strong}</strong>}
      {n.rest}
    </>
  );
}

export function NoticeLine({ notices }: { notices: readonly Notice[] }) {
  const { first, more } = splitNotices(notices);
  const [open, setOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const inside = useRef(false);
  const [held, setHeld] = useState(false);

  // The last notice went while the pointer was on the line: keep the blank line.
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect -- the hold follows the notices and the pointer */
    if (!first && inside.current) setHeld(true);
    if (first) setHeld(false);
    if (more.length === 0) setOpen(false);
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [first, more.length]);

  // The panel closes on a press outside it, and on Escape.
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => {
      const t = e.target as Element | null;
      if (t?.closest?.("[data-notice-panel]") || anchor?.contains(t)) return;
      setOpen(false);
    };
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", key);
    };
  }, [open, anchor]);

  if (!first && !held) return null;
  return (
    <div
      ref={setAnchor}
      role="region"
      aria-label="Notices"
      onPointerEnter={() => (inside.current = true)}
      onPointerLeave={() => {
        inside.current = false;
        setHeld(false);
      }}
      className={`flex ${NOTICE_LINE_HEIGHT} shrink-0 flex-wrap content-center items-center gap-x-3 gap-y-1 border-b md:flex-nowrap border-border px-4 text-xs ${first ? "bg-warning/5" : ""}`}
    >
      {first && (
        <>
          <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-warning" />
          <span className="line-clamp-2 min-w-0 flex-1 basis-[calc(100%-1.25rem)] text-foreground md:block md:basis-0 md:truncate" title={`${first.text}${first.strong ?? ""}${first.rest ?? ""}`}>
            <Words n={first} />
          </span>
          {first.secondary && (
            <Button variant="text" size="sm" onClick={first.secondary.onClick} className="shrink-0">
              {first.secondary.label}
            </Button>
          )}
          {first.action && (
            <Button variant="secondary" size="sm" onClick={first.action.onClick} className="shrink-0 whitespace-nowrap">
              {first.action.label}
            </Button>
          )}
          {more.length > 0 && (
            <Button
              variant="text"
              size="sm"
              aria-haspopup="dialog"
              aria-expanded={open}
              onClick={() => setOpen((v) => !v)}
              className="shrink-0 whitespace-nowrap"
            >
              {moreWords(more.length)}
            </Button>
          )}
        </>
      )}
      <AnchoredPanel
        anchor={anchor}
        open={open && more.length > 0}
        align="end"
        maxHeight={320}
        className="w-[26rem] max-w-[calc(100vw-1.5rem)] p-2"
        panelProps={{ role: "dialog", "aria-label": "More notices", "data-notice-panel": "" }}
      >
        <ul className="flex flex-col gap-1">
          {more.map((n) => (
            <li key={`${n.id}-${n.text}`} className="flex items-center gap-2 rounded-md px-2 py-1.5 text-xs text-foreground">
              <span className="min-w-0 flex-1">
                <Words n={n} />
              </span>
              {n.secondary && (
                <Button variant="text" size="sm" onClick={n.secondary.onClick} className="shrink-0">
                  {n.secondary.label}
                </Button>
              )}
              {n.action && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setOpen(false);
                    n.action?.onClick();
                  }}
                  className="shrink-0 whitespace-nowrap"
                >
                  {n.action.label}
                </Button>
              )}
            </li>
          ))}
        </ul>
      </AnchoredPanel>
    </div>
  );
}
