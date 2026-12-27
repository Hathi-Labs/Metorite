"use client";

/**
 * The two hooks of the Connect UI (WS-CAL CE-10c, CE-10d): the list read through the cache, and
 * the Connect press. They live apart from the components, so `AlsoSyncCalendar` and
 * `CalendarConnections` share them with no import cycle. `CalendarConnections.tsx` re-exports both.
 */

import { useRef, useState } from "react";

import { useToast } from "@/components/ui/Toast";
import { askConsent, type ConsentSurface } from "@/lib/consent";
import { peek, put } from "@/lib/dataCache";
import { loadFeedPrefs, saveFeedPref } from "@/lib/shell/feed";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  CONNECTIONS_KEY,
  LATER_FAILED,
  OFFER_LATER_KEY,
  getConnections,
  laterValue,
  liveLater,
  nudgeOffers,
  readLater,
  type MailboxOffer,
  rememberStarted,
  startConnect,
  type ConnectionsList,
  type Provider,
} from "./calendarConnections";
import { safeConsentUrl } from "./calendarIds";

const CONSENT_SURFACE: Record<Provider, ConsentSurface> = {
  google: "google_calendar",
  outlook: "outlook_calendar",
};

/**
 * Did the member already agree to all that this Reconnect asks for? The row of the press answers.
 * A door with no row reads the rows of the provider that need a Reconnect. With no such row, the
 * member never connected this provider, so the answer is no.
 */
const agreedBefore = (p: Provider, rowId?: string) => {
  const rows = (peek<ConnectionsList | null>(CONNECTIONS_KEY)?.data?.connections ?? []).filter(
    (c) => c.provider === p && (rowId ? c.id === rowId : c.status === "needs_reconnect"),
  );
  return rows.length > 0 && !rows.some((c) => c.asks_more);
};

/** The list, read through the cache. `null` data means "not enabled". */
export function useCalendarConnections() {
  return useCachedResource<ConnectionsList | null>(CONNECTIONS_KEY, () => getConnections());
}

/**
 * The Connect press: ask for the consent URL, then send the browser there. A `loginHint` is the
 * address of a connected mailbox (CE-10d).
 *
 * The plain panel comes first (OB-16c). `again` is a Reconnect: the member agreed before, so it
 * stays one click. A Reconnect that asks the provider for more than before shows the panel.
 */
export function useConnect() {
  const [connecting, setConnecting] = useState<Provider | null>(null);
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);
  async function connect(p: Provider, loginHint?: string, again = false, rowId?: string) {
    // One press at a time: a double click sends one POST and assigns the location once.
    if (inFlight.current) return;
    inFlight.current = true;
    if (!(again && agreedBefore(p, rowId)) && !(await askConsent(CONSENT_SURFACE[p]))) {
      inFlight.current = false;
      return;
    }
    setConnecting(p);
    setError(null);
    const r = await startConnect(p, fetch, loginHint);
    // The server checks the host too. The client checks the same allowlist before it leaves.
    const url = r.kind === "ok" ? safeConsentUrl(p, r.url) : null;
    if (url) {
      rememberStarted(p);
      window.location.assign(url);
      return;
    }
    setError(r.kind === "error" ? r.message : "Connecting did not work. Try again.");
    setConnecting(null);
    inFlight.current = false;
  }
  return { connecting, error, connect };
}

/** The cache key of the offers put off with "Later" (CE-10h). */
const LATER_CACHE_KEY = "calendar:offer-later";

/**
 * The offers that the member put off with "Later" (CE-10h, task 5908). The server holds them in
 * the member's prefs, so a Later holds on each device. `later` is null until the first read, and
 * an empty list when the read failed, so the line shows rather than hide for good.
 *
 * `putOff` saves a Later, and answers false when it did not hold. The save replaces the whole
 * list, so it reads the stored list first. A Later of another tab stays, and a failed read never
 * wipes the list.
 */
export function useOfferLater() {
  const res = useCachedResource<string[]>(LATER_CACHE_KEY, async () => {
    const prefs = await loadFeedPrefs();
    if (!prefs) throw new Error("The prefs did not load.");
    return readLater(prefs);
  });
  const later = res.data ?? (res.error ? [] : null);
  async function putOff(offers: readonly MailboxOffer[], list: ConnectionsList | null | undefined): Promise<boolean> {
    // The line goes at once.
    put(LATER_CACHE_KEY, laterValue(later ?? [], offers));
    const prefs = await loadFeedPrefs();
    const saved = prefs && (await saveFeedPref(OFFER_LATER_KEY, laterValue(liveLater(readLater(prefs), list), offers)));
    put(LATER_CACHE_KEY, saved ? readLater(saved) : later ?? []);
    return Boolean(saved);
  }
  return { later, putOff };
}

/** The offers that the one line stands for now, and the press on Later. */
export function useOfferNudge() {
  const res = useCalendarConnections();
  const { later, putOff } = useOfferLater();
  const toast = useToast();
  const offers = nudgeOffers(res.data, later);
  const onLater = () => {
    void putOff(offers, res.data).then((saved) => {
      if (!saved) toast.show({ key: "calendar-later", variant: "error", title: LATER_FAILED });
    });
  };
  return { offers, onLater };
}
