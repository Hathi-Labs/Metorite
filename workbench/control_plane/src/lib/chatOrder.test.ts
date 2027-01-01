/**
 * The one client order of a chat (task 4146, owner report 2026-11-28).
 *
 * On production, the reply "I found it. Akram's email…" drew ABOVE the
 * prompt that it answers. The saved rows were in the right order. The
 * browser flipped them. Each block below names a merge that could do it.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type { ChatMessage } from "@/lib/chatStore";
import { growRow, hydrateRows, mergePolledRows, redactionChanged, mergeServerRows, placeReplayRows } from "@/lib/chatOrder";
import { planReplay, rejectFor } from "@/lib/runReplay";

const T = 1_795_816_137_033; // 2026-11-28 05:48:57.033, the prompt's stamp

const msg = (id: string, role: ChatMessage["role"], content = id, extra: Partial<ChatMessage> = {}): ChatMessage => ({
  id, role, content, timestamp: T, ...extra,
});

const ids = (ms: readonly ChatMessage[]) => ms.map((m) => m.id);

// The two rows of the incident, with their real ids. A random id sorts the
// reply ("5…") before the prompt ("k…").
const PROMPT = msg("kjcbswcqf", "user", "There should be an email that Akram sent me", { timestamp: T });
const REPLY = msg("5bk4rcdmn", "assistant", "I found it. Akram's email", { timestamp: T + 1 });
const H1 = msg("h1", "user", "Earlier question", { timestamp: T - 60_000 });
const H2 = msg("h2", "assistant", "Earlier answer", { timestamp: T - 59_000 });

describe("the recovery poll places a row by the server's order", () => {
  it("the server returns [prompt, reply] while the chat holds [reply]: the prompt goes first", () => {
    expect(ids(mergePolledRows([REPLY], [PROMPT, REPLY]))).toEqual([PROMPT.id, REPLY.id]);
    expect(ids(mergePolledRows([H1, H2, REPLY], [H1, H2, PROMPT, REPLY])))
      .toEqual([H1.id, H2.id, PROMPT.id, REPLY.id]);
  });

  it("a new reply whose words extend an older reply never takes the older reply's place", () => {
    // The old superset rule matched ANY assistant row, so "Done. More."
    // replaced "Done." two turns up, and drew above its own prompt.
    const p1 = msg("p1", "user", "First");
    const r1 = msg("r1", "assistant", "Done.");
    const p2 = msg("p2", "user", "Second");
    const r2 = msg("r2", "assistant", "Done. More.");
    expect(ids(mergePolledRows([p1, r1], [p1, r1, p2, r2]))).toEqual(["p1", "r1", "p2", "r2"]);
  });

  it("a server reply that extends a partial the server does not know takes that partial's place", () => {
    const partial = msg("local-nanoid", "assistant", "I found", { streaming: true });
    const full = msg("assistant-t1", "assistant", "I found it.");
    const out = mergePolledRows([H1, partial], [H1, full]);
    expect(ids(out)).toEqual(["h1", "assistant-t1"]);
    expect(out[1].streaming).toBe(false);
  });

  it("keeps the 'only grows' rule for a row of the same id", () => {
    const local = msg("a1", "assistant", "A longer local answer", {
      authorKind: "agent", authorEmail: "orchestrator", toolEvents: [{ id: "t1" } as never],
    });
    const behind = msg("a1", "assistant", "A short", { toolEvents: [] });
    // Nothing grew: the same array comes back, so the poll writes nothing.
    const same = [H1, local];
    expect(mergePolledRows(same, [H1, behind])).toBe(same);
    // Authorship arriving alone is news, and the text never shrinks.
    const named = mergePolledRows([msg("a2", "assistant", "Hello there")], [
      msg("a2", "assistant", "Hello", { authorKind: "agent", authorEmail: "orchestrator" }),
    ]);
    expect(named[0].content).toBe("Hello there");
    expect(named[0].authorKind).toBe("agent");
  });

  it("a row the chat shows in the wrong order takes the server's order", () => {
    // An old cache, saved while the bug was live, holds [reply, prompt].
    expect(ids(mergePolledRows([H1, REPLY, PROMPT], [H1, PROMPT, REPLY])))
      .toEqual([H1.id, PROMPT.id, REPLY.id]);
  });

  it("a tab that missed more rows than the window holds keeps its old thread on top", () => {
    const m = ["m1", "m2", "m3"].map((id) => msg(id, "user"));
    const n = ["n1", "n2"].map((id) => msg(id, "user"));
    expect(ids(mergePolledRows(m, n))).toEqual(["m1", "m2", "m3", "n1", "n2"]);
  });

  it("a saved reply above the window is never taken for a partial", () => {
    const old = msg("old", "assistant", "Done.");
    const w1 = msg("w1", "user", "Again");
    const n = msg("n", "assistant", "Done. More.");
    expect(ids(mergePolledRows([old, w1], [w1, n]))).toEqual(["old", "w1", "n"]);
  });

  it("a steer that the server saved before the reply's first words draws above the reply after the run", () => {
    // A behaviour change of task 4146, on purpose: the poll now draws what
    // a reload draws.
    const p = msg("p", "user", "Find the mail");
    const r = msg("r", "assistant", "I found it.");
    const s = msg("s", "user", "Only from Akram", { customEvents: [{ name: "steered", value: {} }] });
    expect(ids(mergePolledRows([p, r, s], [p, s, r]))).toEqual(["p", "s", "r"]);
  });

  it("a compaction checkpoint keeps its place before the kept tail", () => {
    // The checkpoint is a system row that the client inserts. The gateway
    // never inserts a client's system row (S14), so no read returns it, and
    // `activeContextSlice` must still find the kept tail after it.
    const old = msg("o1", "user");
    const ckpt = msg("compact-1", "system", "[CONTEXT SUMMARY of 40 earlier messages] …");
    const k1 = msg("k1", "user");
    const k2 = msg("k2", "assistant");
    const k3 = msg("k3", "user");
    const local = [old, ckpt, k1, k2];
    expect(mergePolledRows(local, [old, k1, k2])).toBe(local);
    expect(ids(mergePolledRows(local, [old, k1, k2, k3]))).toEqual(["o1", "compact-1", "k1", "k2", "k3"]);
  });

  it("rows older than the poll's window keep the top", () => {
    const old1 = msg("old1", "user");
    const old2 = msg("old2", "assistant");
    const w1 = msg("w1", "user");
    const w2 = msg("w2", "assistant");
    const n0 = msg("n0", "user");
    const n = msg("n", "user");
    expect(ids(mergePolledRows([old1, old2, w1, w2], [w1, w2, n]))).toEqual(["old1", "old2", "w1", "w2", "n"]);
    expect(ids(mergePolledRows([old1, old2, w1, w2], [n0, w1, w2]))).toEqual(["old1", "old2", "n0", "w1", "w2"]);
  });
});

describe("an id tie-break never puts a reply before its prompt", () => {
  it("rows of the same millisecond keep the server's order, whatever their ids", () => {
    const p = { ...PROMPT, timestamp: T };
    const r = { ...REPLY, timestamp: T };
    expect(ids(mergePolledRows([], [p, r]))).toEqual([p.id, r.id]);
    expect(ids(mergePolledRows([H1, r], [H1, p, r]))).toEqual([H1.id, p.id, r.id]);
    expect(ids(mergeServerRows([r], [p, r]))).toEqual([p.id, r.id]);
    expect(ids(hydrateRows([r], [p, r], null))).toEqual([p.id, r.id]);
  });
});

describe("the reattach replay places the rows it adds by the server's order", () => {
  it("the server returns [prompt, reply] while the chat holds [reply]: the prompt goes first", () => {
    const saved = [PROMPT, REPLY];
    const shown = [REPLY];
    const plan = planReplay(saved, shown, rejectFor(shown, null, false));
    expect(ids(placeReplayRows(shown, saved, plan))).toEqual([PROMPT.id, REPLY.id]);
    const shown2 = [H1, H2, REPLY];
    const saved2 = [H1, H2, PROMPT, REPLY];
    const plan2 = planReplay(saved2, shown2, rejectFor(shown2, null, false));
    expect(ids(placeReplayRows(shown2, saved2, plan2))).toEqual([H1.id, H2.id, PROMPT.id, REPLY.id]);
  });

  it("a run started elsewhere draws its prompt, then its own reply row", () => {
    const shown = [H1, H2];
    const u2 = msg("u2", "user", "From the phone", { timestamp: T - 120_000 }); // a slow phone clock
    const r2 = msg("r2", "assistant", "So far");
    const saved = [H1, H2, u2, r2];
    const plan = planReplay(saved, shown, rejectFor(shown, H2.id, false));
    const out = placeReplayRows(shown, saved, plan);
    expect(ids(out)).toEqual(["h1", "h2", "u2", "r2"]);
    expect(out[3].streaming).toBe(true);
  });
});

describe("the history load on open keeps the turn in flight (the incident)", () => {
  it("a load that read before the prompt was saved, then the poll, ends as [prompt, reply]", () => {
    // The send drew [prompt, reply]. The load started before it, and its
    // snapshot holds only the older rows. The run is live.
    const live = { ...REPLY, content: "I found", streaming: true };
    const afterSend = [H1, H2, PROMPT, live];
    const hydrated = hydrateRows(afterSend, [H1, H2], live.id);
    expect(ids(hydrated)).toEqual([H1.id, H2.id, PROMPT.id, REPLY.id]);
    expect(hydrated[3]).toBe(live); // the stream's own row, not a copy
    // The run ends. The poll reads the saved rows.
    const polled = mergePolledRows(
      hydrated.map((m) => (m.id === REPLY.id ? { ...m, streaming: false } : m)),
      [H1, H2, PROMPT, REPLY],
    );
    expect(ids(polled)).toEqual([H1.id, H2.id, PROMPT.id, REPLY.id]);
  });

  it("a row of another member that the load brings goes before the turn in flight", () => {
    const other = msg("x1", "user", "Another member's turn");
    const live = { ...REPLY, streaming: true };
    expect(ids(hydrateRows([H1, PROMPT, live], [H1, other], live.id)))
      .toEqual([H1.id, "x1", PROMPT.id, REPLY.id]);
  });

  it("with no row in common, the saved rows go first and the turn in flight last", () => {
    const live = { ...REPLY, streaming: true };
    expect(ids(hydrateRows([PROMPT, live], [H1, H2], live.id))).toEqual([H1.id, H2.id, PROMPT.id, REPLY.id]);
  });

  it("a settled thread still takes the server's rows, as before", () => {
    const stale = msg("gone", "assistant", "A row an edit on another device removed");
    const c3 = msg("c3", "user");
    expect(ids(hydrateRows([H1, H2, stale], [H1, H2, c3], null))).toEqual([H1.id, H2.id, "c3"]);
    // A server row of the same id wins, except the live reply.
    const richer = { ...H2, content: "Earlier answer, with the fold's cards" };
    expect(hydrateRows([H1, H2], [H1, richer], null)[1]).toBe(richer);
  });

  it("a send that the server has not answered yet stays", () => {
    const waiting = msg("w1", "user", "Still going out", { awaitingServer: true });
    expect(ids(hydrateRows([H1, waiting], [H1, H2], null))).toEqual([H1.id, H2.id, "w1"]);
  });
});

describe("local rows that the server does not know keep their place at the end", () => {
  it("a new server row goes before the optimistic turn", () => {
    const p = msg("p", "user", "Mine", { awaitingServer: true });
    const r = msg("r", "assistant", "", { streaming: true });
    const x = msg("x", "user", "A colleague's turn");
    expect(ids(mergePolledRows([H1, p, r], [H1, x]))).toEqual([H1.id, "x", "p", "r"]);
  });
});

describe("a settled local row keeps its place above rows from somewhere else (task 4207)", () => {
  const p1 = msg("p1", "user");
  const p2 = msg("p2", "user");
  const r2 = msg("r2", "assistant");
  const card = msg("card", "system", '__ERROR__{"code":"ai_unavailable"}');
  const notice = msg("answered-once-q1", "system", '__ERROR__{"code":"answered"}');

  it("an error card stays above another member's turn", () => {
    expect(ids(mergePolledRows([p1, card], [p1, p2, r2]))).toEqual(["p1", "card", "p2", "r2"]);
  });

  it("a notice row stays above another member's turn", () => {
    expect(ids(mergePolledRows([p1, notice], [p1, p2, r2])))
      .toEqual(["p1", "answered-once-q1", "p2", "r2"]);
  });

  it("a server-posted row with no prompt goes after the card", () => {
    const brief = msg("brief", "assistant", "Your morning brief");
    expect(ids(mergePolledRows([p1, card], [p1, brief]))).toEqual(["p1", "card", "brief"]);
  });

  it("the saved partial reply of the card's own turn draws above the card", () => {
    const own = msg("c2", "system", '__ERROR__{"code":"x"}', { turnReplyId: "r1" });
    const r1 = msg("r1", "assistant", "I found");
    expect(ids(mergePolledRows([p1, own], [p1, r1]))).toEqual(["p1", "r1", "c2"]);
    expect(ids(mergePolledRows([p1, own], [p1, r1, p2]))).toEqual(["p1", "r1", "c2", "p2"]);
  });

  it("a local reply never makes a new prompt draw below it", () => {
    const h = msg("h", "assistant");
    const reply = msg("reply", "assistant", "words");
    expect(ids(mergePolledRows([h, reply], [h, p2]))).toEqual(["h", "p2", "reply"]);
  });

  it("an unsent row and the turn in flight stay below the new row", () => {
    const waiting = msg("mine", "user", "mine", { pendingDelivery: true });
    expect(ids(mergePolledRows([p1, card, waiting], [p1, p2]))).toEqual(["p1", "card", "p2", "mine"]);
    const asked = msg("asked", "user");
    const live = msg("live", "assistant", "", { streaming: true });
    expect(ids(mergePolledRows([p1, card, asked, live], [p1, p2])))
      .toEqual(["p1", "card", "p2", "asked", "live"]);
  });

  it("fuzz: no lost row, no duplicate row, and the server's order holds", () => {
    let seed = 4207;
    const rand = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
    for (let round = 0; round < 2000; round++) {
      const server = Array.from({ length: 1 + rand(6) }, (_, i) => msg(`s${i}`, rand(2) ? "user" : "assistant"));
      const local: ChatMessage[] = server.filter(() => rand(2) === 0);
      for (let k = rand(4); k > 0; k--) {
        const extra = [{}, { pendingDelivery: true }, { streaming: true }][rand(3)];
        local.splice(rand(local.length + 1), 0, msg(`l${k}`, rand(2) ? "user" : "system", "", extra));
      }
      const out = ids(mergeServerRows(local, server, { noAnchor: rand(2) ? "end" : "start" }));
      expect(new Set(out).size).toBe(out.length);
      expect(out.length).toBe(new Set([...ids(local), ...ids(server)]).size);
      expect(out.filter((id) => id.startsWith("s"))).toEqual(ids(server));
      expect(out.filter((id) => id.startsWith("l"))).toEqual(ids(local).filter((id) => id.startsWith("l")));
    }
  });
});

describe("every merge of server rows goes through this seam", () => {
  const read = (...p: string[]) => readFileSync(join(__dirname, "..", ...p), "utf8");

  it("the poll, the replay and the history load call it, and append no server row themselves", () => {
    const hook = read("hooks", "useAgentChat.ts");
    expect(hook).toMatch(/mergePolledRows\(cur\.messages, fresh\)/);
    expect(hook).toMatch(/placeReplayRows\(prev\.messages, saved, /);
    expect(hook).not.toMatch(/merged\.push\(rm\)/);
    expect(hook).not.toMatch(/\.\.\.add\.missing/);
    const chat = read("components", "AgentChat.tsx");
    expect(chat).toMatch(/hydrateRows\(local, remote as ChatMessage\[\], liveId\)/);
    expect(chat).not.toMatch(/withLive\(/);
  });
});

// Task 5635 review P2: the history load keeps the refusal row of a blocked
// save line. Mutation: drop the CHAT_SYNC_REFUSAL_ID test in keepLocal.
describe("the history load and the refusal row", () => {
  it("keeps the local refusal row when the server returns more rows", () => {
    const row = { id: "chat-sync-refusal", role: "assistant", content: "", timestamp: 3 } as ChatMessage;
    const a = { id: "a", role: "user", content: "hi", timestamp: 1 } as ChatMessage;
    const b = { id: "b", role: "assistant", content: "yo", timestamp: 2 } as ChatMessage;
    expect(hydrateRows([a, row], [a, b], null).map((m) => m.id)).toContain("chat-sync-refusal");
  });
});

describe("a hidden reply follows the server on each read (task 6875)", () => {
  const segments = [{ id: "s1", text: "The deal is worth 4 crore." }] as ChatMessage["segments"];
  const full = msg("a1", "assistant", "The deal is worth 4 crore.", { segments });
  const stub = msg("a1", "assistant", "Not shown to you.", {
    redacted: true, redactedCaps: ["integrations:use:zoho-crm"], segments: undefined,
  });

  it("keeps nothing of the old text when the notice comes", () => {
    const row = growRow(full, stub);
    expect(row.redacted).toBe(true);
    expect(JSON.stringify(row)).not.toContain("4 crore");
  });

  it("shows a second notice, although its words are on screen already", () => {
    const q2 = msg("u2", "user");
    const second = { ...stub, id: "a2" };
    const rows = mergePolledRows([msg("u1", "user"), stub, q2], [msg("u1", "user"), stub, q2, second]);
    expect(ids(rows)).toEqual(["u1", "a1", "u2", "a2"]);
  });

  it("sees the change in both directions, and only for a row it holds", () => {
    expect(redactionChanged([full], [stub])).toBe(true);
    expect(redactionChanged([stub], [full])).toBe(true);
    expect(redactionChanged([full], [full])).toBe(false);
    expect(redactionChanged([], [stub])).toBe(false);
  });

  it("drops the notice when the reader gets the access back", () => {
    const short = msg("a1", "assistant", "Yes.", { segments });
    const row = growRow(stub, short);
    expect(row.redacted).toBeUndefined();
    expect(row.redactedCaps).toBeUndefined();
    expect(row.content).toBe("Yes.");
  });
});

describe("the words of a voice note come from the server (FILES-5b, task 6804)", () => {
  const VOICE = { customEvents: [{ name: "voice", value: {} }] };
  const open = msg("wa-in-1", "user", "Voice note");
  const heard = msg("wa-in-1", "user", "Call Asha", { ...VOICE, authorKind: "human" });

  it("shows words that are shorter than the text on screen", () => {
    expect(heard.content.length).toBeLessThan(open.content.length);
    const [row] = mergePolledRows([open], [heard]);
    expect(row.content).toBe("Call Asha");
    expect(row.customEvents).toEqual(VOICE.customEvents);
  });

  it("a read that is a beat behind takes no words away", () => {
    const longer = msg("wa-in-1", "user", "Voice note, with more text than before");
    expect(mergePolledRows([heard], [longer])[0]).toBe(heard);
    expect(mergePolledRows([heard], [open])[0]).toBe(heard);
  });

  it("the same words again are no change", () => {
    const local = [heard];
    expect(mergePolledRows(local, [{ ...heard }])).toBe(local);
  });

  it("a turn with no voice event still only grows", () => {
    const typed = msg("u1", "user", "A longer typed text");
    expect(mergePolledRows([typed], [msg("u1", "user", "Short")])[0]).toBe(typed);
  });
});
