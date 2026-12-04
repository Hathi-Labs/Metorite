import { describe, expect, it } from "vitest";

import {
  SHOWN_GAP_MS,
  SNOOZE_MS,
  deskAskKey,
  deskAskedOn,
  localDay,
  markDeskAsked,
  mergePromptState,
  promptStateOf,
  shouldShowPushPrompt,
  shouldShowDeskCard,
  snoozeUntil,
  type DeskInput,
  type PromptInput,
} from "@/lib/pushPrompt";

const NOW = new Date("2026-10-30T09:00:00Z");
const ago = (ms: number) => new Date(NOW.getTime() - ms).toISOString();
const ahead = (ms: number) => new Date(NOW.getTime() + ms).toISOString();

const OPEN: PromptInput = {
  flag: true,
  phone: true,
  ownChat: true,
  support: "supported",
  permission: "default",
  registered: false,
  messageCount: 2,
  streaming: false,
  state: {},
};
const show = (patch: Partial<PromptInput>) => shouldShowPushPrompt({ ...OPEN, ...patch }, NOW);

describe("shouldShowPushPrompt", () => {
  it("shows the Turn on sheet on a phone with the flag on and push off", () => {
    expect(show({})).toBe("turn-on");
  });

  it("shows nothing with the flag off", () => {
    expect(show({ flag: false })).toBe("none");
  });

  it("shows nothing on a desktop", () => {
    expect(show({ phone: false })).toBe("none");
  });

  it("shows nothing outside the member's own assistant", () => {
    expect(show({ ownChat: false })).toBe("none");
  });

  it.each([
    ["supported", "turn-on"],
    ["ios-tab", "none"],
    ["unsupported", "none"],
  ] as const)("support %s gives %s", (support, want) => {
    expect(show({ support })).toBe(want);
  });

  describe("the permission", () => {
    it("granted and registered here: nothing", () => {
      expect(show({ permission: "granted", registered: true })).toBe("none");
    });
    it("granted and no row for this member: Turn on", () => {
      expect(show({ permission: "granted", registered: false })).toBe("turn-on");
    });
    it("denied: the settings steps, once", () => {
      expect(show({ permission: "denied" })).toBe("denied");
    });
    it("denied and seen: never again while it stays denied", () => {
      expect(show({ permission: "denied", state: { denied_seen_at: ago(1000) } })).toBe("none");
      expect(show({ permission: "denied", state: { denied_seen_at: ago(40 * SHOWN_GAP_MS) } })).toBe("none");
    });
    it("denied once, then granted and not registered: Turn on", () => {
      expect(show({ permission: "granted", state: { denied_seen_at: ago(1000) } })).toBe("turn-on");
    });
    it("no Notification API: nothing", () => {
      expect(show({ permission: "unsupported" })).toBe("none");
    });
  });

  describe("the chat", () => {
    it("an empty chat shows nothing, so the interview offer stands alone", () => {
      expect(show({ messageCount: 0 })).toBe("none");
    });
    it("one message is enough", () => {
      expect(show({ messageCount: 1 })).toBe("turn-on");
    });
    it("a run that streams shows nothing", () => {
      expect(show({ streaming: true })).toBe("none");
    });
  });

  describe("the stored state", () => {
    it("never: nothing", () => {
      expect(show({ state: { never: true } })).toBe("none");
    });
    it("a snooze in force: nothing", () => {
      expect(show({ state: { snoozed_until: ahead(1000) } })).toBe("none");
    });
    it("a snooze that ended: the sheet", () => {
      expect(show({ state: { snoozed_until: ago(1000) } })).toBe("turn-on");
    });
    it("shown in the last 24 hours: nothing", () => {
      expect(show({ state: { last_shown_at: ago(SHOWN_GAP_MS - 1000) } })).toBe("none");
    });
    it("shown more than 24 hours ago: the sheet", () => {
      expect(show({ state: { last_shown_at: ago(SHOWN_GAP_MS + 1000) } })).toBe("turn-on");
    });
    it("a time that does not parse holds nothing back", () => {
      expect(show({ state: { snoozed_until: "soon", last_shown_at: "x" } })).toBe("turn-on");
    });
    it("a Safari tab on iOS shows nothing, whatever the state", () => {
      expect(show({ support: "ios-tab" })).toBe("none");
      expect(show({ support: "ios-tab", permission: "denied" })).toBe("none");
    });
  });
});

describe("the state helpers", () => {
  it("reads only the four known fields", () => {
    expect(promptStateOf({ push_prompt: { never: true, snoozed_until: "a", evil: 1, last_shown_at: 5 } })).toEqual({
      never: true,
      snoozed_until: "a",
    });
    expect(promptStateOf(null)).toEqual({});
    expect(promptStateOf({ push_prompt: [] })).toEqual({});
    expect(promptStateOf({ push_prompt: { never: "yes" } })).toEqual({});
  });
  it("a merge keeps the stored fields", () => {
    expect(mergePromptState({ last_shown_at: "a", never: true }, { snoozed_until: "b" })).toEqual({
      last_shown_at: "a",
      never: true,
      snoozed_until: "b",
    });
  });
  it("a snooze is seven days", () => {
    expect(Date.parse(snoozeUntil(NOW)) - NOW.getTime()).toBe(SNOOZE_MS);
    expect(SNOOZE_MS).toBe(7 * 24 * 3600 * 1000);
  });
});

// ── PUSH-ASK (task 4960): the desktop card ─────────────────────────────────

/** A store in memory, as `localStorage` holds it. */
function memStore() {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    map: m,
  };
}

const DESK: DeskInput = {
  flag: true,
  phone: false,
  ownChat: true,
  support: "supported",
  permission: "default",
  registered: false,
  messageCount: 2,
  streaming: false,
  never: false,
  askedOn: null,
};
const desk = (patch: Partial<DeskInput>) => shouldShowDeskCard({ ...DESK, ...patch }, NOW);

describe("shouldShowDeskCard", () => {
  it("shows on a desktop with the flag on and push off for this account", () => {
    expect(desk({})).toBe(true);
  });
  it("shows nothing with the flag off", () => {
    expect(desk({ flag: false })).toBe(false);
  });
  it("shows nothing on a phone: the phone gets the OB-8 sheet", () => {
    expect(desk({ phone: true })).toBe(false);
  });
  it("shows nothing outside the member's own assistant", () => {
    expect(desk({ ownChat: false })).toBe(false);
  });
  it.each([
    ["supported", true],
    ["ios-tab", false],
    ["unsupported", false],
  ] as const)("support %s gives %s", (support, want) => {
    expect(desk({ support })).toBe(want);
  });
  it("shows nothing when push is on for this account on this browser", () => {
    expect(desk({ permission: "granted", registered: true })).toBe(false);
  });
  it("shows when the browser allows push but this account has no row here", () => {
    expect(desk({ permission: "granted", registered: false })).toBe(true);
  });
  it("shows nothing after a refusal, because the browser allows no second request", () => {
    expect(desk({ permission: "denied" })).toBe(false);
    expect(desk({ permission: "unsupported" })).toBe(false);
  });
  it("shows nothing in an empty chat or while a run streams", () => {
    expect(desk({ messageCount: 0 })).toBe(false);
    expect(desk({ streaming: true })).toBe(false);
  });
  it("shows nothing after Don't ask again", () => {
    expect(desk({ never: true })).toBe(false);
  });

  describe("once a day", () => {
    it("an ask today holds the card back", () => {
      expect(desk({ askedOn: localDay(NOW) })).toBe(false);
    });
    it("an ask on another day lets it show again", () => {
      expect(desk({ askedOn: localDay(new Date(NOW.getTime() - 24 * 3600 * 1000)) })).toBe(true);
      expect(desk({ askedOn: "2020-01-01" })).toBe(true);
    });
  });
});

describe("the ask of each account on this browser", () => {
  it("the local day is the date in the browser's zone", () => {
    expect(localDay(new Date(2026, 0, 5, 23, 59))).toBe("2026-01-05");
    expect(localDay(new Date(2026, 11, 31, 0, 0))).toBe("2026-12-31");
  });
  it("each account has its own key, and case does not count", () => {
    expect(deskAskKey("Asha@Example.com ")).toBe(deskAskKey("asha@example.com"));
    expect(deskAskKey("asha@example.com")).not.toBe(deskAskKey("ravi@example.com"));
  });
  it("a mark today holds this account back and leaves another account free", () => {
    const store = memStore();
    markDeskAsked(store, "asha@example.com", NOW);
    expect(deskAskedOn(store, "asha@example.com")).toBe(localDay(NOW));
    expect(desk({ askedOn: deskAskedOn(store, "asha@example.com") })).toBe(false);
    expect(deskAskedOn(store, "ravi@example.com")).toBeNull();
    expect(desk({ askedOn: deskAskedOn(store, "ravi@example.com") })).toBe(true);
  });
  it("a storage fault reads null and records nothing, and never throws", () => {
    const broken = {
      getItem: () => { throw new Error("blocked"); },
      setItem: () => { throw new Error("blocked"); },
    };
    expect(deskAskedOn(broken, "asha@example.com")).toBeNull();
    expect(() => markDeskAsked(broken, "asha@example.com", NOW)).not.toThrow();
    expect(deskAskedOn(null, "asha@example.com")).toBeNull();
  });
});
