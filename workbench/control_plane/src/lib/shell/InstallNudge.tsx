"use client";

/**
 * The one invitation to put Metorite on a phone's home screen.
 *
 * **Android (Chrome).** The browser fires `beforeinstallprompt` once the
 * manifest qualifies (`app/manifest.ts`). We hold the event, show ONE toast
 * with an Install button, and run the browser's own prompt on the tap. The
 * browser's mini-infobar is suppressed so the member never sees two nudges.
 * The Chrome menu's "Install app" stays as the fallback.
 *
 * **iPhone and iPad.** Safari has no install event. The toast says where the
 * Share button is. It shows once, then stays quiet for 30 days.
 *
 * **From a WhatsApp link (WN-9, `proactive_reach.md` §9.4).** The offer waits for
 * the third such visit. Inside the browser of WhatsApp nothing can install, so the
 * toast says how to open the page in Safari or Chrome. It has its own rest. In
 * such a tab the rest starts when the toast shows, because the tab often closes
 * before the toast does.
 *
 * It says nothing in an installed app, in the browser of another app, or on a
 * desktop.
 * Mounted once in `app/layout.tsx` beside `UpdateNotice`, outside `Providers`,
 * so it also reaches a person on the sign-in page. Rules: `installPrompt.ts`.
 */

import { useEffect, useRef } from "react";

import { useToast } from "@/components/ui/Toast";

import {
  BROWSER_DISMISS_KEY,
  COPY,
  detectPlatform,
  fromNudge,
  inAppBrowser,
  isNudgeAddress,
  isStandalone,
  markNudgeTab,
  offerIsDue,
  rememberDismissal,
  storageOf,
  wasDismissedRecently,
} from "./installPrompt";

const KEY = "install-nudge";
const SHOW_AFTER_MS = 4_000;
const WINDOW_MS = 45_000;

/** The one event Chrome fires. It is not in the DOM typings. */
interface InstallEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

export default function InstallNudge() {
  const toast = useToast();
  const toastRef = useRef(toast);
  toastRef.current = toast;

  useEffect(() => {
    if (process.env.NEXT_PUBLIC_INSTALL_NUDGE === "off") return;
    const platform = detectPlatform(navigator.userAgent, navigator.maxTouchPoints);
    if (isStandalone(window as never)) return;
    if (isNudgeAddress(window.location.pathname, window.location.search)) {
      markNudgeTab(storageOf("sessionStorage"));
    }
    const inApp = inAppBrowser(navigator.userAgent, navigator.maxTouchPoints);
    if (inApp) {
      const hint = setTimeout(() => {
        if (!fromNudge(storageOf("sessionStorage"))) return;
        if (wasDismissedRecently(storageOf("localStorage"), Date.now(), BROWSER_DISMISS_KEY)) return;
        toastRef.current.show({
          key: KEY,
          variant: "success",
          ...COPY.browser[inApp],
          timeout: WINDOW_MS,
        });
        // The member follows the hint and leaves, so nobody closes the toast.
        // The rest starts when it shows.
        rememberDismissal(storageOf("localStorage"), Date.now(), BROWSER_DISMISS_KEY);
      }, SHOW_AFTER_MS);
      return () => clearTimeout(hint);
    }
    if (platform !== "android" && platform !== "ios") return;
    if (wasDismissedRecently(storageOf("localStorage"), Date.now())) return;

    let timer: ReturnType<typeof setTimeout> | undefined;
    const dismissed = () => rememberDismissal(storageOf("localStorage"), Date.now());
    const due = () => offerIsDue(storageOf("localStorage"), storageOf("sessionStorage"));
    // A tab from a link often closes with the toast open. "Once" must hold there.
    const shown = () => {
      if (fromNudge(storageOf("sessionStorage"))) dismissed();
    };

    if (platform === "ios") {
      timer = setTimeout(() => {
        if (!due()) return;
        toastRef.current.show({
          key: KEY,
          variant: "success",
          ...COPY.ios,
          timeout: WINDOW_MS,
          onClose: dismissed,
        });
        shown();
      }, SHOW_AFTER_MS);
      return () => clearTimeout(timer);
    }

    let deferred: InstallEvent | undefined;
    const onPrompt = (e: Event) => {
      e.preventDefault(); // we show our own nudge, not the mini-infobar
      deferred = e as InstallEvent;
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        if (!due()) return;
        toastRef.current.show({
          key: KEY,
          variant: "success",
          title: COPY.android.title,
          description: COPY.android.description,
          action: {
            label: COPY.android.action,
            onClick: () => {
              const ev = deferred;
              deferred = undefined; // the event works once
              if (!ev) return;
              ev.prompt()
                .then(() => ev.userChoice)
                .then((c) => {
                  // A "no" in the browser's own dialog is a dismissal too.
                  if (c.outcome === "dismissed") dismissed();
                })
                .catch(() => {});
            },
          },
          timeout: WINDOW_MS,
          // Closing the toast any other way (X, timeout) is a dismissal.
          onClose: () => {
            if (deferred) dismissed();
          },
        });
        shown();
      }, SHOW_AFTER_MS);
    };
    const onInstalled = () => {
      deferred = undefined;
      if (timer) clearTimeout(timer);
      toastRef.current.dismiss(KEY);
    };

    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      if (timer) clearTimeout(timer);
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  return null;
}
