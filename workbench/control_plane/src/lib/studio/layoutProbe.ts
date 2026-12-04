/**
 * LOOK-4b-2. The browser run of the layout report (studio_layouts.md §11.6).
 *
 * `runLayoutReport` opens the first page of the app in a hidden same-origin frame at 390 px, then at
 * desktop width. A frame gives a true viewport, so the media queries of the page answer as they do
 * on a phone. It measures each page with `fromDom` and a `Measure`, and builds the `LayoutReport`.
 *
 * The block renderer has no empty-state probe. A second render path would drift from the real one.
 * So `empty_states_probed` stays false, and check 6 reads `not_measured` until a probe exists.
 *
 * It runs only in the browser of a member who asks for it with `?layout_report=1`. It draws nothing.
 * It sends nothing and takes no image (D127.2). LOOK-4c carries the report to Mira.
 */
import {
  browserMeasure, buildLayoutReport, buildViewportReport, fromDom,
  type LayoutReport, type Measure,
} from "./layoutReport";

export const MOBILE_WIDTH = 390;
export const DESKTOP_WIDTH = 1280;
/** The query key that asks for a report. The frame URL drops it, so a frame never opens a frame. */
export const PROBE_PARAM = "layout_report";

/** A page that the browser has opened at one width. `dispose` removes it. */
export interface OpenPage { root: Element; dispose: () => void }

export async function runLayoutReport(
  open: (width: number) => Promise<OpenPage>,
  measure: Measure = browserMeasure,
): Promise<LayoutReport> {
  const one = async (width: number) => {
    const page = await open(width);
    try {
      return buildViewportReport(fromDom(page.root), measure, null);
    } finally {
      page.dispose();
    }
  };
  const mobile = await one(MOBILE_WIDTH);
  const desktop = await one(DESKTOP_WIDTH);
  return buildLayoutReport(mobile, desktop);
}

/** True when the URL of the member asks for the report. */
export const probeRequested = (search: string): boolean => new URLSearchParams(search).get(PROBE_PARAM) === "1";

/** The URL of the frame: the same page with no probe key. */
export function frameUrl(href: string): string {
  const u = new URL(href);
  u.searchParams.delete(PROBE_PARAM);
  return u.toString();
}

const POLL_MS = 250;
const STABLE_POLLS = 3;
const TIMEOUT_MS = 20_000;

/** The real opener: a hidden frame of the same page at `width`.
 * The root is the page body of the app (`data-page-scroller`), so the sidebar and the app bar of the shell stay out of the report. It waits until the text holds still. */
export function openFrame(width: number, href: string = window.location.href): Promise<OpenPage> {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.tabIndex = -1;
  frame.style.cssText = `position:fixed;left:-20000px;top:0;width:${width}px;height:900px;border:0;visibility:hidden`;
  frame.src = frameUrl(href);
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
      if (root && stable >= STABLE_POLLS) return resolve({ root, dispose });
      if (Date.now() - started > TIMEOUT_MS) {
        dispose();
        return reject(new Error("The page did not settle."));
      }
      setTimeout(tick, POLL_MS);
    };
    setTimeout(tick, POLL_MS);
  });
}
