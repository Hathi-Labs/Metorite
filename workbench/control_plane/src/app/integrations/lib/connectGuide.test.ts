// LCJ-1 (task 5677): the guide of Connect Tally and Connect Business Central.
// The step lists, "Copy these steps", the Add-menu entries, the live line and
// the name match with SETUP_GUIDE.md and the setup page of the connector.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { productName } from "@/lib/brand";

import ConnectionList from "../components/ConnectionList";
import { GuideSteps, GuideTrouble } from "../components/ConnectGuideModal";
import { DOWNLOAD_LABEL } from "../components/ConnectorDownloadButton";
import {
  LIVE_POLL_DEADLINE_MS,
  LIVE_POLL_MS,
  PICTURE_SLOTS,
  bcSteps,
  connectGuideOf,
  copyText,
  guideEntries,
  guideKindOf,
  lineWaits,
  linkReconnectHref,
  linkReconnectOffer,
  liveLine,
  reconnectTarget,
  startLivePoll,
  TALLY_JOB,
  tallyJobOn,
  tallySteps,
  troubleItems,
  waitingLine,
  withoutReconnect,
} from "./connectGuide";
import { acceptedStampOf } from "./connectorLink";
import type { Connection } from "./connections";

const REPO = join(__dirname, "../../../../../..");
const BRIDGE = join(REPO, "apps/connectors/tally_bridge");
const GUIDE = readFileSync(join(BRIDGE, "SETUP_GUIDE.md"), "utf-8");
const PAGE = readFileSync(join(BRIDGE, "tally_bridge/setup/static/setup.html"), "utf-8");
const PAGE_TSX = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
const noop = () => undefined;

/** The two files name the product "Metorite". The page puts the brand in its place. */
const asFiles = (name: string) => name.replaceAll(productName(), "Metorite");

/** The `<h1>` texts of setup.html, in order, with the tags taken out. */
function pageHeadings(): string[] {
  return [...PAGE.matchAll(/<h1[^>]*>([\s\S]*?)<\/h1>/g)].map((m) => m[1].replace(/<[^>]+>/g, "").trim());
}

describe("the Tally steps", () => {
  it("are 8 short steps, each with a name and a text", () => {
    const steps = tallySteps();
    expect(steps).toHaveLength(8);
    for (const s of steps) {
      expect(s.name.length).toBeGreaterThan(0);
      expect(s.text.split(/\s+/).length).toBeLessThanOrEqual(30);
    }
  });
  it("puts the picture slot on step 3, the Tally setting, with no picture yet", () => {
    expect(tallySteps()[2].name).toBe("Turn on the Tally connection");
    expect(tallySteps()[2].picture).toBe("tally-server-setting");
    expect(PICTURE_SLOTS["tally-server-setting"]).toBeNull();
    const html = renderToStaticMarkup(createElement(GuideSteps, { kind: "tally", downloadHref: null, onCopy: noop }));
    expect(html).not.toContain("<img");
  });
  it("name the product through the brand layer", () => {
    expect(tallySteps().map((s) => s.name)).toContain(`What may ${productName()} read?`);
  });
});

describe("the Business Central steps", () => {
  it("are their own list, with the web service key and Test connection", () => {
    const steps = bcSteps();
    expect(steps.map((s) => s.name)).toContain("Get a web service key");
    expect(steps.map((s) => s.text).join(" ")).toContain("Test connection");
    expect(steps.map((s) => s.name)).not.toContain("Turn on the Tally connection");
  });
});

describe("the step names match SETUP_GUIDE.md and the setup page", () => {
  it("each Tally step before the wizard is a bold lead of SETUP_GUIDE.md", () => {
    for (const s of tallySteps().filter((x) => !x.card)) {
      expect(GUIDE, s.name).toContain(`**${asFiles(s.name)}.**`);
    }
  });
  it("each Tally card step is a numbered heading of SETUP_GUIDE.md, in order", () => {
    const headings = [...GUIDE.matchAll(/^### \d+\. (.+)$/gm)].map((m) => m[1].trim());
    const cards = tallySteps().filter((x) => x.card).map((x) => asFiles(x.name));
    let at = -1;
    for (const name of cards) {
      const next = headings.indexOf(name);
      expect(next, name).toBeGreaterThan(at);
      at = next;
    }
  });
  it("each card step of both kinds is a card heading of the setup page, in order", () => {
    const headings = pageHeadings();
    for (const steps of [tallySteps(), bcSteps()]) {
      let at = -1;
      for (const name of steps.filter((x) => x.card).map((x) => asFiles(x.name))) {
        const next = headings.indexOf(name);
        expect(next, name).toBeGreaterThan(at);
        at = next;
      }
    }
  });
});

describe("Copy these steps", () => {
  it("is the numbered list as text, with the download link", () => {
    const text = copyText("tally", "https://mcp.example.test/connectors/download/installer");
    const lines = text.split("\n");
    expect(lines[0]).toBe(`Connect TallyPrime to ${productName()}`);
    expect(lines[1]).toBe("Download the program: https://mcp.example.test/connectors/download/installer");
    expect(lines.slice(2)).toHaveLength(8);
    expect(lines[2]).toMatch(/^1\. Pick the machine\. /);
    expect(lines[9]).toMatch(/^8\. Connected\. /);
    expect(text).toContain(`6. What may ${productName()} read? Tick`);
    expect(text).not.toContain("?.");
  });
  it("has no download line with no address", () => {
    expect(copyText("tally", null)).not.toContain("Download");
    expect(copyText("business-central", null).split("\n")[0]).toBe(
      `Connect Business Central (on-premises) to ${productName()}`,
    );
  });
});

describe("the Download button", () => {
  it("shows only when the page passes an address (`link_download`)", () => {
    const on = renderToStaticMarkup(
      createElement(GuideSteps, { kind: "tally", downloadHref: "https://x.test/installer", onCopy: noop }),
    );
    const off = renderToStaticMarkup(createElement(GuideSteps, { kind: "tally", downloadHref: null, onCopy: noop }));
    expect(on).toContain(`>${DOWNLOAD_LABEL}<`);
    expect(on).toContain('href="https://x.test/installer"');
    expect(off).not.toContain(DOWNLOAD_LABEL);
    expect(off).toContain("Copy these steps");
  });
  it("is passed only with the download signal of the connections read", () => {
    expect(PAGE_TSX).toMatch(/<ConnectGuideModal[\s\S]*?download=\{linkOn && downloadFlag\.data === true\}/);
  });
});

describe("Having trouble?", () => {
  it("lists the top causes of Tally", () => {
    expect(troubleItems("tally").map((t) => t.problem)).toEqual([
      "Windows warns about the program",
      "TallyPrime is not found",
      "The code ended",
      "No company shows",
      "The computer is off",
      "TallyPrime is closed, or its server setting is off",
      "A proxy blocks the connection",
      "The clock is wrong",
    ]);
    expect(renderToStaticMarkup(createElement(GuideTrouble, { kind: "tally" }))).toContain("Having trouble?");
  });
});

describe("the Add-menu entries", () => {
  it("show only with both signals", () => {
    expect(guideEntries(true, true).map((e) => e.label)).toEqual([
      "Connect Tally",
      "Connect Business Central (on-premises)",
    ]);
    expect(guideEntries(true, false)).toEqual([]);
    expect(guideEntries(false, true)).toEqual([]);
    expect(guideEntries(false, false)).toEqual([]);
  });
  it("read `connect_guide` of the connections read, and anything else is off", () => {
    expect(connectGuideOf({ connect_guide: true })).toBe(true);
    expect(connectGuideOf({ connect_guide: "true" })).toBe(false);
    expect(connectGuideOf({})).toBe(false);
    expect(connectGuideOf(null)).toBe(false);
  });
  it("sit after Connect a computer, which keeps its own gate", () => {
    const pair = PAGE_TSX.indexOf('label: "Connect a computer"');
    const guides = PAGE_TSX.indexOf("...guides.map(");
    expect(pair).toBeGreaterThan(-1);
    expect(guides).toBeGreaterThan(pair);
    expect(PAGE_TSX).toMatch(/const guideFlag = api\.connectGuideOn\(list\.data\);/);
    expect(PAGE_TSX).toMatch(/const guides = useMemo\(\(\) => guideEntries\(linkOn, guideFlag\), \[linkOn, guideFlag\]\);/);
    expect(PAGE_TSX).not.toMatch(/getConnectGuideFlag/);
  });
});

describe("the connect-tally job of the guide (LCJ-1e, task 5838)", () => {
  /**
   * The page's own chain, line for line. The source checks below hold the page
   * to it: `mcpOpen`, then `linkOn`, then the entries, then the job.
   */
  function jobMounts(a: { canManage: boolean; listRead: boolean; linkFlag: boolean; guideFlag: boolean }): boolean {
    const canRead = true;
    const mcpOpen = canRead && a.canManage && a.listRead;
    const linkOn = mcpOpen && a.linkFlag;
    return tallyJobOn(guideEntries(linkOn, a.guideFlag));
  }
  const ON = { canManage: true, listRead: true, linkFlag: true, guideFlag: true };

  it("mounts for a manager when both flags hold the org", () => {
    expect(jobMounts(ON)).toBe(true);
  });
  it("does nothing with the connect_guide flag off", () => {
    expect(jobMounts({ ...ON, guideFlag: false })).toBe(false);
  });
  it("does nothing with the link_connectors flag off, the Add menu's other gate", () => {
    expect(jobMounts({ ...ON, linkFlag: false })).toBe(false);
  });
  it("does nothing for a member who may not add (no integrations:manage)", () => {
    expect(jobMounts({ ...ON, canManage: false })).toBe(false);
  });
  it("does nothing before the connection list is read, when the dialog has no rows", () => {
    expect(jobMounts({ ...ON, listRead: false })).toBe(false);
  });
  it("needs the Tally entry itself, not any entry", () => {
    expect(tallyJobOn([])).toBe(false);
    expect(tallyJobOn([{ kind: "tally", label: "Connect Tally" }])).toBe(true);
    expect(tallyJobOn(guideEntries(true, true).filter((e) => e.kind !== "tally"))).toBe(false);
  });
  it("the page holds the same chain, and the job opens the Tally dialog", () => {
    expect(PAGE_TSX).toMatch(/const canManage = hasFeature && consoleGate\.canManage;/);
    expect(PAGE_TSX).toMatch(/const mcpOpen = canRead && canManage && list\.data !== null;/);
    expect(PAGE_TSX).toMatch(/const linkOn = mcpOpen && linkFlag\.data === true;/);
    expect(PAGE_TSX).toMatch(
      /\{tallyJobOn\(guides\) && \(\s*<ShellJob id=\{TALLY_JOB\} ungated onOpen=\{\(\) => setGuide\("tally"\)\} \/>\s*\)\}/,
    );
    // One mount, and the address never decides who may open it.
    expect(PAGE_TSX.match(/<ShellJob id=\{TALLY_JOB\}/g)).toHaveLength(1);
    expect(PAGE_TSX).not.toMatch(/get\("do"\)/);
    expect(TALLY_JOB).toBe("connect-tally");
  });
});

describe("the live line after the approval", () => {
  const row = (status: string, extra: Partial<Connection> = {}): Connection =>
    ({
      id: "mcp:tally-office-pc",
      kind: "mcp",
      status,
      last_error: null,
      last_sync_at: null,
      detail: { name: "tally-office-pc", transport: "link", machine: "OFFICE-PC", notice_accepted_at: "2026-12-09T10:00:00Z" },
      ...extra,
    }) as unknown as Connection;
  const now = Date.parse("2026-12-09T10:02:00Z");

  it("waits while the row waits, or is not read yet", () => {
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", null, now)).toBe("Waiting for OFFICE-PC to confirm…");
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [row("needs_reconnect")], now)).toBe(
      "Waiting for OFFICE-PC to confirm…",
    );
  });
  it("says Connected when the row is connected", () => {
    const polled = { last_sync_at: "2026-12-09T10:01:00Z" };
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [row("connected", polled)], now)).toBe(
      "Connected. TallyPrime is open.",
    );
    expect(liveLine("business-central", "OFFICE-PC", "tally-office-pc", [row("connected", polled)], now)).toBe(
      "Connected. Business Central answers.",
    );
  });
  it("says Connected for a first poll when the stamp differs from the prior stamp", () => {
    // The stamp (10:00) is far older than the client clock (now 10:02), and it still counts.
    const first = row("needs_reconnect", { link_first_poll_at: "2026-12-09T10:01:00Z" });
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [first], now, "2026-12-08T08:00:00Z")).toBe(
      "Connected. TallyPrime is open.",
    );
    expect(liveLine("business-central", "OFFICE-PC", "tally-office-pc", [first], now, "2026-12-08T08:00:00Z")).toBe(
      "Connected. Business Central answers.",
    );
    const synced = row("connected", { last_sync_at: "2026-12-09T10:01:00Z" });
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [synced], now, "2026-12-08T08:00:00Z")).toBe(
      "Connected. TallyPrime is open.",
    );
  });
  it("says Connected for a first pair, with no prior row", () => {
    const first = row("needs_reconnect", { link_first_poll_at: "2026-12-09T10:01:00Z" });
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [first], now, null)).toBe("Connected. TallyPrime is open.");
  });
  it("waits for a first poll of the old pairing, with the stamp unchanged", () => {
    const old = row("needs_reconnect", { link_first_poll_at: "2026-12-09T10:01:00Z" });
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [old], now, "2026-12-09T10:00:00Z")).toBe(
      "Waiting for OFFICE-PC to confirm…",
    );
  });
  it("waits when a needs_reconnect row has no first poll", () => {
    const none = row("needs_reconnect", { link_first_poll_at: null });
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [none], now, null)).toBe(
      "Waiting for OFFICE-PC to confirm…",
    );
  });
  it("does not say TallyPrime is open for a connected row that never polled", () => {
    const line = liveLine("tally", "OFFICE-PC", "tally-office-pc", [row("connected")], now);
    expect(line).not.toBe("Connected. TallyPrime is open.");
  });
  it("waits on a row with the prior stamp, whatever its state", () => {
    const prior = "2026-12-09T10:00:00Z";
    const polled = { last_sync_at: "2026-12-09T10:01:00Z" };
    const waiting = "Waiting for OFFICE-PC to confirm…";
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [row("connected", polled)], now, prior)).toBe(waiting);
    expect(
      liveLine("tally", "OFFICE-PC", "tally-office-pc", [row("error", { last_error: "link_source_down" })], now, prior),
    ).toBe(waiting);
    const fresh = row("connected", {
      ...polled,
      detail: { name: "tally-office-pc", transport: "link", notice_accepted_at: "2026-12-09T10:05:30Z" },
    } as Partial<Connection>);
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [fresh], now, prior)).toBe("Connected. TallyPrime is open.");
  });
  it("waits on a row with no valid stamp when the prior stamp is set", () => {
    const bad = row("connected", {
      last_sync_at: "2026-12-09T10:01:00Z",
      detail: { name: "tally-office-pc", transport: "link", notice_accepted_at: "not a date" },
    } as Partial<Connection>);
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [bad], now, null)).toBe("Waiting for OFFICE-PC to confirm…");
  });
  it("reads no client clock for the stamp: a clock far ahead or behind changes nothing", () => {
    const first = row("needs_reconnect", { link_first_poll_at: "2026-12-09T10:01:00Z" });
    const spy = vi.spyOn(Date, "now");
    for (const clock of [Date.parse("2030-01-01T00:00:00Z"), Date.parse("2020-01-01T00:00:00Z")]) {
      spy.mockReturnValue(clock);
      expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [first], now, "2026-12-08T08:00:00Z")).toBe(
        "Connected. TallyPrime is open.",
      );
      expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [first], now, "2026-12-09T10:00:00Z")).toBe(
        "Waiting for OFFICE-PC to confirm…",
      );
    }
    spy.mockRestore();
  });
  it("notes the stamp of the link row of the name before the approval", () => {
    expect(acceptedStampOf([row("connected")], "tally-office-pc")).toBe("2026-12-09T10:00:00Z");
    expect(acceptedStampOf([row("connected")], "other")).toBeNull();
    expect(acceptedStampOf(null, "tally-office-pc")).toBeNull();
  });
  it("takes the line of the list for a closed TallyPrime and an old wait", () => {
    expect(
      liveLine("tally", "OFFICE-PC", "tally-office-pc", [row("error", { last_error: "link_source_down" })], now),
    ).toBe("TallyPrime is closed on OFFICE-PC.");
    expect(
      liveLine("tally", "OFFICE-PC", "tally-office-pc", [row("needs_reconnect")], Date.parse("2026-12-09T10:30:00Z")),
    ).toBe("Connect this computer again.");
  });
});

// ── Task 5868: the done step re-reads the list while its line waits ─────────
describe("the live poll of the done step", () => {
  it("re-reads on the interval, and not before the first tick", () => {
    vi.useFakeTimers();
    try {
      const reread = vi.fn();
      const stop = startLivePoll(reread);
      vi.advanceTimersByTime(LIVE_POLL_MS - 1);
      expect(reread).not.toHaveBeenCalled();
      vi.advanceTimersByTime(1);
      expect(reread).toHaveBeenCalledTimes(1);
      vi.advanceTimersByTime(LIVE_POLL_MS * 2);
      expect(reread).toHaveBeenCalledTimes(3);
      stop();
    } finally {
      vi.useRealTimers();
    }
  });
  it("stops when the caller stops it (Connected, a closed dialog or an unmount)", () => {
    vi.useFakeTimers();
    try {
      const reread = vi.fn();
      const stop = startLivePoll(reread);
      vi.advanceTimersByTime(LIVE_POLL_MS);
      stop();
      vi.advanceTimersByTime(LIVE_POLL_DEADLINE_MS);
      expect(reread).toHaveBeenCalledTimes(1);
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
  it("stops at the deadline and leaves no timer", () => {
    vi.useFakeTimers();
    try {
      const reread = vi.fn();
      startLivePoll(reread);
      vi.advanceTimersByTime(LIVE_POLL_DEADLINE_MS);
      const atDeadline = reread.mock.calls.length;
      expect(atDeadline).toBe(Math.floor(LIVE_POLL_DEADLINE_MS / LIVE_POLL_MS));
      vi.advanceTimersByTime(LIVE_POLL_DEADLINE_MS);
      expect(reread).toHaveBeenCalledTimes(atDeadline);
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
  it("is short and bounded", () => {
    expect(LIVE_POLL_MS).toBeGreaterThanOrEqual(2_000);
    expect(LIVE_POLL_MS).toBeLessThanOrEqual(5_000);
    expect(LIVE_POLL_DEADLINE_MS).toBe(120_000);
  });
  it("calls only the waiting line a wait", () => {
    const wait = "Waiting for OFFICE-PC to confirm…";
    expect(liveLine("tally", "OFFICE-PC", "tally-office-pc", [])).toBe(wait);
    expect(lineWaits(wait, "OFFICE-PC")).toBe(true);
    expect(lineWaits("Connected. TallyPrime is open.", "OFFICE-PC")).toBe(false);
    expect(lineWaits("Connect this computer again.", "OFFICE-PC")).toBe(false);
    expect(waitingLine("")).toBe("Waiting for the computer to confirm…");
  });
  it("starts in the done step only, while the line waits, and clears the timer on unmount", () => {
    const src = readFileSync(join(__dirname, "../components/ConnectGuideModal.tsx"), "utf-8");
    // The line is the done step's slot, so no poll runs on an earlier step.
    expect(src).toMatch(/doneLine=\{[\s\S]*?<GuideLiveLine/);
    expect(src).toMatch(/if \(!waits\) return;\s*return startLivePoll\(/);
    expect(src).toMatch(/\}, \[waits\]\);/);
  });
  it("re-reads through the cache seam of the page, with no second fetch path", () => {
    expect(PAGE_TSX).toMatch(/<ConnectGuideModal[\s\S]*?onPoll=\{refreshConnectionsList\}/);
    const src = readFileSync(join(__dirname, "../components/ConnectGuideModal.tsx"), "utf-8");
    expect(src).not.toMatch(/fetch\(|api\./);
  });
});

// LCJ-5 (task 5879): "Connect again" on a link row that needs an admin, and the deep link of the bell.
describe("connect again on a link row", () => {
  const NEEDS_PY = readFileSync(join(REPO, "apps/services/gateway/gateway/routes/shell/needs.py"), "utf-8");
  const link = (extra: Partial<Connection> = {}, detail: Record<string, string> = {}): Connection =>
    ({
      id: "mcp:tally-office",
      kind: "mcp",
      provider: "mcp:tally-office",
      app: "mcp",
      label: "tally-office",
      status: "needs_reconnect",
      last_error: "link_revoked",
      last_sync_at: null,
      link_attention: "needs_pairing",
      detail: { name: "tally-office", transport: "link", machine: "OFFICE-PC", ...detail },
      ...extra,
    }) as unknown as Connection;
  const list = (rows: Connection[], canManage: boolean, guideOn: boolean) =>
    renderToStaticMarkup(
      createElement(ConnectionList, { rows, total: rows.length, loading: false, onOpen: noop, canManage, guideOn }),
    );

  it("offers the button to an admin while the guide is on, and the ask line to each other member", () => {
    expect(linkReconnectOffer(link(), true, true)).toBe("button");
    expect(linkReconnectOffer(link(), false, true)).toBe("ask");
    expect(linkReconnectOffer(link(), false, false)).toBe("ask");
    expect(linkReconnectOffer(link(), true, false)).toBeNull();
    expect(linkReconnectOffer(link({ link_attention: null }), true, true)).toBeNull();
    const url = link({ detail: { name: "web", transport: "http" } } as Partial<Connection>);
    expect(linkReconnectOffer(url, true, true)).toBeNull();
  });

  it("draws one Connect again on the row for an admin, and no button for a member", () => {
    const admin = list([link()], true, true);
    expect(admin).toContain('data-link-reconnect="button"');
    expect(admin).not.toContain("data-api-reconnect");
    expect(admin.match(/Connect again<\//g)).toHaveLength(1);
    const member = list([link()], false, true);
    expect(member).toContain('data-link-reconnect="ask"');
    expect(member).toContain("Ask an admin to connect it again.");
    expect(member).not.toMatch(/Connect again<\//);
    expect(list([link({ link_attention: null, status: "connected", last_error: null })], true, true)).not.toContain(
      "data-link-reconnect",
    );
  });

  it("opens the guide of the row's kind", () => {
    expect(guideKindOf(link())).toBe("tally");
    expect(guideKindOf(link({}, { connector_kind: "business-central" }))).toBe("business-central");
  });

  it("builds the same deep link as the bell item of the gateway", () => {
    expect(linkReconnectHref("tally-office")).toBe("/integrations?view=connections&reconnect=tally-office");
    expect(NEEDS_PY).toContain('return f"/integrations?view=connections&reconnect={name}"');
  });

  it("opens only a named link row that needs an admin, and the address drops the link", () => {
    const params = new URLSearchParams("view=connections&reconnect=tally-office");
    expect(reconnectTarget(params, [link()])?.id).toBe("mcp:tally-office");
    expect(reconnectTarget(params, [link({ link_attention: null })])).toBeNull();
    expect(reconnectTarget(new URLSearchParams("reconnect=other"), [link()])).toBeNull();
    expect(reconnectTarget(new URLSearchParams("view=connections"), [link()])).toBeNull();
    expect(reconnectTarget(params, null)).toBeNull();
    expect(withoutReconnect("/integrations", params)).toBe("/integrations?view=connections");
    expect(withoutReconnect("/integrations", new URLSearchParams("reconnect=x"))).toBe("/integrations");
  });

  it("opens the dialog on the code step from the row and from the deep link", () => {
    expect(PAGE_TSX).toMatch(/codeFocus=\{guideAgain !== null\}/);
    // The approval keeps the name of the row, so Connect again never makes a second row.
    expect(PAGE_TSX).toMatch(/reconnectName=\{guideAgain\}/);
    expect(PAGE_TSX).toMatch(/reconnectTarget\(searchParams, list\.data\)/);
    const modal = readFileSync(join(__dirname, "../components/ConnectorPairModal.tsx"), "utf-8");
    expect(modal).toMatch(/autoFocus=\{codeFocus\}/);
  });
});
