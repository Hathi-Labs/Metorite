"use client";

/**
 * "Connect your work" (`onboarding.md` §12.4, OB-15a): one row for each surface,
 * in the order of the member's preset. The Get started card opens it under its
 * step, or alone for a link (OB-15b). The rules live in `connectWorkModel.ts`. A row opens the app's own
 * connect page, so this panel holds no connect flow.
 *
 * It reads `GET /api/shell/connect` when it opens, and again when the member
 * comes back to the tab, because a connect page ends in another tab or page. A
 * failed read says so, with a retry. A failed later read keeps the rows.
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { importEnabled } from "@/app/projects/lib/importFlow";
import { revealWithin } from "@/lib/scrollWithin";

import {
  SURFACE_COPY,
  offeredRows,
  parseSurfaces,
  rankSurfaces,
  rowAct,
  stateBadge,
  whoLine,
  type SurfaceRow,
} from "./connectWorkModel";
import { prefersReducedMotion, scrollBehaviorFor, scrollerOf } from "./GuideSpotlight";
import { useShellPrefs } from "./shellPrefs";

const URL = "/api/shell/connect";

async function loadSurfaces(): Promise<SurfaceRow[] | null> {
  try {
    const res = await fetch(URL, { cache: "no-store" });
    return res.ok ? offeredRows(parseSurfaces(await res.json()), importEnabled()) : null;
  } catch {
    return null;
  }
}

/**
 * `asked` counts the links and presses that opened the panel. Each one brings it
 * into view, once. `scrolled` is the last one that did, and the card keeps it
 * when the panel moves. `takeFocus` is true for a press: the heading then takes
 * the focus. A link takes none, because the member may be typing in the chat.
 */
export default function ConnectWorkPanel({
  onClose,
  asked,
  scrolled,
  takeFocus = false,
}: {
  onClose: () => void;
  takeFocus?: boolean;
  asked: number;
  scrolled: { current: number };
}) {
  const preset = useShellPrefs().layout.preset.id;
  const [rows, setRows] = useState<SurfaceRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const newest = useRef(0);
  const headingId = useId();
  const root = useRef<HTMLElement | null>(null);
  const headingRef = useRef<HTMLHeadingElement | null>(null);
  const focused = useRef(0);
  // Once for the ask, and once more when the rows have their full height.
  const drawn = rows !== null || failed;
  useEffect(() => {
    if (asked <= scrolled.current) return;
    // One scroller, and never the frame of the app (`lib/scrollWithin.ts`).
    if (takeFocus && focused.current !== asked) {
      focused.current = asked;
      headingRef.current?.focus({ preventScroll: true });
    }
    if (root.current) {
      const scroller = scrollerOf(root.current);
      // The floating Ask bar lies over the foot of the page, and the shell pads
      // the scroller by its height (`askBarClearance.ts`).
      const foot = scroller ? parseFloat(getComputedStyle(scroller).paddingBottom) || 0 : 0;
      revealWithin(scroller, root.current, scrollBehaviorFor(prefersReducedMotion(window)), foot);
    }
    if (drawn) scrolled.current = asked;
  }, [asked, drawn, scrolled, takeFocus]);

  const read = useCallback(async () => {
    const mine = ++newest.current;
    const next = await loadSurfaces();
    if (mine !== newest.current) return;
    if (next !== null) setRows(next);
    setFailed(next === null);
  }, []);

  useEffect(() => {
    void read();
    const again = () => void read();
    window.addEventListener("focus", again);
    return () => {
      newest.current += 1;
      window.removeEventListener("focus", again);
    };
  }, [read]);

  return (
    <section ref={root} aria-labelledby={headingId} data-testid="connect-work">
      <div className="flex min-w-0 items-center gap-2">
        <h3
          id={headingId}
          ref={headingRef}
          tabIndex={-1}
          className="min-w-0 flex-1 text-sm font-semibold text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Connect your work
        </h3>
        <Button size="sm" variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
      {rows ? (
        rows.length > 0 ? (
          <ul className="mt-1 divide-y divide-border">
            {rankSurfaces(rows, preset).map((row) => (
              <Row key={row.id} row={row} />
            ))}
          </ul>
        ) : (
          <p className="py-2 text-xs text-muted-foreground">There is nothing for you to connect now.</p>
        )
      ) : failed ? (
        <div role="alert" className="flex min-w-0 items-center gap-2 py-2">
          <p className="min-w-0 flex-1 text-xs text-muted-foreground">This list did not load.</p>
          <Button size="sm" variant="secondary" onClick={() => void read()}>
            Try again
          </Button>
        </div>
      ) : (
        <p role="status" className="py-2 text-xs text-muted-foreground">Loading…</p>
      )}
    </section>
  );
}

function Row({ row }: { row: SurfaceRow }) {
  const copy = SURFACE_COPY[row.id];
  const badge = stateBadge(row);
  const act = rowAct(row);
  return (
    <li className="flex min-w-0 items-start gap-3 py-2.5" data-testid={`connect-work-${row.id}`}>
      <Icon name={copy.icon} size={16} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-sm font-medium text-foreground">{copy.title}</span>
          {badge ? <Badge tone={badge.tone}>{badge.label}</Badge> : null}
        </div>
        <p className="text-xs text-muted-foreground">
          {copy.unlocks} {row.state === "connected" ? null : whoLine(row)}
        </p>
      </div>
      {act && row.href ? (
        <Button size="sm" variant="secondary" href={row.href} aria-label={`${act} ${copy.title}`}>
          {act}
        </Button>
      ) : null}
    </li>
  );
}
