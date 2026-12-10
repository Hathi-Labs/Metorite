"use client";

/**
 * The bar over the app in the Studio IDE: the Draft / Live switch (STU-RUN-2, task 6019, `ai_studio.md` §6.3).
 *
 * Interaction: the member opens the IDE on Draft, the newest code on test data, and tries anything. A press on
 * "Live v1" shows the version that people use, on the real data. The bar and the frame of the app then take the
 * warning colour, and the line says that each change is saved. "Publish changes" shows while the draft differs from
 * the live version, and it opens the Publish dialog. With nothing published, Live is off and the bar says so.
 *
 * The owner asked "What is a mockup? What is the actual app?" (2026-12-10), so each view has a mark that answers:
 * "Test copy" or "The real app". Colour is no lone signal: the switch, the mark and the line say it in words.
 */
import Tabs from "@/components/Tabs";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { NOT_LIVE_YET, OPEN_LIVE_APP, PUBLISH_CHANGES, REAL_APP, TEST_COPY, appViewTabs, liveViewLine, type AppView } from "@/lib/studio/draftLive";
import { TEST_LINE } from "@/lib/studio/sampleRows";

export interface AppViewBarProps {
  view: AppView;
  onView: (view: AppView) => void;
  liveVersion: number | null;
  /** The draft runs, so its test rows have a line and a Reset. */
  draftRuns: boolean;
  onReset: () => void;
  /** True when the draft differs from the live version. Null: not known, so no button. */
  differs: boolean | null;
  /** Why the draft cannot publish now, or null. */
  publishBlock: string | null;
  onPublish: () => void;
  /** The page of the published app. */
  liveHref: string;
}

export default function AppViewBar(p: AppViewBarProps) {
  const live = p.view === "live" && p.liveVersion !== null;
  const publish = p.differs === true;
  return (
    <div data-app-view={live ? "live" : "draft"} data-test-line={live ? undefined : ""}
      className={`@container shrink-0 border-b px-3 py-1.5 ${live ? "border-warning/40 bg-warning/10" : "border-border"}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <div className="flex items-center gap-2">
          <Tabs tabs={appViewTabs(p.liveVersion)} activeTab={live ? "live" : "draft"} variant="segmented" chrome="inline"
            onTabChange={(id) => p.onView(id === "live" ? "live" : "draft")} />
          {p.liveVersion === null ? <span data-not-live className="text-xs text-muted-foreground">{NOT_LIVE_YET}</span> : null}
        </div>
        {/* A narrow pane (a phone, or the dock open) keeps "Publish changes" beside the switch, and the line takes the next row. */}
        <div className={`flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 ${publish ? "order-3 w-full @4xl:order-none @4xl:w-auto" : ""}`}>
          {live ? <Badge tone="warning" icon="TriangleAlert" ink="foreground">{REAL_APP}</Badge>
            : p.draftRuns ? <Badge tone="neutral" icon="FlaskConical">{TEST_COPY}</Badge> : null}
          {live || p.draftRuns ? (
            <p role="status" className={`min-w-0 text-xs ${live ? "font-medium text-foreground" : "text-muted-foreground"}`}>
              {live ? liveViewLine(p.liveVersion as number) : TEST_LINE}
            </p>
          ) : null}
          {!live && p.draftRuns ? (
            <Button variant="ghost" size="sm" icon="RotateCcw" title="Put the sample rows back" onClick={p.onReset}>Reset</Button>
          ) : null}
          {/* A phone has no room for the link, and the "…" menu holds it there too. */}
          {live ? (
            <span className="hidden @md:contents">
              <Button variant="ghost" size="sm" icon="ExternalLink" href={p.liveHref}>{OPEN_LIVE_APP}</Button>
            </span>
          ) : null}
        </div>
        {publish ? (
          <div className="ml-auto">
            <Button variant="secondary" size="sm" icon="Rocket" aria-haspopup="dialog" disabled={p.publishBlock !== null}
              title={p.publishBlock ?? "Send the newest version to the people who use this app"} onClick={p.onPublish}>
              {PUBLISH_CHANGES}
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
