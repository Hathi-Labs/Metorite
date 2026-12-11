// ── Connect Tally and Connect Business Central: the guide (LCJ-1) ──────────
//
// Task 5677. Fence: `connectGuide.test.ts`. The Add menu of Connections shows
// two entries while the connections read says `connect_guide: true`
// (`CONNECT_GUIDE_ORGS`). Each opens one dialog: the steps for the customer's
// computer, Download, "Copy these steps", the code box of LNK-4 and a
// "Having trouble?" list. `components/ConnectGuideModal.tsx` draws it.
//
// The Tally steps come from `apps/connectors/tally_bridge/SETUP_GUIDE.md`.
// A step with `card: true` names a card of the setup page of the connector
// (`tally_bridge/setup/static/setup.html`). The fence reads both files, and
// it fails when a name differs. The product word goes through the brand layer.
//
// Pure functions only, as `agentKit.ts` keeps its steps.

import { productName } from "@/lib/brand";

import type { Connection } from "./connections";
import { isLinkRow, linkStateLine } from "./connectorLink";
import { BC_KIND, isBcKind } from "./connectorPairing";

export type GuideKind = "tally" | typeof BC_KIND;

export interface GuideStep {
  /** The short name. A card step uses the heading of its setup page card. */
  name: string;
  text: string;
  /** The step is a card of the setup page of the connector. */
  card?: boolean;
  /** The step has a picture. The slot is `PICTURE_SLOTS`. */
  picture?: PictureSlot;
}

/** The pictures of the guide. Only the Tally setting of step 3 today. */
export type PictureSlot = "tally-server-setting";

/**
 * The address of each picture, or null while no real capture exists.
 *
 * ⚠️ `tally-server-setting` waits for task LCJ-8: a capture of the real
 * Client/Server Configuration screen of TallyPrime. Do not put a drawn or a
 * fake screen here. While the slot is null, the dialog draws no picture.
 */
export const PICTURE_SLOTS: Record<PictureSlot, string | null> = {
  "tally-server-setting": null,
};

export const PICTURE_ALT: Record<PictureSlot, string> = {
  "tally-server-setting":
    "The Client/Server Configuration screen of TallyPrime, with TallyPrime acts as Server and the port 9000.",
};

const INSTALL: GuideStep = {
  name: "Install",
  text: "Run the installer as an administrator. Keep Open the setup page ticked, and click Finish.",
};

function code(): GuideStep {
  return {
    name: "Give this code to your administrator",
    text: `The page shows a code. Send it to your ${productName()} admin. It works once, for 10 minutes.`,
    card: true,
  };
}

const CONNECTED: GuideStep = {
  name: "Connected",
  text: "Type the company name that the page shows. Click Yes, that is us.",
  card: true,
};

function companies(): GuideStep {
  return {
    name: `What may ${productName()} read?`,
    text: "Tick the companies to read. Each financial year is its own company. Click Continue.",
    card: true,
  };
}

/** The 8 steps on the computer that runs TallyPrime. */
export function tallySteps(): GuideStep[] {
  return [
    {
      name: "Pick the machine",
      text: "Use the computer that runs TallyPrime with your company data. Keep it on during office hours.",
    },
    INSTALL,
    {
      name: "Turn on the Tally connection",
      text:
        "In TallyPrime, press F1 (Help), then open Settings, Connectivity, Client/Server Configuration. " +
        "Set Server or Both, and the port 9000. Save, then restart TallyPrime.",
      picture: "tally-server-setting",
    },
    { name: "Welcome", text: "The setup page opens in the browser. Click Get started.", card: true },
    {
      name: "Your company domain",
      text: "Type the domain of your work email. Wait for TallyPrime found on this computer, then click Continue.",
      card: true,
    },
    companies(),
    code(),
    CONNECTED,
  ];
}

/** The steps on a computer that reaches the Business Central server. */
export function bcSteps(): GuideStep[] {
  return [
    {
      name: "Pick the machine",
      text: "Use a Windows computer in the office that reaches the Business Central server. Keep it on during office hours.",
    },
    INSTALL,
    {
      name: "Get a web service key",
      text: "In Business Central, give the user of the connector a web service access key.",
    },
    {
      name: "What does this computer connect?",
      text: "On the setup page, click Get started. Choose Business Central (on-premises). Click Continue.",
      card: true,
    },
    {
      name: "Your Business Central server",
      text:
        "Type the server name, the port and the server instance. 7048 is the usual port. " +
        "Type the user name and the web service access key. Click Test connection.",
      card: true,
    },
    {
      name: "Your company domain",
      text: "Type the domain of your work email. Click Continue.",
      card: true,
    },
    companies(),
    code(),
    CONNECTED,
  ];
}

export function guideSteps(kind: GuideKind): GuideStep[] {
  return kind === BC_KIND ? bcSteps() : tallySteps();
}

/** The words of each dialog. */
export function guideTitle(kind: GuideKind): string {
  return kind === BC_KIND ? "Connect Business Central (on-premises)" : "Connect Tally";
}

export function guideDescription(kind: GuideKind): string {
  const where = kind === BC_KIND ? "reaches Business Central" : "runs TallyPrime";
  return `Do these steps on the computer that ${where}. Then type the code that it shows.`;
}

// ── The two entries of the Add menu ────────────────────────────────────────

export interface GuideEntry {
  kind: GuideKind;
  label: string;
}

/**
 * The Add-menu entries. Both need the pairing signal (`link_connectors`) and
 * the guide signal (`connect_guide`). Without either, no entry shows, and the
 * Add menu stays as it was.
 */
export function guideEntries(linkOn: boolean, guideOn: boolean): GuideEntry[] {
  if (!linkOn || !guideOn) return [];
  return [
    { kind: "tally", label: guideTitle("tally") },
    { kind: BC_KIND, label: guideTitle(BC_KIND) },
  ];
}

// ── The job of the guide (LCJ-1e) ──────────────────────────────────────────

/**
 * The `?do=` id that opens the Connect Tally dialog. The guide
 * `integrations.connect-tally` links to it (`guides/integrations.json`).
 */
export const TALLY_JOB = "connect-tally";

/**
 * Whether the page mounts the job. It is the gate of the "Connect Tally" entry
 * of the Add menu: `guideEntries` holds it only for a member with
 * `integrations:manage`, after the connection list is read, and when both
 * flags hold the org. The address gives no authority. A link that fails this
 * gate opens nothing.
 */
export function tallyJobOn(entries: readonly GuideEntry[]): boolean {
  return entries.some((e) => e.kind === "tally");
}

/** `CONNECT_GUIDE_ORGS` holds the org: the boolean of the connections read. */
export function connectGuideOf(body: unknown): boolean {
  return (body as { connect_guide?: unknown } | null)?.connect_guide === true;
}

// ── Copy these steps ───────────────────────────────────────────────────────

/** The name as the lead of its step: a stop after it, unless it ends in "?". */
export function stepLead(name: string): string {
  return /[?.!]$/.test(name) ? name : `${name}.`;
}

/** The text of "Copy these steps". The download line only with an address. */
export function copyText(kind: GuideKind, downloadHref: string | null): string {
  const source = kind === BC_KIND ? "Business Central (on-premises)" : "TallyPrime";
  const lines = [`Connect ${source} to ${productName()}`];
  if (downloadHref) lines.push(`Download the program: ${downloadHref}`);
  guideSteps(kind).forEach((s, i) => lines.push(`${i + 1}. ${stepLead(s.name)} ${s.text}`));
  return lines.join("\n");
}

// ── Having trouble? ────────────────────────────────────────────────────────

export interface TroubleItem {
  problem: string;
  fix: string;
}

const WINDOWS_WARNING: TroubleItem = {
  problem: "Windows warns about the program",
  fix: "This build has no signature yet. Click More info, then Run anyway.",
};

const CODE_ENDED: TroubleItem = {
  problem: "The code ended",
  fix: "A code works once, for 10 minutes. On the setup page, click Cancel, then Continue for a new code.",
};

/** The causes that fit both kinds. They also explain a link that went down (LCJ-7b). */
const COMPUTER_OFF: TroubleItem = {
  problem: "The computer is off",
  fix: "Turn on the computer that runs the program. Keep it on during office hours.",
};

const PROXY_BLOCKS: TroubleItem = {
  problem: "A proxy blocks the connection",
  fix: `Ask your network admin to let the program reach ${productName()} through the proxy or the firewall.`,
};

const CLOCK_WRONG: TroubleItem = {
  problem: "The clock is wrong",
  fix: "Set the date, the time and the time zone of the computer to the right values. Turn on automatic time.",
};

/** The top causes of a failed connect, by kind. */
export function troubleItems(kind: GuideKind): TroubleItem[] {
  if (kind === BC_KIND) {
    return [
      WINDOWS_WARNING,
      {
        problem: "Test connection fails",
        fix: "Ask your Business Central admin to confirm the server name, the port and the server instance.",
      },
      CODE_ENDED,
      {
        problem: "No company shows",
        fix: "Check that the web service access key belongs to a user who can open the companies.",
      },
      COMPUTER_OFF,
      PROXY_BLOCKS,
      CLOCK_WRONG,
    ];
  }
  return [
    WINDOWS_WARNING,
    {
      problem: "TallyPrime is not found",
      fix: "Open TallyPrime and do step 3. Then click Look again on the setup page.",
    },
    CODE_ENDED,
    {
      problem: "No company shows",
      fix: "Open a company in TallyPrime. Then click Look again on the setup page.",
    },
    COMPUTER_OFF,
    {
      problem: "TallyPrime is closed, or its server setting is off",
      fix: "Open TallyPrime and open the company. Check that Client/Server Configuration is Server or Both, with port 9000.",
    },
    PROXY_BLOCKS,
    CLOCK_WRONG,
  ];
}

// ── The live line after the approval ───────────────────────────────────────

/** The line while the program has not yet polled. */
export function waitingLine(machine: string): string {
  return `Waiting for ${machine || "the computer"} to confirm…`;
}

/** True when the line still waits. Connected and "Connect this computer again." do not. */
export function lineWaits(line: string, machine: string): boolean {
  return line === waitingLine(machine);
}

/** How often the done step re-reads the connection list while its line waits (task 5868). */
export const LIVE_POLL_MS = 3_000;
/** How long the done step re-reads. After it, the line stays as it is. */
export const LIVE_POLL_DEADLINE_MS = 120_000;

/**
 * Re-read the list on an interval, and stop at the deadline (task 5868).
 *
 * The page reads the list at the approval, which is before the first poll of
 * the program, and `useCachedResource` has no interval. The caller starts this
 * while the line waits. It calls the returned function when the line settles,
 * when the dialog closes or on unmount. It reads through the cache seam that
 * the caller passes (`invalidateConnections`), so there is no second fetch path.
 */
export function startLivePoll(
  reread: () => void,
  everyMs = LIVE_POLL_MS,
  deadlineMs = LIVE_POLL_DEADLINE_MS,
): () => void {
  const every = setInterval(reread, everyMs);
  const deadline = setTimeout(() => clearInterval(every), deadlineMs);
  return () => {
    clearInterval(every);
    clearTimeout(deadline);
  };
}

/**
 * The line after the approval, from the row of the connections read.
 *
 * The row is the one that the approval wrote, found by its name. While it
 * waits for the customer, the line says so. A `connected` row with no error
 * and a poll time means that the program polled with its source up. So does a
 * `needs_reconnect` row with `link_first_poll_at` (LCJ-1b). The list chip of
 * that row still reads "Needs reconnect" until a run read saves it. A re-pair
 * keeps the name, so the old row must not read Connected. `priorStamp` is the
 * `notice_accepted_at` of the row of that name before the approval, or null for
 * a first pair. The row is this pairing when its stamp is a valid date that
 * differs from `priorStamp`. The server wrote that stamp, and no client clock
 * is read (LCJ-1c). Leave `priorStamp` out to skip the check. Any other state takes the line of the connection list
 * (`linkStateLine`). With Tally closed at the first poll, the line waits.
 */
export function liveLine(
  kind: GuideKind,
  machine: string,
  name: string,
  rows: readonly Connection[] | null,
  nowMs = Date.now(),
  priorStamp?: string | null,
): string {
  const waiting = waitingLine(machine);
  const row = (rows ?? []).find((r) => isLinkRow(r) && r.detail?.name === name);
  if (!row) return waiting;
  // A re-pair keeps the name. A row with the stamp of before the approval is the old pairing.
  if (priorStamp !== undefined) {
    const stamp = String(row.detail?.notice_accepted_at ?? "");
    if (Number.isNaN(Date.parse(stamp)) || stamp === priorStamp) return waiting;
  }
  const connectedLine = kind === BC_KIND ? "Connected. Business Central answers." : "Connected. TallyPrime is open.";
  // LCJ-1b: a row that is still `needs_reconnect` in the store, with a first poll
  // after this approval. The next run read saves it as `connected`.
  if (row.link_first_poll_at) return connectedLine;
  if (row.status === "needs_reconnect") {
    const line = linkStateLine(row, nowMs);
    return line === "Connect this computer again." ? line : waiting;
  }
  if (row.status === "connected" && row.last_sync_at) {
    return connectedLine;
  }
  return linkStateLine(row, nowMs) ?? waiting;
}

// ── Connect again on a link row, and the bell's deep link (LCJ-5) ──────────
//
// Task 5879. Fence: `connectGuide.test.ts`. The gateway decides which `link`
// row needs an admin (`link_attention`), and the bell item of the same row
// reads the same rule. The row then offers "Connect again", the words of the
// API rows (`RECONNECT_LABEL`). It opens the guide dialog of the row's kind on
// the code step. The bell item links to `linkReconnectHref`, and the page opens
// the same dialog from it.

/** The query key of the bell's deep link: the server name of the link row. */
export const RECONNECT_PARAM = "reconnect";

/** The address that the bell item opens. The gateway builds the same one (`needs.py` `reconnect_href`). */
export function linkReconnectHref(name: string): string {
  return `/integrations?view=connections&${RECONNECT_PARAM}=${encodeURIComponent(name)}`;
}

/** The guide of a link row: Business Central for its kind, else Tally. */
export function guideKindOf(row: Pick<Connection, "detail">): GuideKind {
  return isBcKind(row.detail?.connector_kind) ? BC_KIND : "tally";
}

/**
 * What a link row that needs an admin offers: the button for a member with
 * `integrations:manage` while the guide is on, the words for each other
 * member, else nothing. No button that the member cannot use (§3.11.6).
 */
export function linkReconnectOffer(
  row: Connection,
  canManage: boolean,
  guideOn: boolean,
): "button" | "ask" | null {
  if (!isLinkRow(row) || !row.link_attention) return null;
  if (!canManage) return "ask";
  return guideOn ? "button" : null;
}

/** The address with the deep link taken out, so a reload does not open the dialog again. */
export function withoutReconnect(pathname: string, params: { toString(): string }): string {
  const next = new URLSearchParams(params.toString());
  next.delete(RECONNECT_PARAM);
  const q = next.toString();
  return q ? `${pathname}?${q}` : pathname;
}

/**
 * The link row that the deep link names, or null. The row must exist and need
 * an admin. Any other name does nothing: the link never opens a dialog for a
 * row that is well, and never for a name that the list does not hold.
 */
export function reconnectTarget(
  params: { get(name: string): string | null },
  rows: readonly Connection[] | null | undefined,
): Connection | null {
  const name = params.get(RECONNECT_PARAM);
  if (!name) return null;
  return (rows ?? []).find((r) => isLinkRow(r) && r.detail?.name === name && Boolean(r.link_attention)) ?? null;
}
