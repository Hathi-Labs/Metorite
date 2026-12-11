// WS-CAL CE-10d: the Also sync its calendar offer, drawn and mounted. The runner has no DOM, so
// each face renders to a string and the three mounts are source fences.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  OFFER_LATER_MAX,
  connectNoticeWords,
  laterValue,
  liveLater,
  nudgeLine,
  nudgeOffers,
  offerFor,
  offerKey,
  parseList,
  readLater,
  type ConnectionsList,
  type MailboxOffer,
} from "../lib/calendarConnections";
import { AlsoSyncView, OfferLineView, needsOutlookNote, type AlsoSyncViewProps } from "./AlsoSyncCalendar";
import { accountMenuItems } from "../../email/components/AccountSidebar";
import type { EmailAccount } from "../../email/lib/types";

const noop = () => undefined;
const G: MailboxOffer = { provider: "google", address: "ada@example.com" };
const O: MailboxOffer = { provider: "outlook", address: "bo@contoso.com" };

function list(offers: MailboxOffer[] | undefined, over: Partial<ConnectionsList> = {}): ConnectionsList {
  return {
    enabled: true,
    providers: { google: { available: true }, outlook: { available: true } },
    connections: [],
    ...(offers ? { mailbox_offers: offers } : {}),
    ...over,
  };
}

function draw(over: Partial<AlsoSyncViewProps> = {}): string {
  return renderToStaticMarkup(
    createElement(AlsoSyncView, { list: list([G]), activeAddress: null, busy: false, error: null, onSync: noop, ...over }),
  );
}

describe("AlsoSyncView, quiet (the settings window)", () => {
  it("names the section for what it does, draws the mark and the address in the text colour, and a real Add button", () => {
    const html = draw({ quiet: true });
    expect(html).toContain("Add the calendars of your mailboxes");
    expect(html).not.toContain("Mailboxes whose calendar is not synced");
    expect(html).toContain("ada@example.com");
    expect(html).not.toMatch(/text-muted-foreground">ada@example.com/);
    expect(html).toMatch(/aria-hidden="true"[^>]*>G<\/span>/);
    expect(html).toContain('data-variant="secondary"');
  });

  it("says first that one Outlook calendar syncs at a time (CE-10h)", () => {
    const two = list([O, { provider: "outlook", address: "cy@contoso.com" }]);
    expect(draw({ quiet: true, outlookNote: true, list: two })).toContain("One Outlook calendar can sync at a time.");
    expect(draw({ quiet: true, outlookNote: true })).not.toContain("One Outlook");
  });
});

describe("AlsoSyncView", () => {
  it("draws nothing while loading, when not enabled, or with no offer", () => {
    expect(draw({ list: undefined })).toBe("");
    expect(draw({ list: null })).toBe("");
    expect(draw({ list: list([G], { enabled: false }) })).toBe("");
    expect(draw({ list: list([]) })).toBe("");
    expect(draw({ list: list(undefined) })).toBe("");
  });

  it("draws the line and the button of each offer", () => {
    const html = draw({ list: list([G, O]) });
    expect(html).toContain("Your mailbox ada@example.com is connected. Also sync its calendar?");
    expect(html).toContain("Your mailbox bo@contoso.com is connected. Also sync its calendar?");
    expect(html.match(/Sync its calendar/g)?.length).toBeGreaterThanOrEqual(2);
  });

  it("names the provider in the row and in the button label", () => {
    const html = draw({ list: list([G, O]) });
    expect(html).toContain("Sync the Google calendar of ada@example.com");
    expect(html).toContain("Sync the Outlook calendar of bo@contoso.com");
  });

  it("hides an offer whose provider cannot connect", () => {
    const html = draw({ list: list([G, O], { providers: { google: { available: false }, outlook: { available: true } } }) });
    expect(html).not.toContain("ada@example.com");
    expect(html).toContain("bo@contoso.com");
  });

  it("disables every button while a request runs", () => {
    const idle = draw({ list: list([G, O]) });
    expect(idle).not.toContain('disabled=""');
    const busy = draw({ list: list([G, O]), busy: true, activeAddress: G.address });
    expect((busy.match(/disabled=""/g) ?? []).length).toBeGreaterThanOrEqual(2);
  });

  it("explains a failure and names the guide as plain text", () => {
    const html = draw({ error: "That mailbox is not connected to your account. Reload the page." });
    expect(html).toContain('role="alert"');
    expect(html).toContain("That mailbox is not connected to your account. Reload the page.");
    expect(html).toContain("Full guide: docs/calendar_connect.md");
  });
});

describe("the one line (CE-10h)", () => {
  const O2: MailboxOffer = { provider: "outlook", address: "cy@contoso.com" };
  const line = (offers: MailboxOffer[]) =>
    renderToStaticMarkup(createElement(OfferLineView, { offers, onLater: noop }));

  it("draws ONE line for three offers, with Later", () => {
    const html = line([G, O, O2]);
    expect(html.match(/data-calendar-offer-line/g)?.length).toBe(1);
    expect(html).toContain("Sync your calendars");
    expect(html).toContain(">Later<");
    expect(html).not.toContain("ada@example.com");
  });

  it("links to Calendar settings", () => {
    expect(line([G])).toContain('href="/calendar?settings=1"');
  });

  it("says calendar for one offer, and draws nothing for none", () => {
    expect(line([G])).toContain("Sync your calendar<");
    expect(line([])).toBe("");
    expect(nudgeLine(2)).toBe("Sync your calendars");
  });

  it("hides the offers put off with Later, and shows a mailbox connected after it", () => {
    const later = laterValue([], [G, O]);
    expect(nudgeOffers(list([G, O]), later)).toEqual([]);
    expect(nudgeOffers(list([G, O, O2]), later)).toEqual([O2]);
    // The key ignores case, so the same mailbox stays put off.
    expect(nudgeOffers(list([{ provider: "google", address: "ADA@example.com" }]), later)).toEqual([]);
  });

  it("waits for the pref, and shows the line when the read failed", () => {
    expect(nudgeOffers(list([G]), null)).toEqual([]);
    expect(nudgeOffers(list([G]), readLater(null))).toEqual([G]);
  });

  it("keeps the newest keys under the cap, with no copy", () => {
    const many = Array.from({ length: OFFER_LATER_MAX + 5 }, (_, i) => ({ provider: "google" as const, address: `m${i}@example.com` }));
    const v = laterValue([offerKey(G)], many);
    expect(v.length).toBe(OFFER_LATER_MAX);
    expect(v.at(-1)).toBe(offerKey(many.at(-1)!));
    expect(laterValue([offerKey(G)], [G])).toEqual([offerKey(G)]);
  });

  it("reads only strings from the stored pref", () => {
    expect(readLater({ calendar_offer_later: ["google:a@b.com", 3, null] })).toEqual(["google:a@b.com"]);
    expect(readLater({ calendar_offer_later: "x" })).toEqual([]);
  });

  it("says one Outlook calendar syncs at a time only when a press would remove one", () => {
    expect(needsOutlookNote(list([G]))).toBe(false);
    expect(needsOutlookNote(list([O]))).toBe(false);
    expect(needsOutlookNote(list([O, O2]))).toBe(true);
    // CE-10i: several accounts of one provider sync, so the note would be false.
    expect(needsOutlookNote(list([O, O2], { multi_account: true }))).toBe(false);
    expect(parseList({ enabled: true, multi_account: true })?.multi_account).toBe(true);
    expect(parseList({ enabled: true })?.multi_account).toBeUndefined();
    const html = draw({ list: list([O, O2]), outlookNote: true });
    expect(html.indexOf("One Outlook calendar can sync at a time.")).toBeLessThan(html.indexOf("bo@contoso.com"));
    expect(draw({ list: list([O, O2]) })).not.toContain("One Outlook");
  });
});

describe("the connect notice of the Calendar page (CE-10h)", () => {
  it("names the mailboxes that can sync", () => {
    expect(connectNoticeWords(list([G, O]), [G, O])).toBe("Sync your calendars.");
    expect(connectNoticeWords(list([G, O]), [O])).toBe("Sync your calendar.");
  });
  it("goes after a Later on each offer, and keeps a provider with no mailbox", () => {
    expect(connectNoticeWords(list([G, O]), [])).toBeNull();
    expect(connectNoticeWords(list([G]), [])).toBe("Bring your Outlook events into Calendar.");
  });
  it("keeps the general words when no mailbox can sync", () => {
    expect(connectNoticeWords(list([]), [])).toBe("Bring your Google or Outlook events into Calendar.");
  });
});

describe("a Later of a mailbox that left", () => {
  it("drops the key, so the line shows when the mailbox comes back", () => {
    expect(liveLater([offerKey(G), offerKey(O)], list([O]))).toEqual([offerKey(O)]);
  });
  it("keeps each key while the list is not read", () => {
    expect(liveLater([offerKey(G)], null)).toEqual([offerKey(G)]);
    expect(liveLater([offerKey(G)], list(undefined))).toEqual([offerKey(G)]);
  });
});

describe("the mailbox menu (CE-10h)", () => {
  const acct = { id: "a1", emailAddress: "bo@contoso.com", provider: "microsoft", isDefault: true, label: "Bo", unreadCount: 0, syncEnabled: true } as EmailAccount;
  it("offers Sync its calendar… for a mailbox with an offer, even after Later", () => {
    const seen: MailboxOffer[] = [];
    const items = accountMenuItems(acct, [acct], {
      calendarOffer: (a) => offerFor(list([O]), a.emailAddress),
      onSyncCalendar: (o) => seen.push(o),
    });
    const item = items.find((i) => i.kind === "item" && i.label === "Sync its calendar…");
    expect(item).toBeTruthy();
    if (item && item.kind === "item") item.onSelect();
    expect(seen).toEqual([O]);
  });
  it("offers nothing for a mailbox with no offer", () => {
    const items = accountMenuItems(acct, [acct], { calendarOffer: () => null, onSyncCalendar: noop });
    expect(items.some((i) => i.kind === "item" && i.label === "Sync its calendar…")).toBe(false);
  });
});

describe("the three places", () => {
  const read = (p: string) => readFileSync(new URL(p, import.meta.url), "utf-8");
  it("Calendar settings keeps the full list, with the Outlook line, above the plain buttons", () => {
    expect(read("./CalendarConnections.tsx")).toMatch(/<AlsoSyncCalendar quiet outlookNote className="mb-3" \/>[\s\S]*<AddCalendarMenu/);
  });
  it("the Calendar page says it in its one line of notices, with Later", () => {
    const src = read("../CalendarView.tsx");
    expect(src).toContain("connectNoticeWords(connections, offerNudge.offers)");
    expect(src).toContain("label: LATER_LABEL, onClick: offerNudge.onLater");
    expect(src).not.toContain("<AlsoSyncCalendar");
  });
  it("the mail sidebar draws the one line, not the cards", () => {
    const src = read("../../email/components/AccountSidebar.tsx");
    expect(src).toContain("<CalendarOfferLine");
    expect(src).not.toContain("<AlsoSyncCalendar");
  });
  it("opens the consent URL only through safeConsentUrl, one request at a time", () => {
    const src = read("../lib/useCalendarConnect.ts");
    expect(src).toContain("safeConsentUrl(p, r.url)");
    expect(src).toContain("inFlight");
  });
  it("saves Later on the server, in the member prefs", () => {
    const src = read("../lib/useCalendarConnect.ts");
    expect(src).toContain("saveFeedPref(OFFER_LATER_KEY");
  });
});
