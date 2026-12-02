"use client";

/**
 * /studio/screen-preview — custom screens in their cells (L1a, task 4785,
 * `ai_studio_rows/L1.md`). Dark behind `NEXT_PUBLIC_STUDIO_CODE_SCREENS`, off by
 * default.
 *
 * The page runs only screens of the repo, never code from the database (D8):
 * the fixture `lib/studio/kitScreenFixture.tsx`, which the build step copies to
 * `/studio/screen/fixture.json`, and one screen that does not compile. Each one
 * compiles in this browser (`CustomScreen`). A third cell is a block of the app,
 * so the page shows that a failed screen leaves the other cells alone (D7).
 *
 * The door is the sample door (`makeSampleDoor`): nothing is read and nothing is
 * stored. With `?pkg=<id>` of a package that the member owns, the fixture reads
 * through the real door of that package (`createRealDoor`), as the member. A
 * package that the member only views gets no screen here: a viewer runs an
 * approved version only (L1b).
 *
 * It is no pane, so `nav.ts` does not list it, and the access gate of `/studio`
 * covers it (`page.test.ts` holds both).
 */
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import StudioBlockState from "@/components/studio/StudioBlockState";
import { StudioStat } from "@/components/studio/StudioStat";
import Badge from "@/components/ui/Badge";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { createDoorKeeper, getPackage } from "@/lib/studio/realDoor";
import { SAMPLE_ROWS, makeSampleDoor, sampleAggregate } from "@/lib/studio/sampleDoor";
import type { ScreenFiles } from "@/lib/studio/screenCompile";
import { useCachedResource } from "@/lib/useCachedResource";

/** L1a: the code block draws in this preview only. Off, the page says so and draws nothing. */
const CODE_SCREENS = process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1";
const PANEL = "rounded-xl border border-border bg-card p-3 sm:p-4";
const PKG_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** A screen that names a package outside the standard set (`ai_studio.md` §5.4). It must not compile. */
const BROKEN: ScreenFiles = Object.freeze({
  "index.tsx": [
    'import { useState } from "react";',
    'import { format } from "date-fns";',
    "",
    "export default function Broken() {",
    "  const [day] = useState(new Date());",
    "  return <p>{format(day, \"PP\")}</p>;",
    "}",
    "",
  ].join("\n"),
});

/** The read of the app block: the same aggregate that the fixture reads. */
const VISITS = { group_by: { field: "visit_date", bucket: "day" }, measures: [{ op: "count" }] };

function Cell({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <section className={`${PANEL} flex min-w-0 flex-col gap-2`}>
      <div>
        <h3 className="text-sm font-medium">{title}</h3>
        <p className="text-xs text-muted-foreground">{note}</p>
      </div>
      <ScreenCellBoundary>{children}</ScreenCellBoundary>
    </section>
  );
}

function useFixture() {
  return useCachedResource("studio:screen-preview:fixture", async () => {
    const res = await fetch("/studio/screen/fixture.json", { credentials: "same-origin" });
    if (!res.ok) throw new Error("The screen runtime is not built. Run npm run build:screen.");
    return (await res.json()) as ScreenFiles;
  });
}

function Preview() {
  const router = useRouter();
  const params = useSearchParams();
  const raw = params.get("pkg") ?? "";
  const pkg = PKG_ID.test(raw) ? raw : "";
  const fixture = useFixture();
  const detail = useCachedResource(pkg ? `studio:screen-preview:pkg:${pkg}` : null, () => getPackage(pkg));
  const [keeper] = useState(() => createDoorKeeper());
  const sample = useMemo(() => makeSampleDoor(undefined, undefined, 120), []);
  const viewer = detail.data?.access === "viewer";
  const door: StudioDataDoor | null = !pkg ? sample : detail.data && !viewer ? keeper(pkg, detail.data.actions) : null;
  const navigate = (href: string) => router.push(href);
  const statRows = useMemo(() => [sampleAggregate(SAMPLE_ROWS, VISITS)], []);

  return (
    <div className="pb-askbar flex flex-1 flex-col gap-3 overflow-y-auto p-3 sm:gap-4 sm:p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge tone="warning" icon="FlaskConical">Preview</Badge>
        <span>
          {pkg
            ? `Each screen compiles in this browser, and reads the records of ${detail.data?.name ?? "the package"} as you.`
            : "Each screen compiles in this browser. The records are samples, and nothing is stored."}
        </span>
      </div>
      {pkg && viewer ? (
        <EmptyState icon="Lock" message="You view this app, and you do not own it." hint="A screen runs here only for the owner of the app." />
      ) : null}
      <div className="grid gap-3 sm:gap-4 lg:grid-cols-2">
        <Cell title="Kit screen" note="A screen from the UI kit. It reads through the door of this page.">
          {fixture.data && door ? (
            <CustomScreen screenId="kit-fixture" files={fixture.data} door={door} onNavigate={navigate} author />
          ) : (
            <StudioBlockState
              shape="tile"
              noun="screen"
              loading={!fixture.error && !(pkg && (detail.error || viewer))}
              error={fixture.error ? String(fixture.error) : detail.error ? "The package did not load." : null}
              forbidden={viewer}
              rows={0}
              filtersActive={false}
              retryable={false}
            />
          )}
        </Cell>
        <Cell title="A screen that does not compile" note="It imports a package outside the standard set.">
          <CustomScreen screenId="broken" files={BROKEN} door={sample} onNavigate={navigate} author />
        </Cell>
        <Cell title="A block of the app" note="The Stat of the app, beside the screens. It draws when a screen fails.">
          <StudioStat data={{ label: "Visits", measure: 0, icon: "MapPin" }} rows={statRows} />
        </Cell>
      </div>
    </div>
  );
}

export default function ScreenPreviewPage() {
  return (
    <div className="flex h-full flex-col">
      <AppTopBar title="Custom screens" back={{ href: "/studio", label: "Back to Studio" }} />
      {CODE_SCREENS ? (
        <Suspense fallback={null}>
          <Preview />
        </Suspense>
      ) : (
        <div className="p-3 sm:p-4">
          <EmptyState icon="Code" message="Custom screens are off." hint="An admin turns them on for this deployment." />
        </div>
      )}
    </div>
  );
}
