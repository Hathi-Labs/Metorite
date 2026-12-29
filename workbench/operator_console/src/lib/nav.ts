// The menu of the console: four entries, and the tabs inside each one.
//
// Source: operator_console_redesign.md §4.0 and §4.2. Each entry answers one
// question of a new employee. The sidebar, the tabs, the quick search and the
// fence `nav.test.ts` all read this one list, so none can drift.
//
// ⚠️ Every entry shows to every role. A `viewer` may read each page. The
// Console decides on the request what a role may DO.

import type { IconName } from "./icons";

export type NavTab = { href: string; label: string; keywords: string };
export type NavEntry = {
  key: "customers" | "money" | "ai" | "team";
  href: string;
  label: string;
  icon: IconName;
  /** More paths that belong to this entry and have no tab. */
  covers?: string[];
  /** Words that the quick search also finds. The old names stay here. */
  keywords: string;
  tabs: NavTab[];
};

export const NAV: NavEntry[] = [
  {
    key: "customers",
    href: "/",
    label: "Customers",
    icon: "customers",
    covers: ["/customers", "/clean-start"],
    keywords: "customers organizations orgs home roster seats people members",
    tabs: [
      { href: "/", label: "Accounts", keywords: "customers list" },
      { href: "/forms", label: "Public forms", keywords: "form takedown link spam phishing" },
    ],
  },
  {
    key: "money",
    href: "/money",
    label: "Money",
    icon: "money",
    keywords: "revenue profit margin cost spend usage calls vendor bill",
    tabs: [],
  },
  {
    key: "ai",
    href: "/ai",
    label: "AI",
    icon: "ai",
    keywords: "ai catalogue setup go live checklist steps onboarding",
    tabs: [
      {
        href: "/ai",
        label: "Tiers",
        keywords:
          "tiers backups chains bindings failover outage pricing prices rates margins credit price charge",
      },
      {
        href: "/ai/models",
        label: "Models",
        keywords:
          "models catalog declare feed browse providers vendors keys credentials byok anthropic openai balance",
      },
    ],
  },
  {
    key: "team",
    href: "/team",
    label: "Team",
    icon: "team",
    keywords: "team",
    tabs: [
      { href: "/team", label: "Activity", keywords: "activity audit log trail history" },
      { href: "/team/staff", label: "Staff", keywords: "staff operators roles admin editor viewer" },
    ],
  },
];

const under = (base: string, pathname: string): boolean =>
  base === "/" ? pathname === "/" : pathname === base || pathname.startsWith(`${base}/`);

/** The entry that a URL belongs to, or null (the sign-in page).
 *
 * ⚠️ "/" matches exactly. Every path starts with "/". */
export function entryFor(pathname: string): NavEntry | null {
  return (
    NAV.find((e) =>
      [e.href, ...e.tabs.map((t) => t.href), ...(e.covers ?? [])].some((h) => under(h, pathname)),
    ) ?? null
  );
}

export function entry(key: NavEntry["key"]): NavEntry {
  return NAV.find((e) => e.key === key) as NavEntry;
}

/** The six steps of "How it fits": the path from a customer to a vendor.
 *  Each `says` holds at most eight words (`nav.test.ts`). */
export const GUIDE: { icon: IconName; name: string; says: string; href: string }[] = [
  { icon: "customers", name: "Customer", says: "A company", href: "/" },
  { icon: "seat", name: "Seats", says: "One for each person. Monthly", href: "/" },
  { icon: "credits", name: "Credits", says: "Spent when a person uses AI", href: "/money" },
  { icon: "tier", name: "Tier", says: "What the customer picks: Fast, Balanced", href: "/ai" },
  { icon: "ai", name: "Model", says: "Runs the tier. The next is the backup", href: "/ai/models" },
  { icon: "key", name: "Vendor", says: "Sells us the model. Paid in $", href: "/ai/models" },
];
