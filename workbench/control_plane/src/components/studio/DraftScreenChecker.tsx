"use client";

/**
 * DraftScreenChecker — the author check of the draft screens, inside the Studio IDE (STU-CF-R2, task 5548,
 * `ai_studio_rows/G16.md`).
 *
 * Reading this as: no screen, no click. While the member has the app open in the IDE, this part reads the draft
 * files every few seconds. For each screen of a new draft it compiles the screen in this browser, runs it in a
 * hidden frame over the sample door of the draft (the rows of the app pane), and PUTs one result to `/files/check`. So when Mira saves a
 * screen, `studio_check_screen` has a fresh answer a few seconds later, with no step of the member.
 *
 * The result holds the errors of the compile and the errors of the frame at run time (`onerror`, an unhandled
 * rejection and `console.error`, which the screen SDK of the bridge already mirrors). A screen that compiles but
 * throws is not `ok`. An `ok` is sent only after the frame loaded and ran for `RUNTIME_SETTLE_MS`. A runtime error
 * that comes later replaces a stored `ok` for that draft hash.
 *
 * It draws nothing that a member sees: the frames sit in a box that no one can reach, off screen. It builds no
 * shell part (D89): no palette, no bell, no chat. It adds no compile path and no bridge: `CustomScreen` owns them.
 * The send ledger, the body and the poll are those of `lib/studio/draftScreens.ts`, which the page
 * `/studio/screen-preview` uses too. Only the owner of an app with the code right stores a result.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import CustomScreen, { ScreenCellBoundary } from "@/components/studio/CustomScreen";
import { type LoadResult, type LoadedFiles, loadFiles, sendScreenCheck } from "@/lib/studio/draftFiles";
import {
  type CheckBody, type CheckLedger, NO_SENDS, RUNTIME_SETTLE_MS, answerCheck, checkBody, draftScreenPaths, dueChecks, keptRead,
  CHECK_FRAME_BOX, MAX_RUNTIME_LINES, mayStoreChecks, offerCheck, RENDER_WAIT_MS, replaceCheck, screenSource, sentKey, startDraftPoll, withRender, withRuntimeErrors,
} from "@/lib/studio/draftScreens";
import { frameDoorActions, frameDoorFields, frameDoorSamples } from "@/lib/studio/draftFrame";
import { getPackage } from "@/lib/studio/realDoor";
import { droppedSampleLines, makeRefusingDoor } from "@/lib/studio/sampleRows";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { ScreenCompileOutcome } from "@/lib/studio/screenCompile";
import { useCachedResource } from "@/lib/useCachedResource";

/** The files are read this often while the IDE is open, so a save of Mira is checked within a few seconds. */
export const IDE_CHECK_POLL_MS = 3_000;


interface ProbeProps {
  entry: string;
  basedOn: string;
  files: LoadedFiles["files"];
  door: StudioDataDoor;
  /** STU-CF-R4. Sample rows that the preview drops. Each is an error of the check, so a swapped row fails it. */
  notes: readonly string[];
  /** Send a body. `again` is true for a body that replaces one that this page sent for the same key. */
  report: (body: CheckBody, again: boolean) => void;
}

/**
 * One screen of one draft hash. A new hash mounts a new probe, so no state of an old read lives on. It collects
 * the compile verdict and the runtime errors, and it reports once the frame is quiet.
 */
function Probe({ entry, basedOn, files, door, notes, report }: ProbeProps) {
  const source = useMemo(() => screenSource(files, entry), [files, entry]);
  const outcome = useRef<ScreenCompileOutcome | null>(null);
  const runtime = useRef<string[]>([]);
  const sent = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // STU-CF-R3: the verdict of the first paint. null = the frame has not said yet.
  const render = useRef<{ painted: boolean; note: string } | null>(null);

  const emit = useCallback(() => {
    const found = outcome.current;
    if (!found) return;
    // The outcome of a folder screen names `index.tsx`. The body names the path of the draft.
    const base = checkBody(entry, basedOn, { ...found, entry });
    if (!base) return;
    // A frame that never reported counts as a blank screen, so an `ok` always holds a paint.
    const seen = render.current ?? { painted: false, note: "" };
    const body = withRuntimeErrors(withRender(base, seen.painted, seen.note), [...notes, ...runtime.current]);
    report(body, sent.current);
    sent.current = true;
  }, [entry, basedOn, report, notes]);

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  return (
    <ScreenCellBoundary>
      <CustomScreen
        screenId={`check-${entry}`}
        files={source.files}
        entry={source.entry}
        door={door}
        onNavigate={() => undefined}
        author
        walkViews
        onResult={(o) => {
          outcome.current = o;
          // A compile error is final for this hash, so it goes at once. An ok waits for the frame.
          if (o.error) emit();
        }}
        onReady={() => {
          // No paint report in RENDER_WAIT_MS: the timer sends a result that is not ok.
          if (timer.current) clearTimeout(timer.current);
          timer.current = setTimeout(emit, RENDER_WAIT_MS);
        }}
        onRendered={(painted, note) => {
          render.current = { painted, note };
          if (timer.current) clearTimeout(timer.current);
          // A blank frame is final. A painted one waits for the quiet window of runtime errors.
          timer.current = setTimeout(emit, painted ? RUNTIME_SETTLE_MS : 0);
        }}
        onConsoleEvent={(e) => {
          if (e.level !== "error" || runtime.current.length >= MAX_RUNTIME_LINES) return;
          runtime.current.push(e.message);
          // After the ok went out, the new error goes out too and replaces it. Before, the timer sends it.
          if (sent.current) emit();
        }}
      />
    </ScreenCellBoundary>
  );
}

export default function DraftScreenChecker({ pkg }: { pkg: string }) {
  const detail = useCachedResource(`studio:ide-check:pkg:${pkg}`, () => getPackage(pkg));
  const owner = detail.data?.access === "owner";
  const lastRead = useRef<LoadResult | undefined>(undefined);
  const read = useCachedResource(owner ? `studio:ide-check:files:${pkg}` : null, () => loadFiles(pkg).then((r) => keptRead(lastRead.current, r)));
  const loaded = read.data?.kind === "ok" ? read.data.loaded : null;
  // The files of one hash are one object, so a read with the same hash compiles nothing again.
  const sha = loaded?.sha ?? null;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const held = useMemo(() => loaded, [sha, loaded?.refusal]);
  // STU-CF-R3: the check draws a screen on the SAMPLE rows of the app pane (the app's own `samples` first), never on
  // the store. A real door answers a draft that was never published with 404 `object_missing`, and a published one
  // with the rows of the last publish, so a screen was drawn empty or on stale rows. The door is kept while the draft
  // hash stays the same, because the poll reads the package again every few seconds.
  const draft = detail.data?.manifest;
  const draftKey = detail.data?.draftHash ?? sha;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const door = useMemo(() => (draft === undefined ? null : makeRefusingDoor(`${pkg}:check:${draftKey}`, frameDoorFields(draft), {
    samples: frameDoorSamples(draft), actions: frameDoorActions(draft),
  })), [pkg, draftKey, draft !== undefined]);
  // STU-CF-R4: an own sample row that the preview would swap in silence is an error of the check.
  const sampleNotes = useMemo(
    () => (draft === undefined ? [] : droppedSampleLines(frameDoorFields(draft), frameDoorSamples(draft))),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [draftKey, draft !== undefined],
  );
  // The files and the package are two reads. A save of Mira changes both, and one can land first. A screen that reads
  // an object that the old manifest lacks would then fail a check that the next poll makes good, and the stored
  // result cannot be replaced. So no probe mounts before the pair (files hash, draft hash) has held for one poll.
  const pair = `${sha}|${draftKey}`;
  const [settled, setSettled] = useState("");
  useEffect(() => {
    if (!sha) return;
    const t = setTimeout(() => setSettled(pair), IDE_CHECK_POLL_MS);
    return () => clearTimeout(t);
  }, [pair, sha]);
  const screens = useMemo(() => (held && held.refusal !== "code_paused" ? draftScreenPaths(held.files) : []), [held]);

  const latest = useRef<LoadedFiles | null>(null);
  const sends = useRef<CheckLedger>(NO_SENDS);
  const send = useCallback((body: CheckBody) => {
    void sendScreenCheck(pkg, body).then((answer) => {
      sends.current = answerCheck(sends.current, sentKey(body), answer, Date.now());
    });
  }, [pkg]);
  const report = useCallback((body: CheckBody, again: boolean) => {
    const now = latest.current;
    if (!now || now.sha !== body.based_on || !mayStoreChecks(now)) return;
    if (again) {
      sends.current = replaceCheck(sends.current, body);
      send(body);
      return;
    }
    const offer = offerCheck(sends.current, body);
    sends.current = offer.ledger;
    if (offer.send) send(body);
  }, [send]);
  const sendDue = useCallback(() => {
    const now = latest.current;
    if (!now || !now.sha || !mayStoreChecks(now)) return;
    const { ledger, due } = dueChecks(sends.current, now.sha, Date.now());
    sends.current = ledger;
    for (const body of due) send(body);
  }, [send]);

  const refreshFiles = useRef(read.refresh);
  const refreshPkg = useRef(detail.refresh);
  const reading = useRef(false);
  const sendDueRef = useRef(sendDue);
  useEffect(() => {
    sendDueRef.current = sendDue;
    latest.current = loaded;
    lastRead.current = read.data;
    refreshFiles.current = read.refresh;
    refreshPkg.current = detail.refresh;
    reading.current = read.loading || read.refreshing;
  });
  const polling = owner && read.data?.kind !== "off";
  useEffect(() => {
    if (!polling) return;
    return startDraftPoll({
      read: () => { refreshFiles.current(); refreshPkg.current(); },
      tick: () => sendDueRef.current(),
      busy: () => reading.current,
      doc: document,
      setIntervalFn: (fn, ms) => setInterval(fn, ms),
      clearIntervalFn: (h) => clearInterval(h),
      ms: IDE_CHECK_POLL_MS,
    });
  }, [polling]);

  if (!held || !held.sha || !detail.data || !door || !screens.length || settled !== pair || !mayStoreChecks(held)) return null;
  return (
    <div aria-hidden="true" inert data-draft-checker={held.sha} className={CHECK_FRAME_BOX}>
      {screens.map((entry) => (
        <Probe key={`${held.sha}\n${entry}`} entry={entry} basedOn={held.sha as string} files={held.files} door={door} notes={sampleNotes} report={report} />
      ))}
    </div>
  );
}
