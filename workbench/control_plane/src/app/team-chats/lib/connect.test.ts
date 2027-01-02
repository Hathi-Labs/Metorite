/**
 * Connect WhatsApp (TC-WA-3, `team_chats.md` §7.12.6): which screen for which
 * answer, when the dialog asks again, the QR code, the second admin, the
 * requests, and where the QR code never goes.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  cancelWhatsApp,
  connectWhatsApp,
  disconnectWhatsApp,
  setWhatsAppTeam,
  linkWhatsAppGroup,
  readWhatsApp,
  readWhatsAppGroups,
  unlinkWhatsAppGroup,
  type TeamChat,
  type WaStatus,
} from "./api";
import {
  NO_READER_LINE,
  POLL_MS,
  RISK_WORDS,
  askDisconnect,
  countsAgain,
  disconnectWords,
  TEAM_WORDS,
  entryLabel,
  entryShows,
  groupSize,
  holeLine,
  holeLines,
  lastMessageLine,
  mayLink,
  mayStart,
  pickNotice,
  polls,
  riskWords,
  qrChanged,
  screenOf,
  stateLine,
  stateTitle,
  stateTone,
  allReaders,
  stayingReaders,
  UNLINK_LINE,
  unlinkLineShows,
  unlinkQuestion,
  teamLine,
} from "./connect";
import { COPIES_STAY, ERROR_CODES, errorWords, groupNotice } from "./words";

const QR = "2@FAKE-NOT-A-REAL-CODE";
const status = (over: Partial<WaStatus> = {}): WaStatus => ({
  state: "none",
  name: "",
  last_message_at: null,
  pairing_by_other: false,
  holes: { count: 0, oldest_from: null, shown: [] },
  ...over,
});
const at = (d: number, h: number, m = 0) => new Date(2026, 11, d, h, m).toISOString();
const NOW = new Date(2026, 11, 12, 12);

describe("the screen of each answer", () => {
  it("shows the words of the risk before any QR code", () => {
    expect(screenOf(status(), true)).toBe("risk");
    expect(screenOf(status({ state: "logged_out" }), true)).toBe("risk");
    expect(screenOf(status({ state: "banned" }), true)).toBe("risk");
    // A connected number never goes back to the risk step.
    expect(screenOf(status({ state: "connected" }), true)).toBe("connected");
  });

  it("gives the QR code to the admin who started, and a wait to the others", () => {
    expect(screenOf(status({ state: "pairing", qr: QR }), false)).toBe("qr");
    expect(screenOf(status({ state: "pairing" }), false)).toBe("starting");
    expect(screenOf(status({ state: "pairing", pairing_by_other: true }), false)).toBe("by_other");
    // A second admin never gets a QR code, even if one came by mistake.
    expect(screenOf(status({ state: "pairing", pairing_by_other: true, qr: QR }), false)).toBe("by_other");
  });

  it("names each state", () => {
    expect(screenOf(null, false)).toBe("loading");
    expect(screenOf(status(), false)).toBe("none");
    expect(screenOf(status({ state: "connected" }), false)).toBe("connected");
    expect(screenOf(status({ state: "disconnected" }), false)).toBe("lost");
    expect(screenOf(status({ state: "logged_out" }), false)).toBe("logged_out");
    expect(screenOf(status({ state: "banned" }), false)).toBe("banned");
  });

  it("says each state in the words of the spec", () => {
    expect(stateTitle("connected")).toBe("Connected");
    expect(stateTitle("none")).toBe("Not connected");
    expect(stateTitle("logged_out")).toBe("WhatsApp logged this device out");
    expect(stateTitle("banned")).toBe("WhatsApp blocked or banned this number");
    expect(stateLine("by_other")).toContain("A connection is in progress");
    expect(stateLine("logged_out")).toContain("Connect again");
    expect([stateTone("connected"), stateTone("banned"), stateTone("logged_out")]).toEqual([
      "success",
      "destructive",
      "warning",
    ]);
  });

  it("lets the admin start only from a state with no number", () => {
    expect(["none", "logged_out", "banned"].every((s) => mayStart(screenOf(status({ state: s as never }), false)))).toBe(true);
    expect(["connected", "pairing", "disconnected"].some((s) => mayStart(screenOf(status({ state: s as never }), false)))).toBe(false);
  });
});

describe("the poll and the QR code", () => {
  it("asks each 2 seconds while a pairing runs, and stops after", () => {
    expect(POLL_MS).toBe(2000);
    expect(["qr", "starting", "by_other"].every((s) => polls(s as never))).toBe(true);
    expect(["connected", "none", "risk", "lost", "logged_out", "banned", "loading"].some((s) => polls(s as never))).toBe(false);
  });

  it("draws a new QR code when it changes, and not before", () => {
    expect(qrChanged(null, status({ state: "pairing", qr: QR }))).toBe(true);
    expect(qrChanged(QR, status({ state: "pairing", qr: QR }))).toBe(false);
    expect(qrChanged(QR, status({ state: "pairing", qr: `${QR}-2` }))).toBe(true);
    expect(qrChanged(QR, status({ state: "connected" }))).toBe(true);
  });
});

describe("the entry next to Add a group", () => {
  it("hides for an org off the flag and for a member who is no admin", () => {
    for (const code of ["off", "not_found", "not_allowed", "signed_out"]) expect(entryShows(code)).toBe(false);
    expect(entryShows(null)).toBe(true);
    // A service that does not answer still shows the entry. The dialog says why.
    expect(entryShows("wa_unavailable")).toBe(true);
  });

  it("says Connect WhatsApp until the number is connected", () => {
    expect(entryLabel(null)).toBe("Connect WhatsApp");
    expect(entryLabel("logged_out")).toBe("Connect WhatsApp");
    expect(entryLabel("connected")).toBe("WhatsApp");
  });
});

describe("the words", () => {
  it("say the risk as the spec does (§7.12)", () => {
    const all = RISK_WORDS.join(" ");
    for (const part of ["not WhatsApp's official connection", "can block a number", "one to two weeks", "Never use the number of a person", "post the notice"]) {
      expect(all).toContain(part);
    }
  });

  it("say what the number does for the team, and only where the company can turn it on (WN-10)", () => {
    expect(riskWords(null)).toEqual(RISK_WORDS);
    expect(riskWords(status())).toEqual(RISK_WORDS);
    expect(riskWords(status({ team: false })).at(-1)).toContain("only after you turn it on");
    const all = TEAM_WORDS.join(" ");
    for (const part of ["WhatsApp can block a number", "linked their phone and said yes", "never writes to a customer"]) {
      expect(all).toContain(part);
    }
    expect(teamLine(false)).toMatch(/^Off\./);
    expect(teamLine(true)).toContain("My Profile");
  });

  it("say when messages may be missing, and the last message", () => {
    expect(holeLine({ from: at(11, 5), to: at(11, 5) }, NOW)).toMatch(/^Messages may be missing at 11 Dec, .+\.$/);
    expect(holeLine({ from: at(11, 5), to: at(11, 6, 30) }, NOW)).toMatch(
      /^Messages may be missing from 11 Dec, .+ to 11 Dec, .+\.$/,
    );
    expect(holeLine({ from: at(11, 5), to: at(15, 6) }, NOW, 2)).toMatch(
      /^Messages may be missing at 2 times between 11 Dec, .+ and 15 Dec, .+\.$/,
    );
    const holes = { count: 3, oldest_from: at(10, 1), shown: [{ from: at(11, 5), to: at(11, 6) }] };
    expect(holeLines(holes, NOW)).toHaveLength(2);
    expect(holeLines(holes, NOW)[1]).toBe("2 more times may have missing messages.");
    expect(lastMessageLine(null)).toBe("No message yet.");
    expect(lastMessageLine(at(12, 10, 5), NOW)).toMatch(/^Last message 12 Dec, .+\.$/);
    expect([groupSize(1), groupSize(3)]).toEqual(["1 person", "3 people"]);
  });

  it("give each code of Connect WhatsApp its own sentence", () => {
    for (const code of ["risk_not_read", "pairing_by_other", "exists", "full", "try_again", "wa_unavailable", "not_connected", "no_notice", "linked", "not_linked"]) {
      expect(ERROR_CODES, code).toContain(code);
      expect(errorWords(code)).toMatch(/\.$/);
    }
  });
});

// ── The requests ────────────────────────────────────────────────────────────

const calls: { url: string; init: RequestInit }[] = [];
let answer: () => Response;
const json = (body: unknown, code = 200) => new Response(JSON.stringify(body), { status: code });

beforeEach(() => {
  calls.length = 0;
  answer = () => json(status());
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    calls.push({ url, init });
    return answer();
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("the requests", () => {
  it("send each path as a literal, and no value in a URL", async () => {
    await readWhatsApp();
    await connectWhatsApp();
    await cancelWhatsApp();
    answer = () => json({ groups: [] });
    expect(await readWhatsAppGroups()).toEqual({ groups: [], filesOn: false, answersOpen: false });
    answer = () => json({ chat: {}, joined: false });
    await linkWhatsAppGroup({ group_id: "1@g.us", title: "T", readers: ["a@x.test"], keep_days: 90, notice_confirmed: true });
    answer = () => json({ status: "unlinked" });
    await unlinkWhatsAppGroup("1@g.us");
    answer = () => json(status());
    await disconnectWhatsApp();
    await setWhatsAppTeam(true);
    await setWhatsAppTeam(false);
    expect(calls.map((c) => `${c.init.method ?? "GET"} ${c.url}`)).toEqual([
      "GET /api/team-chats/whatsapp",
      "POST /api/team-chats/whatsapp/connect",
      "POST /api/team-chats/whatsapp/cancel",
      "GET /api/team-chats/whatsapp/groups",
      "POST /api/team-chats/whatsapp/link",
      "POST /api/team-chats/whatsapp/unlink",
      "POST /api/team-chats/whatsapp/disconnect",
      "POST /api/team-chats/whatsapp/team",
      "POST /api/team-chats/whatsapp/team",
    ]);
    expect(JSON.parse(String(calls[7].init.body))).toEqual({ on: true, risk_read: true });
    expect(JSON.parse(String(calls[8].init.body))).toEqual({ on: false });
    expect(JSON.parse(String(calls[1].init.body))).toEqual({ risk_read: true });
    expect(JSON.parse(String(calls[5].init.body))).toEqual({ group_id: "1@g.us" });
    expect(calls.every((c) => c.init.cache === "no-store")).toBe(true);
  });

  it("turns a refusal into our sentence for its code", async () => {
    answer = () => json({ detail: { code: "pairing_by_other", message: "x" } }, 409);
    await expect(connectWhatsApp()).rejects.toMatchObject({ code: "pairing_by_other" });
    answer = () => json({ detail: { code: "not_found", message: "x" } }, 404);
    await expect(readWhatsApp()).rejects.toMatchObject({ code: "off" });
  });
});

describe("the QR code stays in memory", () => {
  const read = (file: string) => readFileSync(path.join(__dirname, file), "utf-8");

  it("never goes to storage, a log, a URL or a report", () => {
    for (const file of ["../components/WhatsAppDialog.tsx", "connect.ts", "api.ts"]) {
      const code = read(file);
      expect(code, file).not.toMatch(/localStorage|sessionStorage|console\.|captureException|reportError/);
      expect(code, file).not.toMatch(/[?&]qr=|searchParams[^\n]*qr|toDataURL/);
    }
  });

  it("the dialog draws it on a canvas, from the string of the server", () => {
    expect(read("../components/WhatsAppDialog.tsx")).toMatch(/toCanvas\(canvas\.current, qr,/);
  });
});

describe("what a Disconnect and an Unlink do to the files (team_chats.md §7.15.9)", () => {
  it("off the flag, the words are the ones of before", () => {
    expect(disconnectWords(false)).toBe(
      "The number stops bringing in new messages. The messages that are here stay. You can connect again later.",
    );
    expect(UNLINK_LINE).toBe(
      "Unlink stops new messages. The messages that are here stay until you remove the group.",
    );
  });

  it("on the flag, they say what stays and what goes", () => {
    expect(disconnectWords(true)).toBe(
      "The number stops bringing in new messages. The messages that are here stay. " +
        "The photos and files that the number brought in are deleted. The ones from an exported file stay. " +
        "Copies of files that a person saved stay with that person. You can connect again later.",
    );
  });

  it("a Disconnect names the files that exist, also for a company that left the flag", () => {
    for (const on of [false, true]) {
      expect(disconnectWords(on, 1204)).toBe(
        "The number stops bringing in new messages. The messages that are here stay. " +
          "The 1,204 photos and files that the number brought in are deleted. The ones from an exported file stay. " +
          "Copies of files that a person saved stay with that person. You can connect again later.",
      );
      expect(disconnectWords(on, 1)).toContain("The photo or file that the number brought in is deleted.");
    }
    expect(disconnectWords(false, 0)).toBe(disconnectWords(false));
  });

  it("the question of an Unlink says how many go, what stays, and what the button does", () => {
    expect(unlinkQuestion(3)).toEqual({
      body:
        "New messages stop coming in. The messages that are here stay. " +
        "The 3 photos and files that the number brought to the group are deleted. The ones from an exported file stay. " +
        "Copies of files that a person saved stay with that person. A new link does not bring back a deleted file.",
      button: "Unlink and delete 3 files",
    });
    expect(unlinkQuestion(1).body).toContain("The photo or file that the number brought to the group is deleted.");
    expect(unlinkQuestion(1).button).toBe("Unlink and delete 1 file");
    expect(unlinkQuestion(3).body).toContain(COPIES_STAY);
  });

  it("an Unlink of a group that the number left says so, and gives no number", () => {
    expect(unlinkQuestion(null)).toEqual({
      body:
        "This group is not in the list any more. New messages stop coming in. The messages that are here stay. " +
        "The photos and files that the number brought to the group are deleted. The ones from an exported file stay. " +
        "Copies of files that a person saved stay with that person. A new link does not bring back a deleted file.",
      button: "Unlink",
    });
  });

  it("an Unlink that ends Mira's answers says it, with files and with none", () => {
    const answers = "Mira's answers in this group end, and she forgets what she may share.";
    expect(unlinkQuestion(0, true)).toEqual({
      body: `New messages stop coming in. The messages that are here stay. ${answers}`,
      button: "Unlink",
    });
    expect(unlinkQuestion(3, true)).toEqual({
      body: `${unlinkQuestion(3).body} ${answers}`,
      button: "Unlink and delete 3 files",
    });
    const g = { id: "g", title: "t", size: 2, linked: true, file_channel_id: null };
    expect(countsAgain(false, [g, { ...g, answers_on: true }])).toBe(true);
    expect([unlinkLineShows([{ ...g, answers_on: true }]), unlinkLineShows([g, { ...g, answers_on: true }])]).toEqual([false, true]);
  });

  it("a press counts again on the flag, and while any group has files", () => {
    const g = (live_files?: number) => ({ id: "g", title: "t", size: 2, linked: true, file_channel_id: null, live_files });
    expect([countsAgain(true, []), countsAgain(false, [g(), g(2)])]).toEqual([true, true]);
    expect([countsAgain(false, []), countsAgain(false, [g(), g(0)])]).toEqual([false, false]);
  });

  it("a press on Disconnect reads the count, and names the files with no number when nothing answers", async () => {
    const read = vi.fn<() => Promise<WaStatus>>();
    const known = status({ state: "connected", live_files: 3 });
    // No flag and no file: no request, and the words of before.
    expect(await askDisconnect(false, status({ state: "connected" }), read)).toEqual({ words: disconnectWords(false), next: null });
    expect(read).not.toHaveBeenCalled();
    // The new count wins over the known one.
    const next = status({ state: "connected", live_files: 5 });
    read.mockResolvedValueOnce(next);
    expect(await askDisconnect(false, known, read)).toEqual({ words: disconnectWords(false, 5), next });
    // The read fails. The question still opens, and the 3 of before is not in it.
    for (const on of [false, true]) {
      read.mockRejectedValueOnce(new Error("no answer"));
      const { words, next: none } = await askDisconnect(on, known, read);
      expect(none).toBeNull();
      expect(words).toContain("The photos and files that the number brought in are deleted.");
      expect(words).not.toMatch(/\d/);
    }
    // The number is out already, so there is nothing to ask.
    const out = status({ state: "logged_out" });
    read.mockResolvedValueOnce(out);
    expect(await askDisconnect(true, known, read)).toEqual({ words: null, next: out });
  });

  it("the line under the list goes when each linked group asks, and stays for the others", () => {
    const g = (linked: boolean, live_files?: number) => ({
      id: "g", title: "t", size: 2, linked, file_channel_id: null, ...(live_files ? { live_files } : {}),
    });
    for (const today of [null, [], [g(false)], [g(true)], [g(true), g(false)]]) expect(unlinkLineShows(today)).toBe(true);
    expect(unlinkLineShows([g(true, 3), g(true)])).toBe(true);
    expect(unlinkLineShows([g(true, 3), g(false)])).toBe(false);
  });
});

describe("the pick form", () => {
  const admin = { email: "asha@x.test", name: "Asha Rao" };
  const rohan = { email: "rohan@x.test", name: "Rohan Mehta" };
  const neha = { email: "neha@x.test", name: "Neha Iyer" };

  it("shows no notice, and a short line, while no reader is picked", () => {
    expect(pickNotice([], admin, false)).toBeNull();
    expect(NO_READER_LINE).toMatch(/^Pick at least one reader first/);
  });

  it("fills the notice from the picked readers as they change", () => {
    expect(pickNotice([rohan], admin, false)).toContain("These people can look it up: Rohan Mehta.");
    const two = pickNotice([rohan, neha], admin, false) ?? "";
    expect(two).toContain("Rohan Mehta");
    expect(two).toContain("Neha Iyer");
    expect(two).toContain("Ask Asha Rao");
    expect(two).not.toMatch(/: \./);
  });

  it("is the notice of Add a group, on the flag of the files and off it", () => {
    for (const on of [false, true]) expect(pickNotice([rohan, neha], admin, on)).toBe(groupNotice([rohan, neha], admin, on));
    expect(pickNotice([rohan], admin, true)).toContain("We keep the messages, the photos and the files.");
    expect(pickNotice([rohan], admin, false)).not.toContain("photos");
  });

  it("names the readers who stay, each person once", () => {
    const chats = [{ id: "c1", readers: [{ email: "Neha@x.test", name: "Neha Iyer", active: true }] }] as unknown as TeamChat[];
    const group = { id: "g", title: "t", size: 2, linked: false, file_channel_id: null, kept_channel_id: "c1" };
    const stay = stayingReaders(group, false, chats) ?? [];
    const all = allReaders(stay, [{ ...rohan }, { email: "neha@x.test", name: "Neha Iyer" }]);
    expect(pickNotice(all, admin, false)).toContain("These people can look it up: Neha Iyer and Rohan Mehta.");
    // A group from a file adds its readers only while the join is on.
    const file = { ...group, kept_channel_id: null, file_channel_id: "c1" };
    expect(stayingReaders(file, true, chats)).toHaveLength(1);
    expect(stayingReaders(file, false, chats)).toEqual([]);
    expect(stayingReaders(group, false, [])).toBeNull();
  });

  it("keeps Link group off with no reader", () => {
    expect(mayLink([], true, false)).toBe(false);
  });

  it("keeps Link group off until the notice box is ticked", () => {
    expect(mayLink([rohan], false, false)).toBe(false);
    expect(mayLink([rohan], true, false)).toBe(true);
  });

  it("keeps Link group off while a link is in flight", () => {
    expect(mayLink([rohan], true, true)).toBe(false);
  });
});
