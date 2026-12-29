import { describe, expect, it } from "vitest";

import { parseAgentMachines, type AgentMachine } from "./agentMachines";
import {
  ACCOUNT_DOUBLE_USE_TEXT,
  accountRoom,
  accountRowView,
  accountSummary,
  bestRoomAdvice,
  doubleUseIds,
} from "./agentAccounts";

const NOW = Date.parse("2026-12-06T12:00:00Z");
const A = "0123456789ab";
const B = "ba9876543210";
const acct = (id: string, over: Record<string, unknown> = {}) => ({
  id,
  provider: "claude",
  plan: "Max 5x",
  live: true,
  session_pct: 40,
  session_resets_at: "2026-12-06T15:00:00Z",
  weekly_pct: 10,
  weekly_resets_at: "2026-12-10T15:00:00Z",
  usage_error: null,
  ...over,
});
const machine = (id: string, over: Record<string, unknown> = {}): AgentMachine =>
  parseAgentMachines({
    machines: [
      {
        connection_id: id,
        member_email: "ana@x.test",
        reported_at: "2026-12-06T11:59:30Z",
        host_label: `Box ${id}`,
        offline: false,
        ...over,
      },
    ],
  })!.machines[0];

describe("the account fields of the read (FLEET-11)", () => {
  it("parses accounts and accounts_at, and keeps a missing list as null", () => {
    const m = machine("a", { accounts: [acct(A)], accounts_at: "2026-12-06T11:59:00Z" });
    expect(m.accounts).toHaveLength(1);
    expect(m.accounts_at).toBe("2026-12-06T11:59:00Z");
    expect(machine("b", {}).accounts).toBeNull();
    expect(machine("c", { accounts: null }).accounts).toBeNull();
    expect(machine("d", { accounts: [] }).accounts).toEqual([]);
  });
  it("drops an item with a bad id or provider, and a figure that is not a number reads null", () => {
    const m = machine("a", {
      accounts: [acct("not-a-hash"), acct(A, { provider: "other" }), acct(B, { session_pct: "9" })],
    });
    expect(m.accounts!.map((x) => x.id)).toEqual([B]);
    expect(m.accounts![0].session_pct).toBeNull();
  });
});

describe("doubleUseIds: one account live on two boxes", () => {
  it("flags the account on both boxes and not a third", () => {
    const ms = [
      machine("a", { accounts: [acct(A)] }),
      machine("b", { accounts: [acct(A)] }),
      machine("c", { accounts: [acct(B)] }),
    ];
    expect([...doubleUseIds(ms)]).toEqual([A]);
    expect(accountRowView(ms[0], NOW, doubleUseIds(ms)).doubleUse).toBe(true);
    expect(accountRowView(ms[1], NOW, doubleUseIds(ms)).doubleUse).toBe(true);
    expect(accountRowView(ms[2], NOW, doubleUseIds(ms)).doubleUse).toBe(false);
  });
  it("does not flag one box alone", () => {
    expect(doubleUseIds([machine("a", { accounts: [acct(A)] })]).size).toBe(0);
  });
  it("does not count the same account twice on one box", () => {
    const m = machine("a", { accounts: [acct(A), acct(A)] });
    expect(m.accounts).toHaveLength(1);
    expect(doubleUseIds([m]).size).toBe(0);
  });
  it("counts only live marks: a saved account on a second box is no double use", () => {
    const ms = [
      machine("a", { accounts: [acct(A)] }),
      machine("b", { accounts: [acct(A, { live: false }), acct(B)] }),
    ];
    expect(doubleUseIds(ms).size).toBe(0);
    expect(accountRowView(ms[1], NOW, doubleUseIds(ms)).doubleUse).toBe(false);
  });
  it("does not count a stale (null) list or an empty list", () => {
    const ms = [
      machine("a", { accounts: [acct(A)] }),
      machine("b", { accounts: null }),
      machine("c", { accounts: [] }),
    ];
    expect(doubleUseIds(ms).size).toBe(0);
  });
  it("has plain words", () => {
    expect(ACCOUNT_DOUBLE_USE_TEXT).toMatch(/two or more machines/);
  });
});

describe("accountRowView", () => {
  it("shows the live account, the use and the reset time", () => {
    const v = accountRowView(machine("a", { accounts: [acct(A)] }), NOW, new Set());
    expect(v.state).toBe("live");
    expect(v.title).toBe(`Claude, Max 5x, ${A}`);
    expect(v.session).toEqual({ label: "5-hour", pct: 40, reset: "Resets 15:00" });
    expect(v.weekly?.pct).toBe(10);
    expect(v.weekly?.reset).toMatch(/^Resets 10 Dec/);
  });
  it("says Not reported for a null list and for a null figure, never zero", () => {
    const none = accountRowView(machine("a", {}), NOW, new Set());
    expect(none.state).toBe("not_reported");
    expect(none.title).toBe("Not reported");
    const v = accountRowView(
      machine("b", { accounts: [acct(A, { session_pct: null, weekly_pct: null, session_resets_at: null })] }),
      NOW,
      new Set(),
    );
    expect(v.session).toEqual({ label: "5-hour", pct: null, reset: null });
    expect(v.weekly?.pct).toBeNull();
  });
  it("draws a reset line unless the bar says Not reported and no reset time is known", () => {
    const view = (over: Record<string, unknown>) =>
      accountRowView(machine("c", { accounts: [acct(A, over)] }), NOW, new Set());
    expect(view({ session_pct: 40, session_resets_at: null }).session?.reset).toBe("Not reported");
    expect(view({ session_pct: 40, session_resets_at: "not a time" }).session?.reset).toBe("Not reported");
    expect(view({ session_pct: null }).session?.reset).toMatch(/^Resets /);
    expect(view({ session_pct: null, session_resets_at: null }).session?.reset).toBeNull();
  });
  it("names an empty list and a list with no live account", () => {
    expect(accountRowView(machine("a", { accounts: [] }), NOW, new Set()).state).toBe("none");
    const saved = accountRowView(machine("b", { accounts: [acct(A, { live: false })] }), NOW, new Set());
    expect(saved.state).toBe("no_live");
    expect(saved.title).toBe("No live account");
  });
  it("shows a usage error as words", () => {
    const v = accountRowView(machine("a", { accounts: [acct(A, { usage_error: "token_expired", session_pct: null })] }), NOW, new Set());
    expect(v.error).toBe("Use not read: the sign-in ran out");
  });
  it("renders a token-like string as plain text, because the parser keeps only a 12 hex id", () => {
    const m = machine("a", { accounts: [acct("sk-ant-api03-SECRETSECRET"), acct(A, { plan: "Max" })] });
    expect(JSON.stringify(m.accounts)).not.toContain("sk-ant");
  });
});

describe("bestRoomAdvice", () => {
  const r = (id: string, room: number | null, over: Record<string, unknown> = {}) =>
    machine(id, { room_for: room, room_limit: room === null ? "not_reported" : "ram", ...over });
  it("names the box with the most room", () => {
    const a = bestRoomAdvice([r("a", 1), r("b", 4), r("c", 2)]);
    expect(a?.connection_id).toBe("b");
    expect(a?.text).toBe("Most room: Box b, room for 4 more agents");
  });
  it("breaks a tie by label, then connection id", () => {
    expect(bestRoomAdvice([r("b", 3), r("a", 3)])?.connection_id).toBe("a");
  });
  it("never picks null room, an offline box or a box with room 0", () => {
    expect(bestRoomAdvice([r("a", null), r("b", 2, { offline: true }), r("c", 0)])).toBeNull();
    expect(bestRoomAdvice([r("a", null), r("b", 1)])?.connection_id).toBe("b");
  });
  it("gives no advice when every room is null", () => {
    expect(bestRoomAdvice([r("a", null), r("b", null)])).toBeNull();
    expect(bestRoomAdvice([])).toBeNull();
  });
  it("never picks a box whose account has no room", () => {
    const full = (id: string, over: Record<string, unknown>) => r(id, 9, { accounts: [acct(A, over)] });
    const rest = r("z", 1, { accounts: [acct(B)] });
    for (const spent of [
      full("a", { session_pct: 100 }),
      full("a", { weekly_pct: 100 }),
      full("a", { usage_error: "signed_out", session_pct: null, weekly_pct: null }),
      full("a", { live: false }),
      r("a", 9, { accounts: [] }),
    ]) {
      expect(bestRoomAdvice([spent, rest])?.connection_id).toBe("z");
    }
    expect(bestRoomAdvice([full("a", { session_pct: 100 })])).toBeNull();
  });
  it("keeps a box whose account use is not known, and a box with a second live account", () => {
    const spent = acct(A, { session_pct: 100 });
    const unknown = acct(B, { provider: "codex", session_pct: null, weekly_pct: null });
    expect(accountRoom(r("a", 1))).toBeNull();
    expect(accountRoom(r("a", 1, { accounts: [unknown] }))).toBeNull();
    expect(accountRoom(r("a", 1, { accounts: [spent, unknown] }))).toBeNull();
    expect(accountRoom(r("a", 1, { accounts: [spent, acct(B)] }))).toBe(60);
  });
  it("breaks a tie of machine room by account room, a known figure first", () => {
    const low = r("a", 3, { accounts: [acct(A, { session_pct: 90 })] });
    const high = r("b", 3, { accounts: [acct(B, { session_pct: 20 })] });
    expect(bestRoomAdvice([low, high])?.connection_id).toBe("b");
    expect(bestRoomAdvice([r("c", 3), high])?.connection_id).toBe("b");
    expect(bestRoomAdvice([r("a", 3), r("b", 3, { accounts: [acct(A)] })])?.connection_id).toBe("b");
  });
  it("never picks a box that is signed out, rate limited or held by a limit", () => {
    const rest = r("z", 1);
    for (const over of [
      { sign_in_state: "signed_out" },
      { account_state: "rate_limited" },
      { limits: [{ kind: "signed_out", sign_in: ["metorite"] }] },
      { limits: [{ kind: "subscription" }] },
      { limits: [{ kind: "api_credits" }] },
    ]) {
      expect(bestRoomAdvice([r("a", 9, over), rest])?.connection_id).toBe("z");
      expect(bestRoomAdvice([r("a", 9, over)])).toBeNull();
    }
    expect(bestRoomAdvice([r("a", 9, { sign_in_state: "unknown", account_state: "unknown", limits: [] })])?.connection_id).toBe("a");
  });
  it("ranks a nearly used-up account after every other box", () => {
    const spent = r("a", 5, { accounts: [acct(A, { weekly_pct: 99 })] });
    const free = r("b", 4, { accounts: [acct(B, { weekly_pct: 5, session_pct: 5 })] });
    expect(bestRoomAdvice([spent, free])?.connection_id).toBe("b");
    expect(bestRoomAdvice([spent, r("c", 1)])?.connection_id).toBe("c");
    expect(bestRoomAdvice([spent])?.connection_id).toBe("a");
  });
  it("uses the singular for room for 1", () => {
    expect(bestRoomAdvice([r("a", 1)])?.text).toBe("Most room: Box a, room for 1 more agent");
  });
});

describe("the masked name of the live account (FORGE-W10b)", () => {
  const view = (over: Record<string, unknown>, m: Record<string, unknown> = {}) =>
    accountRowView(machine("a", { accounts: [acct(A, over)], ...m }), NOW, new Set(), "UTC");
  it("draws the initial, the week and the reset day", () => {
    expect(view({ initial: "v", weekly_pct: 47, weekly_resets_at: "2026-12-18T09:00:00Z" }).summary).toBe(
      "Account v…@…, 47% of the week, resets 18 Dec",
    );
  });
  it("drops a figure that the box did not send", () => {
    expect(view({ initial: "v", weekly_pct: null, weekly_resets_at: null }).summary).toBe("Account v…@…");
    expect(view({ initial: "7", weekly_pct: 46.6, weekly_resets_at: null }).summary).toBe("Account 7…@…, 47% of the week");
  });
  it("draws nothing new with no initial, an old report or a bad value", () => {
    expect(view({}).summary).toBeNull();
    for (const bad of [null, "vv", "V", "@", "", 7, "v@x.test"]) {
      const v = view({ initial: bad });
      expect(v.summary).toBeNull();
      expect(v.state).toBe("live");
    }
  });
  it("draws nothing new when the server holds back the accounts, or the list is old", () => {
    const hidden = accountRowView(machine("a", { accounts: null, accounts_at: null }), NOW, new Set());
    expect(hidden.state).toBe("not_reported");
    expect(hidden.summary).toBeNull();
    const none = accountRowView(machine("a", {}), NOW, new Set());
    expect(none.summary).toBeNull();
  });
  it("says Private for a list that the server hid, and Not reported for one that never came (FORGE-W10c)", () => {
    // Mutation: draw "Private" for each `null`, or draw a figure beside it.
    const row = (over: Parameters<typeof machine>[1]) => accountRowView(machine("a", over), NOW, new Set());
    const hidden = row({ accounts: null, accounts_at: null, accounts_hidden: true });
    expect(hidden).toEqual({
      state: "private", title: "Private", summary: null, session: null, weekly: null, error: null, doubleUse: false,
    });
    expect(row({ accounts: null, accounts_at: null }).title).toBe("Not reported");
    // The person of the machine reads the list. A stray key does not hide it.
    expect(row({ accounts: [acct(A, { initial: "l" })], accounts_hidden: true }).state).toBe("live");
  });
  it("names only the live account, never a saved one", () => {
    const m = machine("a", { accounts: [acct(A, { live: false, initial: "s" }), acct(B, { initial: "l" })] });
    expect(accountRowView(m, NOW, new Set(), "UTC").summary).toMatch(/^Account l…@…/);
    const saved = machine("b", { accounts: [acct(A, { live: false, initial: "s" })] });
    expect(accountRowView(saved, NOW, new Set()).summary).toBeNull();
  });
  it("keeps only one lower-case letter or digit from the wire", () => {
    const m = machine("a", { accounts: [acct(A, { initial: "a@b.c" })] });
    expect(m.accounts?.[0].initial).toBeNull();
    expect(machine("b", { accounts: [acct(A, { initial: "q" })] }).accounts?.[0].initial).toBe("q");
    expect(accountSummary({ ...m.accounts![0], initial: null })).toBeNull();
  });
});
