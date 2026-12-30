// ── The setup hub (WS-53 CRM-X0, spec crm_platform.md §19.11) ─────────────
//
// The first card of CRM settings is the ONE place where the setup changes.
// It shows the mode, the connection, the last sync and the record counts, and
// it offers only the actions that fit the state (§19.11 item 1). This file
// holds the states, the actions and their words, so they have tests. The card
// that draws them is `components/SetupHub.tsx`.
//
// It replaces the setup card of CRM-U5b. That card refused a CRM with
// records and gave no way forward. The hub offers a reconnect that keeps the
// records, and a start over that removes them after a download.

import type { ConnectionInfo, CrmMode } from "./connect";
import { productName } from "@/lib/brand";

export const SETUP_ANCHOR = "crm-setup";

/** Where the banner and the title-bar line send an admin: the setup section (CRM-C1). */
export const SETUP_HREF = "/crm?tab=settings&section=setup";

/** The rows of the table in §19.11 item 1, and the case of another account. */
export type HubState =
  | "none"
  | "mirror-connected"
  | "mirror-disconnected"
  | "mirror-needs-reset"
  | "native";

export type HubActionId =
  | "use-metorite"
  | "connect-zoho"
  | "sync-now"
  | "disconnect"
  | "reconnect-zoho"
  | "switch-to-metorite"
  | "start-over"
  | "start-over-new-account";

/** What the start over sets after the records go. */
export type ResetThen = "none" | "native" | "mirror";

/**
 * One action of the hub.
 *
 * `dialog` set: the action removes every record, so it opens the start-over
 * dialog, which sends `then`. No `dialog`: the action runs at once.
 */
export type HubAction = {
  id: HubActionId;
  label: string;
  /** One sentence: what the action does (§19.11 item 7). */
  explain: string;
  dialog?: { then: ResetThen; title: string };
};

/**
 * True when the action empties the CRM. Each one opens the start-over dialog,
 * so `dialog` is the whole rule. The hub draws such a button in the danger
 * style (CRM clean-up 1c). "Connect Zoho" from Native mode is one. "Connect
 * Zoho" on a CRM that holds no records has no dialog and is not.
 */
export function removesRecords(action: HubAction): boolean {
  return action.dialog !== undefined;
}

export const ACTIONS: Record<HubActionId, HubAction> = {
  "use-metorite": {
    id: "use-metorite",
    label: `Use ${productName()}`,
    explain: `${productName()} becomes your CRM, with pipeline stages that you can change.`,
  },
  "connect-zoho": {
    id: "connect-zoho",
    label: "Connect Zoho",
    explain: `${productName()} shows your Zoho CRM records here and keeps them up to date.`,
  },
  "sync-now": {
    id: "sync-now",
    label: "Sync now",
    explain: `${productName()} reads the latest changes from Zoho now.`,
  },
  disconnect: {
    id: "disconnect",
    label: "Disconnect",
    explain: "The sync stops, and the records stay here but stop updating.",
  },
  "reconnect-zoho": {
    id: "reconnect-zoho",
    label: "Reconnect Zoho (keeps the records)",
    explain:
      "Connect the same Zoho account again, so the records stay and the sync starts again.",
  },
  // The owner's decision of 2026-10-29 (D133, amended): two switches, and
  // each name says what happens to the records. This one removes them.
  "switch-to-metorite": {
    id: "switch-to-metorite",
    label: `Switch to ${productName()}, start empty`,
    explain: `Every record goes, and ${productName()} becomes your CRM with new pipeline stages.`,
    dialog: { then: "native", title: `Switch to ${productName()}, start empty` },
  },
  "start-over": {
    id: "start-over",
    label: "Start over",
    explain: "Every record goes, and the setup goes too, so you can choose again.",
    dialog: { then: "none", title: "Start over" },
  },
  "start-over-new-account": {
    id: "start-over-new-account",
    label: "Start over with the new account",
    explain:
      "Every record of the first account goes, then Zoho asks you to connect the new account.",
    dialog: { then: "mirror", title: "Start over with the new Zoho account" },
  },
};

/**
 * The switch that keeps the records (CRM-Z10b, D133 as amended 2026-10-29).
 * The cutover card draws it, with `ACTIONS["switch-to-metorite"]` under it,
 * and opens `CutoverDialog`. Its words live here, with every other change
 * of setup, so `components/crmX0.test.ts` keeps the rule that only the
 * hub's files name one. The label is also the title of the dialog.
 */
export const KEEP_RECORDS_SWITCH = {
  label: `Switch to ${productName()}, keep the Zoho records`,
  explain: "Every Zoho record stays and you can edit it here, and Zoho stops syncing.",
} as const;

/** Connect Zoho from Native mode: the records go first (§19.11 item 5). */
export const CONNECT_FROM_NATIVE: HubAction = {
  id: "connect-zoho",
  label: "Connect Zoho",
  explain:
    `Every record goes, then Zoho asks you to connect, and ${productName()} imports your Zoho records.`,
  dialog: { then: "mirror", title: "Connect Zoho" },
};

/** The state of the hub, from the mode and the connection. */
export function hubState(mode: CrmMode, connection: ConnectionInfo | null): HubState {
  if (mode === "native") return "native";
  if (mode !== "mirror") return "none";
  if (connection?.status === "connected") return "mirror-connected";
  if (connection?.status === "needs_reset") return "mirror-needs-reset";
  return "mirror-disconnected";
}

export type HubPlan = {
  /** The main actions: one, two for the first choice, none in Native mode. */
  main: HubAction[];
  other: HubAction[];
};

/**
 * The actions of each state, as the table of §19.11 item 1 lists them.
 *
 * `mirrorOn` is false when the gateway answers 404 for the mirror routes.
 * Then the hub offers no action that needs Zoho.
 *
 * `switchInCard` is true when the cutover card shows both switches
 * (`switchesInCard`). Then the hub leaves out "Switch to Metorite, start
 * empty", so no action shows twice on the screen (D133 as amended
 * 2026-10-29).
 */
export function hubActions(state: HubState, mirrorOn: boolean, switchInCard = false): HubPlan {
  const zoho = (action: HubAction): HubAction[] => (mirrorOn ? [action] : []);
  const startEmpty = switchInCard ? [] : [ACTIONS["switch-to-metorite"]];
  switch (state) {
    case "none":
      return { main: [ACTIONS["use-metorite"], ...zoho(ACTIONS["connect-zoho"])], other: [] };
    case "mirror-connected":
      return {
        main: [ACTIONS["sync-now"]],
        other: [ACTIONS.disconnect, ...startEmpty, ACTIONS["start-over"]],
      };
    case "mirror-disconnected":
      return {
        main: zoho(ACTIONS["reconnect-zoho"]),
        other: [...startEmpty, ACTIONS["start-over"]],
      };
    case "mirror-needs-reset":
      return {
        main: zoho(ACTIONS["start-over-new-account"]),
        other: [...zoho(ACTIONS["reconnect-zoho"]), ...startEmpty, ACTIONS["start-over"]],
      };
    case "native":
      return { main: [], other: [...zoho(CONNECT_FROM_NATIVE), ACTIONS["start-over"]] };
  }
}

/** The mode, as the hub says it. */
export function modeLabel(mode: CrmMode): string {
  if (mode === "native") return `${productName()} is your CRM`;
  if (mode === "mirror") return "Synced from Zoho";
  return "Not set up";
}

/** The connection, as the hub says it. */
export function connectionLabel(state: HubState, connection: ConnectionInfo | null): string {
  if (state === "native" || state === "none") return "No Zoho connection";
  switch (connection?.status) {
    case "connected":
      return "Connected";
    case "needs_reconnect":
      return "Zoho needs you to connect again";
    case "needs_reset":
      return "Another Zoho account. Nothing syncs until you choose";
    default:
      return "Disconnected";
  }
}

/** The one line under the card's title. */
export function hubNote(state: HubState): string {
  switch (state) {
    case "mirror-disconnected":
      return "The records stay here, but they do not update. Reconnect Zoho to update them again.";
    case "mirror-needs-reset":
      return "The new Zoho account is not the one these records came from. The two accounts never mix.";
    case "mirror-connected":
      return `Zoho owns these records. ${productName()} keeps them up to date.`;
    case "native":
      return "Your team keeps its leads, deals and contacts here.";
    default:
      return "Choose where your leads, deals and contacts live.";
  }
}

// ── The record counts (GET /crm/settings/counts) ──────────────────────────

export type RecordCounts = {
  counts: Record<string, number>;
  total: number;
  /** The Salesforce copy. Apart from `counts` and `total` (MIR-1b). */
  salesforce_records?: number;
};

/** The entities, in the order the hub and the dialog list them. */
export const COUNT_LABELS: ReadonlyArray<readonly [string, string]> = [
  ["leads", "Leads"],
  ["contacts", "Contacts"],
  ["organizations", "Companies"],
  ["deals", "Deals"],
  ["activities", "Activities"],
  ["module_records", "Other Zoho records"],
];

/** One of each kind, in a sentence. The labels above name many. */
const ONE: Record<string, string> = {
  leads: "lead",
  contacts: "contact",
  organizations: "company",
  deals: "deal",
  quotes: "quote",
  activities: "activity",
  module_records: "other Zoho record",
};

/** The kind of a count in a sentence: "1 quote", "2 quotes". */
export function countNoun(line: { key: string; label: string; count: number }): string {
  return (line.count === 1 && ONE[line.key]) || line.label.toLowerCase();
}

export const SALESFORCE_KEY = "salesforce_records";

/**
 * One line for each entity. A Salesforce copy adds one more line at the end.
 * It shows only when `salesforce` is above zero, so the dialog of an org with
 * no copy is as it was. The hub passes no `salesforce` and gets no line.
 * The quotes (CRX 10g-1) come after the deals, and only when there is one.
 */
export function countLines(
  counts: Record<string, number> | null | undefined,
  salesforce = 0,
): { key: string; label: string; count: number }[] {
  const quotes = counts?.quotes ?? 0;
  const lines = COUNT_LABELS.flatMap(([key, label]) => {
    const line = { key, label, count: counts?.[key] ?? 0 };
    return key === "deals" && quotes > 0
      ? [line, { key: "quotes", label: "Quotes", count: quotes }]
      : [line];
  });
  return salesforce > 0
    ? [...lines, { key: SALESFORCE_KEY, label: "Salesforce records (the copy)", count: salesforce }]
    : lines;
}

/**
 * The lines of the dialog table. `own` goes above "In all" and sums to it.
 * `copy` is the Salesforce line, or null. It goes BELOW "In all", because the
 * total leaves the copy out.
 */
export function countRows(
  counts: Record<string, number> | null | undefined,
  salesforce = 0,
): { own: ReturnType<typeof countLines>; copy: ReturnType<typeof countLines>[number] | null } {
  const lines = countLines(counts, salesforce);
  const copy = lines.find((l) => l.key === SALESFORCE_KEY) ?? null;
  return { own: lines.filter((l) => l.key !== SALESFORCE_KEY), copy };
}

/** "1,234", with the grouping that the import progress uses. */
export function formatCount(n: number): string {
  return n.toLocaleString("en-US");
}
