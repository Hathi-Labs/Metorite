"use client";

/**
 * CustomScreen — the code block of a Studio page (L1a, task 4785,
 * `ai_studio_rows/L1.md`, `ai_studio.md` §5.4).
 *
 * A custom screen is a map of TSX files from the UI kit. This block compiles
 * the files in the viewer's browser (`lib/studio/screenCompile.ts`, a worker,
 * never a server route), and runs the output in the one sandboxed frame of
 * `SandboxedHtml` with the kind `screen`: `sandbox="allow-scripts"` and nothing
 * else, `allow=""`, and `FRAME_CSP` with `connect-src 'none'`. It adds no srcdoc
 * of its own (`htmlSinks.test.ts`).
 *
 * What goes into the frame: the screen SDK of the bridge with this block's nonce
 * (`buildScreenSdk`), the prebuilt runtime and the kit CSS (D3), and the
 * compiled code. The scripts cross as JSON text (`frameMarkup`, S1). No token
 * and no cookie go in: each call of the screen goes to the broker of this page
 * (`useCcBridge` with `screenDispatcher`), which runs it on `door` with the
 * viewer's own session (D4). A link in the screen asks the page to open it, and
 * `onNavigate` gets only an in-app href (D5).
 *
 * The block fills a cell. It draws no rail, no app bar, no palette and no bell
 * (`ai_studio.md` §5.5 rule 7, `seams.test.ts`). A failed compile draws the error
 * state of the kit in the cell, and {@link ScreenCellBoundary} keeps a throw in
 * one cell from the rest of the page (D7). Only an author sees the file, the line
 * and the column. Fences: `lib/studio/customScreenFrame.test.ts` and
 * `e2e/studio-custom-screen.spec.ts`.
 *
 * G16b-2 (task 5072). A draft screen names its `entry`, such as
 * `screens/Visits.tsx`, and the compile cache key holds it. `onResult` gets the
 * verdict of each compile of a live job, and never the output text.
 *
 * A frame that leaves its document is dead (L1a fix round, P1-1). The block
 * counts the `load` events of the frame (`lib/studio/frameWatch.ts`): a srcdoc
 * frame loads once. At the second load, or at the `left` event of the SDK, the
 * block stops the dispatcher, drops each later reply, unmounts the frame and shows
 * `frame_left`. Each frame gets its own dispatcher, and the dispatcher stops when
 * its frame goes (P1-2).
 *
 * A write (STU-L1c D2 to D6a). `cc.door.run` goes to `onAsk`, the ask handler of the
 * cell, which draws the one card outside the frame. With no `onAsk`, `door.run` gets
 * `door_refused` and opens no request. When the dispatcher stops, it aborts the open
 * ask, and the handler declines the request and spends nothing.
 *
 * A file (STU-FILE Q6, task 5775). `cc.door.pickFile` of the screen opens the picker of THIS page: a hidden
 * `<input type="file">` of the block (`lib/studio/filePick.ts`). The click in the frame lets the page open it
 * at once. With no activation, the block shows its own button under the frame, with the name of the app and
 * of the field (`pickWords`). After a cancel, no button shows until the next click in the frame.
 *
 * The beat (L1b D6). The SDK posts `beat` every 2 s, and the block checks each
 * second. A frame with no `beat` for longer than `BEAT_LIMIT_MS` dies the same way,
 * so it goes within 10 s of its last `beat`. While the tab is hidden the browser
 * slows the timers, so the block restarts the clock and kills nothing.
 */
import { Component, type ErrorInfo, type ReactNode, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import SandboxedHtml from "@/components/SandboxedHtml";
import Button from "@/components/ui/Button";
import StudioBlockState from "@/components/studio/StudioBlockState";
import {
  BridgeCallError,
  NO_ASK_REASON,
  type BridgeCall,
  type BridgeDispatcher,
  type CcConsoleEvent,
  type ScreenAskHandler,
  type ScreenDispatcher,
  buildScreenSdk,
  newBridgeNonce,
  screenDispatcher,
  useCcBridge,
} from "@/app/build/apps/lib/ccBridge";
import { useAccess } from "@/components/AccessProvider";
import { ScreenFactContext } from "@/components/studio/screenFact";
import { useStudioArtOn, useStudioCodeFirstOn, useStudioFileUploadOn, useStudioMapsOn, useStudioMapsPlaceOn, useStudioMapsRouteOn, useStudioScreenClickWritesOn } from "@/lib/shell/shellPrefs";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { newHiddenMemory, noteHidden } from "@/lib/studio/hiddenMemory";
import type { Rights } from "@/lib/studio/memberCan";
import { type PickOffer, type PickWords, createFramePicker, openPicker } from "@/lib/studio/filePick";
import { meOf, type ScreenMe } from "@/lib/studio/screenMe";
import { frameMarkup, screenIconNames } from "@/lib/studio/frameRuntime";
import { isTestDoor } from "@/lib/studio/sampleRows";
import { BEAT_CHECK_MS, createFrameWatch } from "@/lib/studio/frameWatch";
import { PAGE_HOST_MOVE, type PageHostMoveDetail } from "@/lib/shell/pageHost";
import type { ScreenCodeError, ScreenCompileOutcome, ScreenFiles } from "@/lib/studio/screenCompile";
import { RETRYABLE_SCREEN_ERRORS, SCREEN_ERRORS, screenFailureHint, screenViewerWords } from "@/lib/studio/screenErrors";

export interface CustomScreenProps {
  /** The id of the screen. The broker answers only a message that names it. */
  screenId: string;
  /** The source of the screen: each path to its text. `entry` holds the default export. */
  files: ScreenFiles;
  /** The file whose default export is the screen. Default: `index.tsx` (`SCREEN_ENTRY`). */
  entry?: string;
  /** The door of the viewer. Each `cc.door.read` of the screen runs on it. */
  door: StudioDataDoor;
  /** Opens an in-app href in this page, such as `router.push`. The broker passes nothing else. */
  onNavigate: (href: string) => void;
  /** The author of the screen sees the file, the line and the column of a failed compile. */
  author?: boolean;
  /** Each console error of the frame, for the author. */
  onConsoleEvent?: (e: CcConsoleEvent) => void;
  /** The verdict of each compile. A compile of an older job never reports. */
  onResult?: (outcome: ScreenCompileOutcome) => void;
  /** STU-CF-R2. The frame of the screen loaded its document once. The author check starts its quiet window here. */
  onReady?: () => void;
  /**
   * STU-CF-R3. The frame says what its first paint held: `painted` is true when `#root` holds text, and false for a
   * blank frame or a screen that threw while it drew. The line of the console never reaches `onConsoleEvent`.
   */
  onRendered?: (painted: boolean, note: string) => void;
  /** Task 5761. The frame opens each view (each tab) once and writes the faults it finds with `console.error`. For the author check only. */
  walkViews?: boolean;
  /**
   * STU-L1c D6a. The ask handler of the cell, for `cc.door.run`. With none, `door.run` gets
   * `door_refused` and opens no request. Only `CodeScreenCell` passes one.
   */
  onAsk?: ScreenAskHandler;
  /** SHARE-1f-2. What the member may write. With no `can` (the owner, or the flag off) the frame acts as before. */
  rights?: Rights;
  /**
   * STU-FILE Q6. The words of the button "Choose a file for <field> in <app>": the name of the app and the
   * label of a field, from the manifest that the page read. Never from the screen.
   */
  pickWords?: PickWords;
}

type ScreenState =
  | { phase: "compiling" }
  | { phase: "failed"; error: ScreenCodeError }
  | { phase: "ready"; html: string; icons: string[]; maps: boolean };

/** One compile: the inputs that start it. A state of an older job reads as compiling. */
interface ScreenJob {
  files: ScreenFiles;
  entry: string;
  screenId: string;
  nonce: string;
  /**
   * STU-CF-R4. The viewer for `cc.me`. A late session starts a new compile, so the frame holds the right member.
   * Only on the code-first fact (STU-LAND review P2 of PR 4156). Off, it is absent, and the SDK is main's.
   */
  me?: ScreenMe;
  /**
   * STU-LAND (task 5554). The `studio_code_first` fact of the org. Off, the frame is main's: main's SDK with no `cc.me`,
   * no CSS of the screen's own classes, main's icon list and a door with no `vet`. A flip starts a new compile.
   */
  codeFirst: boolean;
  /** STU-FILE. The org may also upload files (`studio_file_upload`). Off, the SDK has no file method. */
  uploads: boolean;
  /** STU-ART. The org has the graphics of an app (`studio_art`). Off, the SDK has no `cc.door.asset`. */
  art: boolean;
  /**
   * STU-MAPS MAPS-1a. The `studio_maps` fact, with the code-first fact. Off: the CSP is `FRAME_CSP`, `cc.maps` is
   * absent, and the compile refuses the two map imports. A flip starts a new compile and a new frame.
   */
  maps: boolean;
  /**
   * STU-MAPS MAPS-2 D6 (task 6250). The `studio_maps_route` fact, with `maps`. Off: `cc.maps.route` is absent and the
   * dispatcher has no route lane. A flip starts a new compile and a new frame.
   */
  mapsRoute: boolean;
  /**
   * STU-MAPS MAPS-3b D1 (task 6452). The `studio_maps_place` fact, with `maps` and with no need of `mapsRoute`. Off:
   * `cc.maps.place` is absent and the dispatcher has no place lane. A flip starts a new compile and a new frame.
   */
  mapsPlace: boolean;
  attempt: number;
  /** Task 5761. The author check walks each view of the screen. */
  walk: boolean;
}

/** The words of a failed screen. The code and its sentence come from `codeErrors.ts`. */
export function ScreenFailure({ error, author, onRetry }: { error: ScreenCodeError; author: boolean; onRetry: () => void }) {
  // A second try helps only for a fact of the time or the network, never of the source.
  const retryable = RETRYABLE_SCREEN_ERRORS.has(error.code);
  // L1d D2: the tile says what happened and who can act, in the words of the code. The author
  // reads the D1 message with the hint "The reason is below.", and the golden sentence under the tile.
  const words = screenViewerWords(error.code);
  return (
    <div data-screen-state="failed" data-screen-code={error.code} className="flex flex-col gap-2">
      <StudioBlockState
        shape="tile"
        noun="screen"
        loading={false}
        error={error.message}
        forbidden={false}
        rows={0}
        filtersActive={false}
        retryable={retryable}
        refusedHint={screenFailureHint(author)}
        errorWords={words ? { message: words.message, hint: author ? screenFailureHint(true) : words.hint } : undefined}
        onRetry={retryable ? onRetry : undefined}
      />
      {author ? (
        <div className="rounded-lg border border-border bg-card p-2 text-xs text-muted-foreground">
          <p>
            <span className="font-mono text-foreground">{error.code}</span>: {error.message}
          </p>
          {error.problems?.length ? (
            <ul className="mt-1 space-y-0.5 font-mono break-words" data-screen-problems="">
              {error.problems.slice(0, 10).map((p, i) => (
                <li key={i}>
                  {p.file}:{p.line}:{p.column} {p.text}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/**
 * The stable dispatcher that the bridge holds, over the dispatcher of the frame
 * that is live now. `dispose` stops that one, so `useCcBridge` and a dead frame
 * both stop its queue.
 */
function createDispatcherSlot() {
  let current: ScreenDispatcher | null = null;
  const dispatcher: BridgeDispatcher = Object.assign(
    (call: BridgeCall) => (current ? current(call) : Promise.reject(new Error("The screen is not ready."))),
    { dispose: () => current?.dispose() },
  );
  return {
    dispatcher,
    set: (d: ScreenDispatcher) => {
      current = d;
    },
    clear: (d: ScreenDispatcher) => {
      if (current === d) current = null;
    },
    dispose: () => current?.dispose(),
  };
}

/**
 * The door with no `vet` (STU-LAND, task 5554). Each other member stays, with its own `this`, so the door of an org off
 * the code-first fact answers an unknown action as on main.
 */
export function withoutVet(door: StudioDataDoor): StudioDataDoor {
  if (!door.vet) return door;
  // A new object over the door: each member resolves on the door, and an own `vet` of undefined hides its vet. It is
  // defined, not assigned, so it works on a frozen door too, where an assignment or a hiding Proxy would throw.
  return Object.defineProperty(Object.create(door) as StudioDataDoor, "vet", { value: undefined, enumerable: true });
}

export default function CustomScreen({ screenId, files, entry = "index.tsx", door, onNavigate, author = false, onConsoleEvent, onResult, onReady, onRendered, onAsk, rights, walkViews = false, pickWords }: CustomScreenProps) {
  const [nonce, setNonce] = useState(newBridgeNonce);
  const [attempt, setAttempt] = useState(0);
  // STU-CF-R4: a preview door gives its sample member. The real door has none, so the member is the session.
  const { access } = useAccess();
  const sessionEmail = door.me ? door.me.email : access.email;
  const sessionName = door.me ? door.me.name : "";
  const me = useMemo<ScreenMe>(
    () => (door.me ? { email: sessionEmail, name: sessionName } : meOf(sessionEmail)),
    [door.me, sessionEmail, sessionName],
  );
  const codeFirst = useStudioCodeFirstOn();
  // STU-LAND review P2 of PR 4156: the viewer is in the job only on the fact, so a frame off it does not
  // reload when the access of the member resolves.
  const frameMe = codeFirst ? me : undefined;
  // STU-FILE: the file methods of the screen, for an org on STUDIO_FILE_UPLOAD_ORGS too.
  const fileUpload = useStudioFileUploadOn();
  // Task 6001: a file upload reaches the outside, so the test view has no picker and no file method.
  const uploads = codeFirst && fileUpload && !isTestDoor(door);
  // STU-ART: a read of a picture of the app itself, so the test view shows it too.
  const artFact = useStudioArtOn();
  const art = codeFirst && artFact;
  // STU-L1e (task 6191): a real click on Save stores a create or an update at once, for an org on
  // STUDIO_SCREEN_CLICK_WRITES_ORGS. A test door writes on memory anyway, so it takes no click path.
  const clickWrites = useStudioScreenClickWritesOn() && !isTestDoor(door);
  // STU-MAPS MAPS-1a D1: the map imports need the curated libraries, so the fact counts only with the code-first fact.
  // A tile holds no data of the org, so the test door of the preview gets the lane too (D7).
  const mapsFact = useStudioMapsOn();
  const maps = codeFirst && mapsFact;
  const mapsRouteFact = useStudioMapsRouteOn();
  const mapsRoute = maps && mapsRouteFact;
  const mapsPlaceFact = useStudioMapsPlaceOn();
  const mapsPlace = maps && mapsPlaceFact;
  const job = useMemo<ScreenJob>(() => ({ files, entry, screenId, nonce, me: frameMe, codeFirst, uploads, art, maps, mapsRoute, mapsPlace, attempt, walk: walkViews }),
    [files, entry, screenId, nonce, frameMe, codeFirst, uploads, art, maps, mapsRoute, mapsPlace, attempt, walkViews]);
  // STU-LAND (task 5554): off the code-first fact the bridge gets the door with no `vet`, so an unknown action takes
  // main's path (the door answers it) and never the loud refusal of STU-CF-R3.
  const bridgeDoor = useMemo(() => (codeFirst ? door : withoutVet(door)), [codeFirst, door]);
  // The callback of the render that started a job. A layout effect sets it before the compile effect runs.
  const resultRef = useRef(onResult);
  useLayoutEffect(() => {
    resultRef.current = onResult;
  });
  const [done, setDone] = useState<{ job: ScreenJob; state: ScreenState } | null>(null);
  const state: ScreenState = done && done.job === job ? done.state : { phase: "compiling" };
  const frameRef = useRef<HTMLIFrameElement | null>(null);
  // One watch for the block. A dead frame stays dead, so the bridge never answers it again.
  // STU-LAND review P0d of PR 4156: the longer first load and the grace of a shown tab only on the fact.
  const watch = useMemo(() => createFrameWatch({ codeFirst }), [codeFirst]);
  const [deadJob, setDeadJob] = useState<ScreenJob | null>(null);
  // Task 5566: the frame that the shell moved with a plain move, in a browser with no `moveBefore`
  // (`lib/shell/pageHost.ts`). The browser reloads it, so its `left` and its second `load` are the move and not an
  // escape. The block takes a NEW nonce, so it compiles and mounts a fresh frame, and a late `left` of the moved
  // frame names the old nonce, which the bridge refuses (PR 4764 review P1: `acceptsFrameLeft` checks the nonce, not
  // the source). The bridge never answers the moved frame again.
  const movedRef = useRef<HTMLIFrameElement | null>(null);
  const getFrame = useCallback(() => {
    const f = frameRef.current;
    return f && !watch.isDead(f) && f !== movedRef.current ? f : null;
  }, [watch]);
  useEffect(() => {
    const onMove = (e: Event) => {
      const f = frameRef.current;
      const host = (e as CustomEvent<PageHostMoveDetail>).detail?.host;
      if (!f || !host || !host.contains(f) || watch.isDead(f)) return;
      movedRef.current = f;
      setNonce(newBridgeNonce());
    };
    window.addEventListener(PAGE_HOST_MOVE, onMove);
    return () => window.removeEventListener(PAGE_HOST_MOVE, onMove);
  }, [watch]);
  const navRef = useRef(onNavigate);
  // One dispatcher for each frame, so the limits of the frame hold across renders,
  // and a queued read of a frame that went never runs.
  const [slot] = useState(createDispatcherSlot);
  // Task 6001: the host may want to know whether the frame runs (the Studio IDE). With no host, nobody is told.
  const tell = useContext(ScreenFactContext);
  const tellRef = useRef(tell);
  useEffect(() => {
    tellRef.current = tell;
  });
  // STU-L1c: the latest ask handler. Only whether one exists makes a new dispatcher.
  const askRef = useRef(onAsk);
  const canAsk = !!onAsk;
  // STU-FILE Q6: the hidden input of the picker, the fallback button, and the words of the button.
  const pickInput = useRef<HTMLInputElement | null>(null);
  const [offer, setOffer] = useState<PickOffer | null>(null);
  const wordsRef = useRef(pickWords);
  // A ref: a focus read of the package gives a new `can`, and a new dispatcher would start the counts of the frame again.
  const rightsRef = useRef(rights);
  // SHARE-1f-2: what the document of the frame could not show. A job makes one document, so only a new job clears it. A new
  // door makes a new dispatcher, and the document stays with its old records.
  const hiddenRef = useRef<{ job: ScreenJob | null; seen: ReturnType<typeof newHiddenMemory> }>({ job: null, seen: newHiddenMemory() });
  useEffect(() => {
    navRef.current = onNavigate;
    askRef.current = onAsk;
    wordsRef.current = pickWords;
    rightsRef.current = rights;
    noteHidden(hiddenRef.current.seen, rights);
  });
  const frameJob = state.phase === "ready" ? job : null;
  // A layout effect: the dispatcher exists before the srcdoc of the frame can run.
  useLayoutEffect(() => {
    if (!frameJob) return;
    if (hiddenRef.current.job !== frameJob) hiddenRef.current = { job: frameJob, seen: newHiddenMemory() };
    const ask: ScreenAskHandler | undefined = canAsk
      ? (action, args, gone, clicked) => {
          const handler = askRef.current;
          return handler ? handler(action, args, gone, clicked) : Promise.reject(new BridgeCallError("door_refused", NO_ASK_REASON));
        }
      : undefined;
    // Task 6001: a write of a test door runs on memory at once, so the count of asks for each frame does not apply.
    const limits = isTestDoor(bridgeDoor) ? { asks_per_mount: Number.MAX_SAFE_INTEGER } : undefined;
    // STU-FILE Q6: off STUDIO_FILE_UPLOAD_ORGS there is no picker, and the SDK of the frame has no file method.
    const picker = uploads
      ? createFramePicker({
          input: () => pickInput.current,
          open: openPicker,
          offer: setOffer,
          words: () => wordsRef.current,
        })
      : undefined;
    // STU-MAPS MAPS-1a D4: the map lane and the credit opener, for an org with the `studio_maps` fact only.
    // STU-MAPS MAPS-2 D6: the route lane, with the `studio_maps_route` fact only. The door of the page answers it.
    // STU-MAPS MAPS-3b D3: the place lane, with the `studio_maps_place` fact only.
    const d = screenDispatcher({ door: bridgeDoor, navigate: (href) => navRef.current(href), ask, picker, limits, clickWrites, rights: () => rightsRef.current, hidden: hiddenRef.current.seen, maps: frameJob.maps, mapsRoute: frameJob.mapsRoute, mapsPlace: frameJob.mapsPlace });
    slot.set(d);
    return () => {
      d.dispose();
      slot.clear(d);
      setOffer(null);
    };
  }, [bridgeDoor, frameJob, slot, canAsk, uploads, clickWrites]);
  const die = () => {
    slot.dispose();
    setDeadJob(job);
    tellRef.current?.({ kind: "dead" });
  };
  const readyRef = useRef(onReady);
  useEffect(() => {
    readyRef.current = onReady;
  });
  const onFrameLoad = (frame: HTMLIFrameElement) => {
    // Task 5566: the reload of a moved frame. A fresh frame takes its place.
    if (frame === movedRef.current) return;
    if (watch.load(frame)) die();
    else {
      readyRef.current?.();
      tellRef.current?.({ kind: "loaded" });
    }
  };
  const onFrameLeft = () => {
    const f = frameRef.current;
    if (f && f !== movedRef.current && watch.left(f)) die();
  };
  const onFrameBeat = () => {
    const f = frameRef.current;
    if (f) watch.beat(f, Date.now());
  };
  const renderedRef = useRef(onRendered);
  useEffect(() => {
    renderedRef.current = onRendered;
  });
  const onFrameConsole = useCallback(
    (e: CcConsoleEvent) => {
      if (e.level === "render") {
        const painted = e.message.startsWith("painted");
        const note = e.message.replace(/^(painted|blank):?\s*/, "");
        // Task 6001: a late "drawn" is for the bar of the editor only. The check keeps its first, strict report.
        if (painted && note === "drawn") {
          tellRef.current?.({ kind: "painted", painted: true });
          return;
        }
        renderedRef.current?.(painted, note);
        tellRef.current?.({ kind: "painted", painted });
        return;
      }
      onConsoleEvent?.(e);
    },
    [onConsoleEvent],
  );
  useCcBridge(screenId, { mode: "live", nonce, getFrame, dispatcher: slot.dispatcher, onConsoleEvent: onFrameConsole, onFrameLeft, onFrameBeat });
  // L1b D6: a frame that stops its beat goes, and its queue stops with it.
  const liveJob = frameJob && deadJob !== frameJob ? frameJob : null;
  useEffect(() => {
    if (!liveJob) return;
    // The clock starts at the mount, so a frame that moves before its first load still goes.
    if (frameRef.current) watch.mount(frameRef.current, Date.now());
    const timer = setInterval(() => {
      const f = frameRef.current;
      if (!f || f === movedRef.current) return;
      const now = Date.now();
      watch.mount(f, now);
      if (typeof document !== "undefined" && document.hidden) {
        watch.rest(f, now);
      } else if (watch.stale(f, now)) {
        slot.dispose();
        setDeadJob(liveJob);
        tellRef.current?.({ kind: "dead" });
      }
    }, BEAT_CHECK_MS);
    // STU-CF-R2: a tab that shows again gives the frame a grace window to beat, because the browser throttled
    // its timers while the tab was hidden.
    // Off the code-first fact the page adds no listener, as on main.
    const onVisible = () => {
      const f = frameRef.current;
      if (f && typeof document !== "undefined" && !document.hidden) watch.resume(f, Date.now());
    };
    if (liveJob.codeFirst) document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      if (liveJob.codeFirst) document.removeEventListener("visibilitychange", onVisible);
    };
  }, [liveJob, watch, slot]);

  useEffect(() => {
    let live = true;
    const { files, entry, screenId, nonce } = job;
    const report = resultRef.current;
    const setState = (next: ScreenState) => {
      if (live) setDone({ job, state: next });
    };
    const tell = (compiler: string, runtime: string | null, error: ScreenCodeError | null) => {
      if (live) report?.({ entry, compiler, runtime, error });
    };
    (async () => {
      // The compiler loads only when a code block mounts (D2).
      const mod = await import("@/lib/studio/screenCompile");
      let runtime;
      try {
        // STU-LAND review P0b of PR 4156: off the code-first fact the frame reads main's sheet.
        runtime = await mod.loadScreenRuntime(undefined, job.codeFirst);
      } catch (err) {
        // A load failure is not a fact of the source: the viewer gets a second try (P2-1).
        const text = err instanceof Error ? err.message : String(err);
        const error = mod.codeError("compiler_unavailable", [{ file: entry, line: 1, column: 1, text }]);
        tell(mod.COMPILER_VERSION, null, error);
        setState({ phase: "failed", error });
        return;
      }
      const result = await mod.screenCompiler().compile(files, runtime.version, entry, job.codeFirst, job.maps);
      tell(mod.COMPILER_VERSION, runtime.version, result.ok ? null : result.error);
      if (!result.ok) {
        setState({ phase: "failed", error: result.error });
        return;
      }
      // STU-CF-R1: the curated libraries that the screen imports. The parent reads each file from the
      // app origin (the frame has no network) and inlines it between the runtime and the screen code.
      let vendorJs: string[];
      try {
        vendorJs = await mod.loadScreenVendors(result.vendors);
      } catch (err) {
        const text = err instanceof Error ? err.message : String(err);
        const error = mod.codeError("compiler_unavailable", [{ file: entry, line: 1, column: 1, text }]);
        tell(mod.COMPILER_VERSION, runtime.version, error);
        setState({ phase: "failed", error });
        return;
      }
      // STU-LAND (task 5554): the CSS of the screen's own classes is for a code-first org. Off, the frame holds the
      // kit CSS only, as on main, so a live screen with a class outside the kit draws as it did.
      const css = job.codeFirst && result.css ? `${runtime.css}\n${result.css}` : runtime.css;
      const html = buildScreenSdk({ slug: screenId, nonce, me: job.me, codeFirst: job.codeFirst, walk: job.walk, uploads: job.uploads, maps: job.maps, mapsRoute: job.mapsRoute, mapsPlace: job.mapsPlace, art: job.art })
        + frameMarkup([runtime.js, ...vendorJs, result.js], css);
      // MAPS-1a D3: a screen that imports the map part gets its icons too.
      const mapIcons = job.maps && result.vendors.includes("@cc/ui/maps");
      setState({ phase: "ready", html, icons: screenIconNames(files, job.codeFirst, mapIcons), maps: job.maps });
    })();
    return () => {
      live = false;
    };
  }, [job]);

  if (state.phase === "failed") {
    return <ScreenFailure error={state.error} author={author} onRetry={() => setAttempt((n) => n + 1)} />;
  }
  if (state.phase === "ready" && deadJob === job) {
    // No Retry: the same code would leave the frame again.
    return <ScreenFailure error={{ code: "frame_left", message: SCREEN_ERRORS.frame_left }} author={author} onRetry={() => undefined} />;
  }
  if (state.phase === "compiling") {
    return (
      <div data-screen-state="compiling">
        <StudioBlockState shape="tile" noun="screen" loading error={null} forbidden={false} rows={0} filtersActive={false} />
      </div>
    );
  }
  return (
    <div data-screen-state="ready" data-screen-id={screenId}>
      <SandboxedHtml key={state.html} html={state.html} kind="screen" maps={state.maps} iconNames={state.icons} iframeRef={frameRef} onFrameLoad={onFrameLoad} />
      {/* STU-FILE Q6: the picker of this page. The frame never holds it. */}
      {uploads ? <input ref={pickInput} type="file" tabIndex={-1} aria-hidden="true" className="sr-only" data-screen-pick-input="" /> : null}
      {uploads && offer ? (
        <div data-screen-pick="" className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card px-3 py-2">
          <span className="text-xs text-muted-foreground">The screen asks for a file.</span>
          <Button size="sm" variant="secondary" icon="Paperclip" onClick={() => offer.choose()}>
            {offer.label}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

interface BoundaryProps {
  children: ReactNode;
  /** What the cell holds, in the plural and in lower case. */
  noun?: string;
}

/**
 * The boundary of one cell of a page (D7). A cell that throws while it draws
 * shows the error state of the kit, and each other cell still draws.
 */
export class ScreenCellBoundary extends Component<BoundaryProps, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }
  componentDidCatch(err: unknown, info: ErrorInfo): void {
    console.error(err, info.componentStack ?? "");
  }
  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div data-screen-state="crashed">
        <StudioBlockState
          shape="tile"
          noun={this.props.noun ?? "screen"}
          loading={false}
          error="The cell stopped."
          forbidden={false}
          rows={0}
          filtersActive={false}
          retryable={false}
          refusedHint={screenFailureHint(false)}
        />
      </div>
    );
  }
}
