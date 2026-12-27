"use client";

/**
 * /studio/screen-preview — custom screens in their cells (L1a, task 4785,
 * `ai_studio_rows/L1.md`). Dark behind `NEXT_PUBLIC_STUDIO_CODE_SCREENS`, off by
 * default.
 *
 * With no `?pkg=`, the page runs only screens of the repo (D8): the fixture
 * `lib/studio/kitScreenFixture.tsx`, which the build step copies to
 * `/studio/screen/fixture.json`, and one screen that does not compile. Each one
 * compiles in this browser (`CustomScreen`) over the sample door
 * (`makeSampleDoor`): nothing is read and nothing is stored. A third cell is a
 * block of the app, so the page shows that a failed screen leaves the other
 * cells alone (D7).
 *
 * With `?pkg=<id>` (G16b-2, task 5072, `ai_studio_rows/G16.md`), the page is the
 * author compile of the draft. It reads the draft files once (`loadFiles`, the
 * same GET as the Files tab), and draws one cell for each `screens/<Name>.tsx`
 * (`draftScreens.ts`). Each cell compiles its screen in this browser, on the
 * SAMPLE rows of the draft (`draftDoorFor`, the door of the IDE's check). STU-RUN-2
 * (task 6019): a draft never runs on real records. No fixture and no repo screen draws.
 * Only the owner gets a screen: a viewer runs an approved version only (L1b), so
 * a viewer reads no file. `code_paused` stops the compile. Each compile gives
 * one result for its read hash.
 *
 * G16c-2 (task 5162): when the read says `writable` with no refusal, the page
 * PUTs each result to `/files/check` once per entry and draft hash
 * (`sendScreenCheck`). The send ledger of `draftScreens.ts` sends a fault again
 * with a backoff, and a stored result again before the gateway TTL ends. A 403,
 * 404, 409 or 422 is final. The page shows no answer. The page reads the files
 * again each 10 s while the tab shows (`startDraftPoll`). A read with the same
 * hash keeps the held files, so nothing compiles again.
 *
 * It is no pane, so `nav.ts` does not list it, and the access gate of `/studio`
 * covers it (`page.test.ts` holds both).
 */
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import StudioBlockState from "@/components/studio/StudioBlockState";
import { StudioStat } from "@/components/studio/StudioStat";
import Badge from "@/components/ui/Badge";
import { type LoadResult, type LoadedFiles, loadFiles, sendScreenCheck } from "@/lib/studio/draftFiles";
import {
  type CheckBody, type CheckLedger, type DraftPackageRead, NO_CHECKS, NO_SENDS, answerCheck, checkBody, checksForRead, compileMap, draftPageState,
  dueChecks, keepCheck, keptRead, mayReadDraftFiles, mayStoreChecks, offerCheck, RENDER_WAIT_MS, screenCheck, screenName, sentKey, startDraftPoll,
  withRender,
} from "@/lib/studio/draftScreens";
import { draftDoorFor } from "@/lib/studio/draftFrame";
import { getPackage } from "@/lib/studio/realDoor";
import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";
import { SAMPLE_ROWS, makeSampleDoor, sampleAggregate } from "@/lib/studio/sampleDoor";
import type { ScreenCompileOutcome, ScreenFiles } from "@/lib/studio/screenCompile";
import { useCachedResource } from "@/lib/useCachedResource";

/** L1a: the code block draws in this preview only. Off, the page says so and draws nothing. */
const CODE_SCREENS = process.env.NEXT_PUBLIC_STUDIO_CODE_SCREENS === "1";
/** A load that failed on this page is not a refused data read (task 5197). */
const RELOAD_HINT = "Your data is safe. Reload the page.";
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

/** The fixture page: the screens of the repo over the sample door. It reads no package. */
function FixturePreview() {
  const router = useRouter();
  const fixture = useFixture();
  // STU-LAND (task 5554): on the code-first fact the sample door holds the sample member and the body shape of the
  // real door. Off, it is main's door.
  const codeFirst = useStudioCodeFirstOn();
  const sample = useMemo(() => makeSampleDoor(undefined, undefined, 120, codeFirst), [codeFirst]);
  const navigate = (href: string) => router.push(href);
  const statRows = useMemo(() => [sampleAggregate(SAMPLE_ROWS, VISITS)], []);

  return (
    <div className="pb-askbar flex flex-1 flex-col gap-3 overflow-y-auto p-3 sm:gap-4 sm:p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge tone="warning" icon="FlaskConical">Preview</Badge>
        <span>Each screen compiles in this browser. The records are samples, and nothing is stored.</span>
      </div>
      <div className="grid gap-3 sm:gap-4 lg:grid-cols-2">
        <Cell title="Kit screen" note="A screen from the UI kit. It reads through the door of this page.">
          {fixture.data ? (
            <CustomScreen screenId="kit-fixture" files={fixture.data} door={sample} onNavigate={navigate} author />
          ) : (
            <StudioBlockState
              shape="tile"
              noun="screen"
              loading={!fixture.error}
              error={fixture.error ? String(fixture.error) : null}
              forbidden={false}
              rows={0}
              filtersActive={false}
              retryable={false}
              refusedHint={RELOAD_HINT}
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

/** The one line of a page state that has no screen to draw. */
function Notice({ icon, message, hint }: { icon: string; message: string; hint?: string }) {
  return (
    <div data-draft-state="" className={PANEL}>
      <EmptyState icon={icon} message={message} hint={hint} />
    </div>
  );
}

function Loading() {
  return (
    <StudioBlockState shape="tile" noun="screen" loading error={null} forbidden={false} rows={0} filtersActive={false} />
  );
}

/** The files of one read, held while its hash stays the same, so a revalidation does not compile again. */
interface HeldRead {
  sha: string | null;
  map: ScreenFiles;
}

/** The verdict of the first paint of one screen (STU-CF-R3). */
interface Paint {
  painted: boolean;
  note: string;
}

const NO_PAINT: Paint = { painted: false, note: "" };

/** Main's body of a check: the six keys of a compile verdict, with no `rendered` (STU-LAND, task 5554). */
function compileOnly(body: CheckBody): CheckBody {
  const { rendered: _rendered, ...six } = body;
  return six;
}

interface DraftCellProps {
  entry: string;
  sha: string | null;
  map: ScreenFiles;
  door: React.ComponentProps<typeof CustomScreen>["door"];
  onNavigate: (href: string) => void;
  show: (basedOn: string | null, outcome: ScreenCompileOutcome) => void;
  record: (basedOn: string | null, outcome: ScreenCompileOutcome, paint: Paint) => void;
}

/**
 * One draft screen in its cell (STU-LAND, task 5554). The compile shows at once. A compile error is stored at
 * once, because it is final for the hash. An ok compile is stored with the verdict of its first paint, or as a
 * blank screen after `RENDER_WAIT_MS`, as `DraftScreenChecker` stores it. So the check that Mira reads holds
 * `rendered` from this page too.
 */
function DraftCell({ entry, sha, map, door, onNavigate, show, record }: DraftCellProps) {
  const outcome = useRef<ScreenCompileOutcome | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  const settle = (paint: Paint) => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (outcome.current) record(sha, outcome.current, paint);
  };
  return (
    <CustomScreen
      screenId={`draft-${screenName(entry)}`}
      files={map}
      entry={entry}
      door={door}
      onNavigate={onNavigate}
      author
      onResult={(o) => {
        if (timer.current) clearTimeout(timer.current);
        timer.current = null;
        outcome.current = o;
        show(sha, o);
        if (o.error) settle(NO_PAINT);
      }}
      onReady={() => {
        // No paint report in RENDER_WAIT_MS: the result goes as a screen that drew nothing.
        if (timer.current) clearTimeout(timer.current);
        timer.current = setTimeout(() => settle(NO_PAINT), RENDER_WAIT_MS);
      }}
      onRendered={(painted, note) => settle({ painted, note })}
    />
  );
}

/**
 * The author compile of the draft (G16b-2). The owner reads the draft files once,
 * and each `screens/<Name>.tsx` compiles in its own cell, on the sample rows of the draft.
 */
function DraftPreview({ pkg }: { pkg: string }) {
  const router = useRouter();
  // STU-LAND (task 5554): the fact of the server for this org. Off, each cell stores its compile as on main.
  const codeFirst = useStudioCodeFirstOn();
  const detail = useCachedResource(`studio:screen-preview:pkg:${pkg}`, () => getPackage(pkg));
  const pkgRead: DraftPackageRead = { access: detail.data?.access, failed: !!detail.error };
  // A viewer reads no file (acceptance 4): the key stays null until the page knows the owner.
  // G16c-2: a failed read after a good one keeps the good one (`keptRead`), so the read each 10 s never flickers.
  const lastRead = useRef<LoadResult | undefined>(undefined);
  const read = useCachedResource(mayReadDraftFiles(pkgRead) ? `studio:screen-preview:files:${pkg}` : null, () => loadFiles(pkg).then((r) => keptRead(lastRead.current, r)));
  // STU-RUN-2: the preview door of the draft. Its one call to the gateway reads a graphic of the draft (STU-ART).
  const found = detail.data;
  const hasDraft = found !== undefined;
  const draftHash = found?.draftHash;
  const door = useMemo(() => (found ? draftDoorFor(pkg, found, codeFirst) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the hash stands for the manifest, so a focus read keeps the door.
    [pkg, draftHash, hasDraft, codeFirst]);
  const navigate = useCallback((href: string) => router.push(href), [router]);
  const state = draftPageState(pkgRead, read.data, codeFirst);
  const loaded = read.data?.kind === "ok" ? read.data.loaded : null;

  // The compile map of one read, held while its hash stays, so a revalidation does not compile again.
  const [held, setHeld] = useState<HeldRead | null>(null);
  if (loaded && (!held || held.sha !== loaded.sha)) {
    setHeld({ sha: loaded.sha, map: compileMap(loaded.files) });
  }
  // A result names the hash of the read that it compiled. The page shows only the results of the held read.
  const [checks, setChecks] = useState(NO_CHECKS);
  const shown = checksForRead(checks, held?.sha ?? null);
  // G16c-2: the read of now, for the send gate. An effect sets it, so a result of an old read sends nothing.
  const latest = useRef<LoadedFiles | null>(null);
  // The send ledger (`draftScreens.ts`): one send per entry and hash, again after a fault, and again before the TTL.
  const sends = useRef<CheckLedger>(NO_SENDS);
  const send = useCallback((body: CheckBody) => {
    // The page shows no answer. A 403, 404, 409 or 422 is final, and a fault is due again later.
    void sendScreenCheck(pkg, body).then((answer) => {
      sends.current = answerCheck(sends.current, sentKey(body), answer, Date.now());
    });
  }, [pkg]);
  const show = useCallback((basedOn: string | null, outcome: ScreenCompileOutcome) => {
    setChecks((s) => keepCheck(checksForRead(s, basedOn), outcome.entry, screenCheck(basedOn, outcome)));
  }, []);
  const record = useCallback((basedOn: string | null, outcome: ScreenCompileOutcome, paint: Paint | null) => {
    const now = latest.current;
    if (!now || now.sha !== basedOn || !mayStoreChecks(now)) return;
    const made = checkBody(outcome.entry, basedOn, outcome);
    if (!made) return;
    // STU-LAND (task 5554): on STUDIO_CODE_FIRST_ORGS the body holds the verdict of the first paint (STU-CF-R3). A
    // compile error stays as it is, and an ok compile that drew nothing is not ok. Off (`paint` null), the body is
    // main's: the six keys of a compile verdict.
    const body = paint ? withRender(made, paint.painted, paint.note) : compileOnly(made);
    const offer = offerCheck(sends.current, body);
    sends.current = offer.ledger;
    if (offer.send) send(body);
  }, [send]);
  // Each poll tick while the tab shows: send each due check of the read of now, only while it may store.
  const sendDue = useCallback(() => {
    const now = latest.current;
    if (!now || !now.sha || !mayStoreChecks(now)) return;
    const { ledger, due } = dueChecks(sends.current, now.sha, Date.now());
    sends.current = ledger;
    for (const body of due) send(body);
  }, [send]);

  // G16c-2 decision B: read the files again each 10 s while the tab shows. A 404 ends it.
  const polling = mayReadDraftFiles(pkgRead) && read.data?.kind !== "off";
  const refreshFiles = useRef(read.refresh);
  const reading = useRef(false);
  const sendDueRef = useRef(sendDue);
  useEffect(() => {
    sendDueRef.current = sendDue;
    latest.current = loaded;
    lastRead.current = read.data;
    refreshFiles.current = read.refresh;
    reading.current = read.loading || read.refreshing;
  });
  useEffect(() => {
    if (!polling) return;
    return startDraftPoll({
      read: () => refreshFiles.current(),
      tick: () => sendDueRef.current(),
      busy: () => reading.current,
      doc: document,
      setIntervalFn: (fn, ms) => setInterval(fn, ms),
      clearIntervalFn: (h) => clearInterval(h),
    });
  }, [polling]);

  let body: React.ReactNode;
  switch (state.kind) {
    case "loading":
      body = <Loading />;
      break;
    case "package_failed":
      body = (
        <StudioBlockState shape="tile" noun="screen" loading={false} error="The package did not load." forbidden={false} rows={0} filtersActive={false} retryable={false} refusedHint={RELOAD_HINT} />
      );
      break;
    case "viewer":
      body = <Notice icon="Lock" message="You view this app, and you do not own it." hint="A screen runs here only for the owner of the app." />;
      break;
    case "not_found":
      body = <Notice icon="SearchX" message={state.message} hint="The app is not yours, or code is off for this deployment." />;
      break;
    case "read_failed":
      body = (
        <StudioBlockState
          shape="tile"
          noun="screen"
          loading={false}
          error={state.message}
          forbidden={false}
          rows={0}
          filtersActive={false}
          retryable
          onRetry={read.refresh}
        />
      );
      break;
    case "paused":
      body = <Notice icon="Pause" message={state.message} />;
      break;
    case "no_screens":
      body = <Notice icon="Code" message={state.message} />;
      break;
    case "screens": {
      if (!held || !door) {
        body = <Loading />;
        break;
      }
      const { map, sha } = held;
      body = (
        <div className="grid gap-3 sm:gap-4 lg:grid-cols-2" data-read={sha ?? ""}>
          {state.screens.map((entry) => {
            const check = shown.results[entry];
            return (
              <div key={entry} className="contents" data-screen-entry={entry} data-check={check ? (check.ok ? "ok" : "failed") : "none"}>
                <Cell title={screenName(entry)} note={entry}>
                  {codeFirst ? (
                    <DraftCell entry={entry} sha={sha} map={map} door={door} onNavigate={navigate} show={show} record={record} />
                  ) : (
                    <CustomScreen
                      screenId={`draft-${screenName(entry)}`}
                      files={map}
                      entry={entry}
                      door={door}
                      onNavigate={navigate}
                      author
                      onResult={(outcome) => { show(sha, outcome); record(sha, outcome, null); }}
                    />
                  )}
                </Cell>
              </div>
            );
          })}
        </div>
      );
      break;
    }
  }

  return (
    <div className="pb-askbar flex flex-1 flex-col gap-3 overflow-y-auto p-3 sm:gap-4 sm:p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge tone="warning" icon="FlaskConical">Preview</Badge>
        <span>{`Each draft screen of ${detail.data?.name || "the app"} compiles in this browser, on test data. Nothing is saved.`}</span>
      </div>
      {body}
    </div>
  );
}

function Preview() {
  const params = useSearchParams();
  if (!params.has("pkg")) return <FixturePreview />;
  const raw = params.get("pkg") ?? "";
  if (!PKG_ID.test(raw)) {
    return (
      <div className="p-3 sm:p-4">
        <Notice icon="SearchX" message="This app was not found." hint="The link names no app." />
      </div>
    );
  }
  return <DraftPreview key={raw} pkg={raw} />;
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
