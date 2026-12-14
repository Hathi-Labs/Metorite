/**
 * The body of `/settings/usage` for each state of the own read (ORG-USAGE-3a,
 * `launch_surface.md` §12). A pure view, so each state has a test.
 *
 * - "pending": a skeleton of the notice, the heading and the tiles, in the
 *   places where they draw, so nothing moves when the counts arrive.
 * - "error": the read failed, so the page cannot say yes or no. It says so,
 *   with Try again, and never "not available", which would be a claim.
 * - "off" (404): the usage page is not on for this organization.
 * - "signed-out" (401) and "inactive" (403): each has its own words, because
 *   "not on for your company" would be false there (fix round 1).
 * - "on": the notice line first, then the five tiles, the apps line and the
 *   rules of the counts.
 *
 * The notice line shows on the "on" state only, because only there does an
 * admin read the counts. Fence: `myUsage.test.tsx`.
 */

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { StatTile } from "@/components/ui/StatTile";
import type { MyUsage, MyUsageState } from "@/lib/useMyUsage";

import {
  INACTIVE_LINE,
  OFF_LINE,
  SIGNED_OUT_LINE,
  USAGE_NOTICE,
  appsLine,
  myUsageTiles,
  myWindowLabel,
} from "./lib/myUsage";

export function MyUsageBody({
  state,
  usage,
  onRetry,
}: {
  state: MyUsageState;
  usage: MyUsage | null;
  onRetry: () => void;
}) {
  if (state === "on" && usage) return <MyUsageView usage={usage} />;
  if (state === "pending") {
    return (
      <div className="mx-auto flex max-w-3xl flex-col gap-4" aria-busy="true" data-testid="my-usage-loading">
        {/* The box of the notice, at its height, so the tiles do not move. */}
        <div className="flex items-start gap-2 rounded-xl border border-border bg-card/40 p-4">
          <Skeleton className="h-5 w-2/3" />
        </div>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-semibold text-foreground">Your usage this week</h2>
          <span className="text-xs text-muted-foreground">Loading your usage counts…</span>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3">
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-20 w-full" />
          ))}
        </div>
      </div>
    );
  }
  if (state === "error") {
    return (
      <div className="mx-auto max-w-3xl">
        <div role="alert" className="space-y-3 rounded-lg border border-border bg-card p-4">
          <p className="text-sm text-foreground">Could not load your usage counts.</p>
          <p className="text-xs text-muted-foreground">
            The server did not answer, so it may be busy or restarting. Try again.
          </p>
          <Button size="sm" variant="secondary" icon="RefreshCw" onClick={onRetry}>
            Try again
          </Button>
        </div>
      </div>
    );
  }
  const line = state === "signed-out" ? SIGNED_OUT_LINE : state === "inactive" ? INACTIVE_LINE : OFF_LINE;
  return <p className="mx-auto max-w-3xl text-xs text-muted-foreground">{line}</p>;
}

function MyUsageView({ usage }: { usage: MyUsage }) {
  const tiles = myUsageTiles(usage);
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <div
        className="flex items-start gap-2 rounded-xl border border-border bg-card/40 p-4"
        data-usage-notice=""
      >
        <Icon name="ShieldCheck" size={16} className="mt-0.5 shrink-0 text-muted-foreground" />
        <p className="text-sm text-foreground">{USAGE_NOTICE}</p>
      </div>

      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold text-foreground">Your usage this week</h2>
        <span className="text-xs text-muted-foreground">{myWindowLabel(usage)}</span>
      </div>

      {/* One column on a phone, three from a tablet up: a day and "Not
          available" keep one line in each tile. */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3" role="status">
        {tiles.map((s) => (
          <StatTile key={String(s.label)} s={s} countUp={false} />
        ))}
      </div>

      <p className="text-xs text-foreground">{appsLine(usage)}</p>

      <div className="flex flex-col gap-1 text-xs text-muted-foreground">
        <p>
          A question is a message that you wrote in a chat, also on WhatsApp. A
          tap on a button is not a question. Days active counts the days with a
          question or a task that you made by hand. Last active looks back 90
          days.
        </p>
        <p>
          AI used includes AI work that runs for you in the background, such as
          the sorting of your mail. So AI used can be more than 0 when Days
          active is 0.
          A deleted chat takes its questions out of the count.
        </p>
      </div>
    </div>
  );
}
