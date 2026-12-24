/**
 * LOOK-4b-2. The browser run of the layout report (studio_layouts.md §11.6).
 *
 * `runLayoutReport` opens the first page of the app in a hidden same-origin frame at 390 px, then at
 * desktop width. A frame gives a true viewport, so the media queries of the page answer as they do
 * on a phone. It measures each page with `fromDom` and a `Measure`, and builds the `LayoutReport`.
 *
 * LOOK-4b-3. At each width it opens the page a second time with `?layout_probe=empty`. The app
 * frame then reads through `emptyDoor`, so each view draws its own empty state on its normal path,
 * with no rows. `emptyProbes` finds those states, and the report sets `empty_states_probed` true.
 * If the empty pass fails, the flag stays false and check 6 reads `not_measured`.
 *
 * It runs only in the browser of a member who asks for it with `?layout_report=1`. It draws nothing
 * and takes no image (D127.2).
 *
 * LOOK-4c-2. `probeAndSend` sends the report of the first page of the owner draft to the gateway
 * (`sendLayoutReport` of `realDoor.ts`). Each frame gives the `manifest_hash` of the manifest that it
 * drew (`DRAFT_HASH_ATTR`). It sends only when each frame gave the same hash.
 */
import type { StudioDataDoor } from "./dataDoor";
import {
  browserMeasure, buildLayoutReport, buildViewportReport, emptyProbes, fromDom, hasViewMark,
  type EmptyProbe, type LayoutReport, type Measure,
} from "./layoutReport";

export const MOBILE_WIDTH = 390;
export const DESKTOP_WIDTH = 1280;
/** The query key that asks for a report. The frame URL drops it, so a frame never opens a frame. */
export const PROBE_PARAM = "layout_report";
/** The query key of the empty pass. Only the probe sets it, on the URL of its own frame. */
export const EMPTY_PARAM = "layout_probe";
export const EMPTY_VALUE = "empty";
/**
 * The query key of each frame of the probe (STU-RUN-2, task 6019): draw the DRAFT. The page of an app draws the
 * published version, and the report is about the draft. The page honours it in a frame only, and it draws the draft
 * on sample rows, so no draft meets a real record.
 */
export const DRAFT_PARAM = "layout_draft";

/** A page that the browser has opened at one width. `dispose` removes it. */
export interface OpenPage { root: Element; dispose: () => void; hash?: string | null }
/** Open the page at `width`. With `empty` true, each view draws with no rows. */
export type PageOpener = (width: number, empty?: boolean) => Promise<OpenPage>;

export async function runLayoutReport(
  open: PageOpener,
  measure: Measure = browserMeasure,
  seen?: (hash: string | null) => void,
): Promise<LayoutReport> {
  // The empty states of one width, or null when the empty pass failed. Null keeps the flag false.
  const empties = async (width: number): Promise<EmptyProbe[] | null> => {
    let page: OpenPage;
    try {
      page = await open(width, true);
    } catch {
      return null;
    }
    seen?.(page.hash ?? null);
    try {
      const tree = fromDom(page.root);
      // A frame with no marked view opened no empty state. Null keeps check 6 at not_measured.
      return hasViewMark(tree) ? emptyProbes(tree) : null;
    } catch {
      return null;
    } finally {
      page.dispose();
    }
  };
  const one = async (width: number) => {
    const found = await empties(width);
    const page = await open(width);
    seen?.(page.hash ?? null);
    try {
      return buildViewportReport(fromDom(page.root), measure, found);
    } finally {
      page.dispose();
    }
  };
  const mobile = await one(MOBILE_WIDTH);
  const desktop = await one(DESKTOP_WIDTH);
  return buildLayoutReport(mobile, desktop);
}

/**
 * True when the app frame must draw the empty pass. The probe sets the key on the URL of its own
 * hidden frame, so a page at the top of the window never honours it (`framed` false). A member
 * cannot hide the rows of a page that they read with it.
 */
export function emptyProbeOn(search: string, framed: boolean): boolean {
  return framed && new URLSearchParams(search).get(EMPTY_PARAM) === EMPTY_VALUE;
}

/** True when the page must draw the draft for the probe. Only a hidden frame honours it (`framed` true). */
export function draftProbeOn(search: string, framed: boolean): boolean {
  return framed && new URLSearchParams(search).get(DRAFT_PARAM) === "1";
}

/**
 * The door of the empty pass. Each read gives no rows, so each view takes its normal empty path.
 * The scope differs, so no cache key of the real door holds an empty answer. It runs no action.
 */
export function emptyDoor(door: StudioDataDoor): StudioDataDoor {
  return {
    scope: `${door.scope}:${EMPTY_PARAM}`,
    read: async () => [],
    run: async () => ({ ok: false, message: "The layout probe changes nothing." }),
  };
}

/** True when the URL of the member asks for the report. */
export const probeRequested = (search: string): boolean => new URLSearchParams(search).get(PROBE_PARAM) === "1";

/** The attribute that carries the `manifest_hash` of the drawn draft (`components/studio/LayoutProbe.tsx`). */
export const DRAFT_HASH_ATTR = "data-studio-draft-hash";

/** The hash of the draft that a frame drew, or null: a viewer, or a page with no package yet. */
export function frameHash(doc: Pick<Document, "querySelector">): string | null {
  return doc.querySelector(`[${DRAFT_HASH_ATTR}]`)?.getAttribute(DRAFT_HASH_ATTR) || null;
}

/** The query keys that leave the first page as it is. */
const FIRST_PAGE_KEYS: ReadonlySet<string> = new Set(["pkg", "object", "scope", PROBE_PARAM]);

/**
 * The package whose first page the URL shows, or null. Another key, such as `page`, `floor` or a
 * filter, draws another page or view, and the gateway keeps only the report of the first page.
 */
export function firstPagePackage(href: string): string | null {
  const q = new URL(href).searchParams;
  return [...q.keys()].every((k) => FIRST_PAGE_KEYS.has(k)) ? q.get("pkg") : null;
}

export interface ProbeRun {
  /** The URL of the member when the probe started. Each frame opens this one. */
  href: string;
  open: PageOpener;
  send: (pkg: string, basedOn: string, report: LayoutReport) => Promise<unknown>;
  onReport: (report: LayoutReport) => void;
  onError: (error: unknown) => void;
  /** False after the page left, or after a newer run took over. */
  alive: () => boolean;
  measure?: Measure;
}

/**
 * Measure, give the report to the page, then send it once. A hash that is missing, or that differs
 * between two frames, sends nothing: the draft changed during the run, or the member is no owner.
 * A failed send is silent.
 */
export async function probeAndSend(run: ProbeRun): Promise<void> {
  const hashes = new Set<string | null>();
  let report: LayoutReport;
  try {
    report = await runLayoutReport(run.open, run.measure, (h) => hashes.add(h));
  } catch (error) {
    if (run.alive()) run.onError(error);
    return;
  }
  if (!run.alive()) return;
  run.onReport(report);
  const pkg = firstPagePackage(run.href);
  const [basedOn] = hashes;
  if (!pkg || hashes.size !== 1 || !basedOn) return;
  try {
    await run.send(pkg, basedOn, report);
  } catch {
    // The report is an aid to Mira. The member reads nothing about it.
  }
}

/** The URL of the frame: the same page with no probe key. The empty pass adds its own key. */
export function frameUrl(href: string, empty = false): string {
  const u = new URL(href);
  u.searchParams.delete(PROBE_PARAM);
  u.searchParams.delete(EMPTY_PARAM);
  u.searchParams.set(DRAFT_PARAM, "1");
  if (empty) u.searchParams.set(EMPTY_PARAM, EMPTY_VALUE);
  return u.toString();
}

const POLL_MS = 250;
const STABLE_POLLS = 3;
const TIMEOUT_MS = 20_000;

/** The real opener: a hidden frame of the same page at `width`.
 * The root is the page body of the app (`data-page-scroller`), so the sidebar and the app bar of the shell stay out of the report. It waits until the text holds still. */
export function openFrame(width: number, empty = false, href: string = window.location.href): Promise<OpenPage> {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.tabIndex = -1;
  frame.style.cssText = `position:fixed;left:-20000px;top:0;width:${width}px;height:900px;border:0;visibility:hidden`;
  frame.src = frameUrl(href, empty);
  document.body.appendChild(frame);
  const dispose = () => frame.remove();
  return new Promise((resolve, reject) => {
    const started = Date.now();
    let last = "";
    let stable = 0;
    const tick = () => {
      const doc = frame.contentDocument;
      const root = doc?.querySelector("[data-page-scroller]") ?? doc?.querySelector("main") ?? doc?.body ?? null;
      const text = root?.textContent?.trim() ?? "";
      const busy = !!doc?.querySelector("[aria-busy='true']");
      stable = text !== "" && !busy && text === last ? stable + 1 : 0;
      last = text;
      if (doc && root && stable >= STABLE_POLLS) return resolve({ root, dispose, hash: frameHash(doc) });
      if (Date.now() - started > TIMEOUT_MS) {
        dispose();
        return reject(new Error("The page did not settle."));
      }
      setTimeout(tick, POLL_MS);
    };
    setTimeout(tick, POLL_MS);
  });
}
