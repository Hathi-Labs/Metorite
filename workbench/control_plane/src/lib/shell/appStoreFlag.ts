/**
 * The flag and the open request of the app store (STORE-1, task 5573,
 * `navigation_shell.md` §3.2d, `ai_studio.md` §6.8).
 *
 * With `NEXT_PUBLIC_STUDIO_STORE=1` at build time, All apps is the one app
 * store. Off, the launcher and `/studio` draw what they drew before. The
 * launcher stays the one launcher: a page asks the shell to open it, and the
 * page never draws a second one.
 *
 * This file stays light. The sidebar loads it on every page, so it imports
 * nothing (`shellImports.test.ts`).
 *
 * Turning the flag on in production is the `enforcement-flip` act, after the
 * owner approves the captures.
 */

/** Whether All apps draws the app store in this browser. */
export function appStoreOn(): boolean {
  // The literal member expression, the one form Next inlines (publicFlags.test.ts).
  if (process.env.NEXT_PUBLIC_STUDIO_STORE === "1") return true;
  // ⚠️ Development and test builds ONLY: `localStorage["cc-studio-store"] = "1"`.
  if (process.env.NODE_ENV !== "production") {
    try {
      return typeof localStorage !== "undefined" && localStorage.getItem("cc-studio-store") === "1";
    } catch {
      return false;
    }
  }
  return false;
}

/** The window event that asks the shell to open All apps as the store. */
export const APP_STORE_OPEN_EVENT = "cc-app-store-open";

/** The detail of the event. A shell that opens the store sets `opened`. */
export interface AppStoreOpenDetail {
  opened: boolean;
  /** The store section to show first, such as "aroh". */
  section?: string;
}

/**
 * Ask the shell to open the store. True when a shell opened it. The desktop
 * sidebar and the phone bar each listen, and only one of them is mounted.
 */
export function openAppStore(
  target: EventTarget | undefined = typeof window === "undefined" ? undefined : window,
  section?: string,
): boolean {
  if (!target) return false;
  const detail: AppStoreOpenDetail = { opened: false, ...(section ? { section } : {}) };
  target.dispatchEvent(new CustomEvent<AppStoreOpenDetail>(APP_STORE_OPEN_EVENT, { detail }));
  return detail.opened;
}

/**
 * The listener half, for the one place that owns the launcher. It opens only
 * while the store is on, so a page with the flag off changes nothing.
 */
export function listenForAppStore(open: (section?: string) => void, target: EventTarget = window): () => void {
  const h = (e: Event) => {
    if (!appStoreOn()) return;
    const d = (e as CustomEvent<AppStoreOpenDetail>).detail;
    if (d) d.opened = true;
    open(d?.section);
  };
  target.addEventListener(APP_STORE_OPEN_EVENT, h);
  return () => target.removeEventListener(APP_STORE_OPEN_EVENT, h);
}
