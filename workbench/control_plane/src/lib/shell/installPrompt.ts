import { productName } from "@/lib/brand";

/**
 * Install-to-home-screen, the rules without the screen.
 *
 * Android Chrome fires `beforeinstallprompt` when the manifest qualifies. iPhone
 * Safari has no such event and no install API, so the only help is words: Share,
 * then Add to Home Screen. `InstallNudge.tsx` shows both. This file decides
 * WHEN, and it touches no React, so `installPrompt.test.ts` can read every rule.
 */

export type InstallPlatform = "android" | "ios" | "ios-webview" | "other";

/** Visits from a WhatsApp link before the install offer shows (WN-9). */
export const NUDGE_VISITS = 3;
export const VISITS_KEY = "metorite:nudge-visits";
/** Set for the tab that a WhatsApp link opened. */
export const FROM_NUDGE_KEY = "metorite:from-nudge";
/** The "open it in Safari" hint has its own rest, so it uses up no offer. */
export const BROWSER_DISMISS_KEY = "metorite:open-browser-hint-dismissed-at";

/** A member who dismisses the hint is not asked again for this long. */
export const DISMISS_MS = 30 * 24 * 60 * 60 * 1000;

export const DISMISS_KEY = "metorite:install-nudge-dismissed-at";

/**
 * Which platform the page runs on. An iPad asks for the desktop site and says
 * "Macintosh", so a Mac that has a touch screen is an iPad. An in-app browser
 * (Facebook, Instagram, LinkedIn…) has no Share → Add to Home Screen, so it
 * gets no install offer. `inAppBrowser` gives it the hint to open Safari or Chrome.
 */
export function detectPlatform(ua: string, maxTouchPoints = 0): InstallPlatform {
  const iosUa = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && maxTouchPoints > 1);
  if (iosUa) {
    return /FBAN|FBAV|Instagram|Line\/|LinkedInApp|Twitter|MicroMessenger|GSA\//.test(ua)
      ? "ios-webview"
      : "ios";
  }
  if (/Android/.test(ua)) {
    // An Android WebView ("; wv)") cannot install a site either.
    return /; wv\)/.test(ua) ? "other" : "android";
  }
  return "other";
}

/**
 * True inside the browser of an app such as WhatsApp. An Android WebView says
 * "; wv)". A web view on an iPhone leaves out "Safari/", and Safari never does.
 * ⚠️ WhatsApp can also open a real Safari sheet or a Chrome tab. Those look
 * like the browser, and they can install, so they get the install offer. An
 * installed iPhone app leaves out "Safari/" too: ask `isStandalone` first.
 */
export function inAppBrowser(ua: string, maxTouchPoints = 0): "android" | "ios" | null {
  if (/Android/.test(ua)) return /; wv\)/.test(ua) ? "android" : null;
  const kind = detectPlatform(ua, maxTouchPoints);
  if (kind === "ios-webview") return "ios";
  return kind === "ios" && !/Safari\//.test(ua) ? "ios" : null;
}

function count(store: Pick<Storage, "getItem"> | undefined): number {
  const n = Number(store?.getItem(VISITS_KEY) ?? 0);
  return Number.isInteger(n) && n > 0 ? n : 0;
}

/** The store of the browser, or nothing when it is blocked. */
export function storageOf(name: "localStorage" | "sessionStorage"): Storage | undefined {
  try {
    return window[name];
  } catch {
    return undefined;
  }
}

/**
 * True when the address is the link of a WhatsApp message, or the sign-in that
 * it led to (`proxy.ts` keeps the link in `callbackUrl`). In the browser of
 * WhatsApp a member can stop at the sign-in, so the hint must show there too.
 */
export function isNudgeAddress(pathname: string, search: string): boolean {
  if (pathname === "/open") return true;
  return pathname === "/signin" && (new URLSearchParams(search).get("callbackUrl") ?? "").startsWith("/open?");
}

/** Mark the tab that a WhatsApp link opened (WN-9), before the item opens. */
export function markNudgeTab(tab: Pick<Storage, "setItem"> | undefined): void {
  try {
    tab?.setItem(FROM_NUDGE_KEY, "1");
  } catch {
    /* no mark, so the offer shows as in each other tab */
  }
}

/** Count one visit from a WhatsApp link. */
export function rememberNudgeVisit(
  store: Pick<Storage, "getItem" | "setItem"> | undefined,
): void {
  try {
    store?.setItem(VISITS_KEY, String(count(store) + 1));
  } catch {
    /* nothing to count in */
  }
}

/** True in a tab that a WhatsApp link opened. */
export function fromNudge(tab: Pick<Storage, "getItem"> | undefined): boolean {
  try {
    return tab?.getItem(FROM_NUDGE_KEY) === "1";
  } catch {
    return false;
  }
}

/** A tab from a WhatsApp link waits for the third visit. Each other tab offers as before. */
export function offerIsDue(
  store: Pick<Storage, "getItem"> | undefined,
  tab: Pick<Storage, "getItem"> | undefined,
): boolean {
  if (!fromNudge(tab)) return true;
  try {
    return count(store) >= NUDGE_VISITS;
  } catch {
    return false;
  }
}

/** True when the app already runs from the home screen. */
export function isStandalone(win: {
  matchMedia?: (q: string) => { matches: boolean };
  navigator?: { standalone?: boolean };
}): boolean {
  if (win.navigator?.standalone === true) return true; // iOS only
  try {
    return win.matchMedia?.("(display-mode: standalone)").matches === true;
  } catch {
    return false;
  }
}

/** Storage can throw (private mode, blocked cookies). Then nothing is remembered. */
export function wasDismissedRecently(
  store: Pick<Storage, "getItem"> | undefined,
  now: number,
  key: string = DISMISS_KEY,
): boolean {
  try {
    const raw = store?.getItem(key);
    const at = raw ? Number(raw) : NaN;
    return Number.isFinite(at) && now - at < DISMISS_MS && now >= at;
  } catch {
    return false;
  }
}

export function rememberDismissal(
  store: Pick<Storage, "setItem"> | undefined,
  now: number,
  key: string = DISMISS_KEY,
): void {
  try {
    store?.setItem(key, String(now));
  } catch {
    /* nothing to remember it in */
  }
}

/** The words, in one place, so a test can read them. */
export const COPY = {
  android: {
    title: `Install ${productName()}`,
    description: "Open it from your home screen, full screen, with no browser bar.",
    action: "Install",
  },
  ios: {
    title: `Add ${productName()} to your Home Screen`,
    description: "Tap the Share button, then Add to Home Screen.",
  },
  browser: {
    ios: {
      title: `Open ${productName()} in Safari`,
      description: "Tap the menu of this window, then Open in Safari. You may need to sign in there.",
    },
    android: {
      title: `Open ${productName()} in Chrome`,
      description: "Tap the menu at the top, then Open in Chrome. You may need to sign in there.",
    },
  },
} as const;
