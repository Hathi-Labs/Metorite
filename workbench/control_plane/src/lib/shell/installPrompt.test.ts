import { describe, expect, it } from "vitest";

import {
  DISMISS_KEY,
  DISMISS_MS,
  detectPlatform,
  isStandalone,
  rememberDismissal,
  rememberNudgeVisit,
  markNudgeTab,
  offerIsDue,
  fromNudge,
  inAppBrowser,
  isNudgeAddress,
  BROWSER_DISMISS_KEY,
  wasDismissedRecently,
} from "./installPrompt";

const ANDROID =
  "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36";
const ANDROID_WV =
  "Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36";
const IPHONE =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Version/17.5 Mobile/15E148 Safari/604.1";
const IPAD_DESKTOP =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.5 Safari/605.1.15";

describe("detectPlatform", () => {
  it("reads Android Chrome, iPhone and iPad", () => {
    expect(detectPlatform(ANDROID)).toBe("android");
    expect(detectPlatform(IPHONE)).toBe("ios");
    expect(detectPlatform(IPAD_DESKTOP, 5)).toBe("ios");
  });
  it("leaves a real Mac, a WebView and an in-app browser alone", () => {
    expect(detectPlatform(IPAD_DESKTOP, 0)).toBe("other");
    expect(detectPlatform(ANDROID_WV)).toBe("other");
    expect(detectPlatform(IPHONE + " Instagram 300.0")).toBe("ios-webview");
  });
});

describe("isStandalone", () => {
  it("is true for the iOS flag and for the display-mode query", () => {
    expect(isStandalone({ navigator: { standalone: true } })).toBe(true);
    expect(isStandalone({ matchMedia: () => ({ matches: true }) })).toBe(true);
    expect(isStandalone({ matchMedia: () => ({ matches: false }) })).toBe(false);
    expect(isStandalone({})).toBe(false);
  });
});

describe("dismissal", () => {
  it("holds for 30 days, then lapses", () => {
    const data: Record<string, string> = {};
    const store = {
      getItem: (k: string) => data[k] ?? null,
      setItem: (k: string, v: string) => void (data[k] = v),
    };
    expect(wasDismissedRecently(store, 1000)).toBe(false);
    rememberDismissal(store, 1000);
    expect(data[DISMISS_KEY]).toBe("1000");
    expect(wasDismissedRecently(store, 1000 + DISMISS_MS - 1)).toBe(true);
    expect(wasDismissedRecently(store, 1000 + DISMISS_MS)).toBe(false);
  });
  it("survives storage that throws, and junk values", () => {
    const boom = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(wasDismissedRecently(boom, 1)).toBe(false);
    expect(() => rememberDismissal(boom, 1)).not.toThrow();
    expect(wasDismissedRecently({ getItem: () => "abc" }, 1)).toBe(false);
  });
});

describe("visits from a WhatsApp link (WN-9)", () => {
  const box = () => {
    const data: Record<string, string> = {};
    return {
      getItem: (k: string) => data[k] ?? null,
      setItem: (k: string, v: string) => void (data[k] = v),
    };
  };

  it("offers at the third visit, and not before", () => {
    const store = box();
    const seen = [1, 2, 3].map(() => {
      const tab = box(); // each link opens a new tab
      markNudgeTab(tab);
      rememberNudgeVisit(store);
      return offerIsDue(store, tab);
    });
    expect(seen).toEqual([false, false, true]);
  });

  it("holds the offer in a marked tab before the visit counts", () => {
    const tab = box();
    markNudgeTab(tab);
    expect(offerIsDue(box(), tab)).toBe(false);
  });

  it("knows the link, and the sign-in that the link led to", () => {
    const back = `?callbackUrl=${encodeURIComponent("/open?item=a&org=b")}`;
    expect(isNudgeAddress("/open", "?item=a")).toBe(true);
    expect(isNudgeAddress("/signin", back)).toBe(true);
    for (const [path, query] of [["/signin", ""], ["/signin", "?callbackUrl=%2Ftasks"], ["/tasks", back]]) {
      expect(isNudgeAddress(path, query)).toBe(false);
    }
  });

  it("changes nothing for a tab that no link opened", () => {
    expect(fromNudge(box())).toBe(false);
    expect(offerIsDue(box(), box())).toBe(true);
    expect(offerIsDue(undefined, undefined)).toBe(true);
  });

  it("keeps the rest of the browser hint apart from the rest of the offer", () => {
    const store = box();
    rememberDismissal(store, 1000, BROWSER_DISMISS_KEY);
    expect(wasDismissedRecently(store, 1001, BROWSER_DISMISS_KEY)).toBe(true);
    expect(wasDismissedRecently(store, 1001)).toBe(false);
  });

  it("knows the browser inside an app from a real one", () => {
    const inside = IPHONE.replace(" Version/17.5", "").replace(" Safari/604.1", "");
    expect(inAppBrowser(inside)).toBe("ios");
    expect(inAppBrowser(IPHONE + " Instagram 300.0")).toBe("ios");
    expect(inAppBrowser(ANDROID_WV)).toBe("android");
    for (const ua of [IPHONE, ANDROID]) expect(inAppBrowser(ua)).toBeNull();
    expect(inAppBrowser(IPAD_DESKTOP, 5)).toBeNull();
    expect(inAppBrowser(IPAD_DESKTOP, 0)).toBeNull();
  });
});
