/**
 * The push prompt sheet (WS-OB OB-8): the three buttons, Escape, and the
 * denied variant. `PushPromptPanel` holds no hook, so the test calls it and
 * walks the element tree it returns. No DOM is needed.
 */
import { readFileSync } from "node:fs";

import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import {
  PushPromptPanel,
  applyDeskVerdict,
  checkDesk,
  closeAndNotify,
  mayCheck,
  saveChoice,
  type DeskCheck,
  type PushPromptPanelProps,
} from "./PushPromptSheet";
import { copyAddress } from "@/components/PushCopyAddress";
import { deskAskKey, localDay } from "@/lib/pushPrompt";

type El = ReactElement<Record<string, unknown>>;

function walk(node: ReactNode, out: El[] = []): El[] {
  if (Array.isArray(node)) node.forEach((n) => walk(n, out));
  else if (isValidElement(node)) {
    const el = node as El;
    out.push(el);
    walk(el.props.children as ReactNode, out);
  }
  return out;
}

function text(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(text).join("");
  if (isValidElement(node)) return text((node as El).props.children as ReactNode);
  return "";
}

function setup(over: Partial<PushPromptPanelProps> = {}) {
  const fns = { onTurnOn: vi.fn(), onLater: vi.fn(), onNever: vi.fn(), onClose: vi.fn() };
  const props: PushPromptPanelProps = { kind: "turn-on", phase: "ask", ...fns, ...over };
  const tree = PushPromptPanel(props);
  const buttons = walk(tree).filter((e) => typeof e.type !== "string" && e.props.type === "button");
  const byLabel = (label: string) => buttons.find((b) => text(b.props.children as ReactNode).trim() === label);
  return { fns, tree, buttons, byLabel, html: renderToStaticMarkup(createElement(PushPromptPanel, props)) };
}

describe("PushPromptPanel", () => {
  it("is a labelled region with the spec's title and body", () => {
    const { tree, html } = setup();
    expect(tree.props.role).toBe("region");
    expect(tree.props["aria-label"]).toBe("Get notified on this phone");
    expect(html).toContain("Turn on notifications so reminders, your morning brief and replies that need you reach this phone, even when Metorite is closed.");
  });

  it("Turn on, Remind me later and Don't ask again each call their handler", () => {
    const { fns, byLabel } = setup();
    (byLabel("Turn on")!.props.onClick as () => void)();
    (byLabel("Remind me later")!.props.onClick as () => void)();
    (byLabel("Don't ask again")!.props.onClick as () => void)();
    expect(fns.onTurnOn).toHaveBeenCalledTimes(1);
    expect(fns.onLater).toHaveBeenCalledTimes(1);
    expect(fns.onNever).toHaveBeenCalledTimes(1);
    expect(fns.onClose).not.toHaveBeenCalled();
  });

  it("the close button closes and names itself", () => {
    const { fns, byLabel, buttons } = setup();
    const close = buttons.find((b) => b.props["aria-label"] === "Close")!;
    (close.props.onClick as () => void)();
    expect(fns.onClose).toHaveBeenCalledTimes(1);
    expect(byLabel("Turn on")).toBeDefined();
  });

  it("Escape closes, and another key does not", () => {
    const { fns, tree } = setup();
    const stop = vi.fn();
    (tree.props.onKeyDown as (e: unknown) => void)({ key: "Enter", stopPropagation: stop });
    expect(fns.onClose).not.toHaveBeenCalled();
    (tree.props.onKeyDown as (e: unknown) => void)({ key: "Escape", stopPropagation: stop });
    expect(fns.onClose).toHaveBeenCalledTimes(1);
  });

  it("denied shows the phone-settings steps and no Turn on", () => {
    const { byLabel, html } = setup({ kind: "denied" });
    expect(byLabel("Turn on")).toBeUndefined();
    expect(html).toContain("Open your phone&#x27;s Settings.");
    expect(byLabel("Got it")).toBeDefined();
  });

  it("after a success it says Notifications are on and holds no button", () => {
    const { html, buttons } = setup({ phase: "on" });
    expect(html).toContain("Notifications are on");
    expect(buttons).toHaveLength(0);
  });

  it("never names the model or a tool", () => {
    const all = (["turn-on", "denied"] as const).map((kind) => setup({ kind }).html).join(" ");
    expect(all).not.toMatch(/claude|gpt|openai|anthropic|\btool\b/i);
  });
});

describe("a choice saves before it closes", () => {
  it("a failed save keeps the sheet open (Remind me later, Don't ask again)", async () => {
    for (const patch of [{ snoozed_until: "2026-11-06T00:00:00Z" }, { never: true }]) {
      const then = { onSaved: vi.fn(), onFailed: vi.fn() };
      await saveChoice(async () => false, patch, then);
      expect(then.onSaved).not.toHaveBeenCalled();
      expect(then.onFailed).toHaveBeenCalledTimes(1);
    }
  });
  it("a thrown save counts as a failure", async () => {
    const then = { onSaved: vi.fn(), onFailed: vi.fn() };
    await saveChoice(async () => { throw new Error("x"); }, { never: true }, then);
    expect(then.onFailed).toHaveBeenCalledTimes(1);
  });
  it("a stored save closes", async () => {
    const then = { onSaved: vi.fn(), onFailed: vi.fn() };
    await saveChoice(async () => true, { never: true }, then);
    expect(then.onSaved).toHaveBeenCalledTimes(1);
    expect(then.onFailed).not.toHaveBeenCalled();
  });
});

describe("a hidden chat", () => {
  const on = { ownChat: true, visible: true, hasMessages: true, streaming: false, decided: false };
  it("starts no check, so it makes no fetch and no write", () => {
    expect(mayCheck(on)).toBe(true);
    expect(mayCheck({ ...on, visible: false })).toBe(false);
  });
});

describe("the close callback", () => {
  it("hides the sheet, then runs onClosed", () => {
    const order: string[] = [];
    closeAndNotify(() => order.push("hide"), () => order.push("closed"));
    expect(order).toEqual(["hide", "closed"]);
    expect(() => closeAndNotify(() => undefined)).not.toThrow();
  });
});

// ── PUSH-ASK (task 4960): the desktop card ─────────────────────────────────

describe("the desktop card", () => {
  it("is a labelled region with ONE button, Turn on, and the close button", () => {
    const { tree, buttons, byLabel, html, fns } = setup({ kind: "desk" });
    expect(tree.props["aria-label"]).toBe("Get notified on this computer");
    expect(html).toContain("questions and decisions that need you reach this computer");
    expect(byLabel("Turn on")).toBeDefined();
    expect(byLabel("Remind me later")).toBeUndefined();
    expect(byLabel("Don't ask again")).toBeUndefined();
    expect(byLabel("Got it")).toBeUndefined();
    // Turn on and the close button, nothing more.
    expect(buttons).toHaveLength(2);
    (byLabel("Turn on")!.props.onClick as () => void)();
    expect(fns.onTurnOn).toHaveBeenCalledTimes(1);
  });

  it("never names the model or a tool", () => {
    expect(setup({ kind: "desk" }).html).not.toMatch(/claude|gpt|openai|anthropic|\btool\b/i);
  });
});

const NOW = new Date(2026, 11, 2, 10, 0);
const KEY_ON = { kind: "key" as const, key: "k", prompt: false, interrupts: true };

function deskFakes(over: Partial<DeskCheck> = {}) {
  const m = new Map<string, string>();
  const store = { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) };
  const c: DeskCheck = {
    email: "asha@example.com",
    ownChat: true,
    messageCount: 2,
    support: "supported",
    store,
    permission: () => "default",
    fetchKey: vi.fn(async () => KEY_ON),
    loadState: vi.fn(async () => ({})),
    endpoint: vi.fn(async () => null),
    registered: vi.fn(async () => false),
    now: () => NOW,
    ...over,
  };
  return { c, m };
}

describe("checkDesk", () => {
  it("shows the card with the flag on and push off for this account", async () => {
    expect(await checkDesk(deskFakes().c)).toBe("show");
  });

  it("hides the card when the flag is off", async () => {
    const { c } = deskFakes({ fetchKey: vi.fn(async () => ({ ...KEY_ON, interrupts: false })) });
    expect(await checkDesk(c)).toBe("hide");
    for (const off of [{ kind: "off" as const }, { kind: "not-configured" as const }, { kind: "error" as const }]) {
      expect(await checkDesk(deskFakes({ fetchKey: vi.fn(async () => off) }).c)).toBe("hide");
    }
  });

  it("the phone flag alone does not open the desktop card", async () => {
    const { c } = deskFakes({ fetchKey: vi.fn(async () => ({ ...KEY_ON, prompt: true, interrupts: false })) });
    expect(await checkDesk(c)).toBe("hide");
  });

  it("hides the card when this browser already gets this account's pushes", async () => {
    const { c } = deskFakes({
      permission: () => "granted",
      endpoint: vi.fn(async () => "https://push.example/1"),
      registered: vi.fn(async () => true),
    });
    expect(await checkDesk(c)).toBe("hide");
    expect(c.registered).toHaveBeenCalledWith("https://push.example/1");
  });

  it("shows the card when the browser allows push but this account has no row here", async () => {
    const { c } = deskFakes({
      permission: () => "granted",
      endpoint: vi.fn(async () => "https://push.example/1"),
      registered: vi.fn(async () => false),
    });
    expect(await checkDesk(c)).toBe("show");
  });

  it("an ask today makes no request and hides the card", async () => {
    const { c, m } = deskFakes();
    m.set(deskAskKey("asha@example.com"), localDay(NOW));
    expect(await checkDesk(c)).toBe("hide");
    expect(c.fetchKey).not.toHaveBeenCalled();
  });

  it("an ask today for another account leaves this account free", async () => {
    const { c, m } = deskFakes();
    m.set(deskAskKey("ravi@example.com"), localDay(NOW));
    expect(await checkDesk(c)).toBe("show");
  });

  it("a refused permission makes no request", async () => {
    const { c } = deskFakes({ permission: () => "denied" });
    expect(await checkDesk(c)).toBe("hide");
    expect(c.fetchKey).not.toHaveBeenCalled();
  });

  it("Don't ask again on the phone sheet holds the card back too", async () => {
    expect(await checkDesk(deskFakes({ loadState: vi.fn(async () => ({ never: true })) }).c)).toBe("hide");
  });

  it("waits while the session loads, and when the state read fails", async () => {
    const loading = deskFakes({ email: null });
    expect(await checkDesk(loading.c)).toBe("wait");
    expect(loading.c.fetchKey).not.toHaveBeenCalled();
    expect(await checkDesk(deskFakes({ loadState: vi.fn(async () => null) }).c)).toBe("wait");
  });
});

describe("applyDeskVerdict", () => {
  it("marks today's ask for this account, then draws the desk card", () => {
    const { c, m } = deskFakes();
    const show = vi.fn();
    applyDeskVerdict("show", { email: "asha@example.com", store: c.store, now: NOW, show });
    expect(m.get(deskAskKey("asha@example.com"))).toBe(localDay(NOW));
    expect(show.mock.calls).toEqual([["desk"]]);
  });

  it("does nothing for another verdict, or with no account", () => {
    const { c, m } = deskFakes();
    const show = vi.fn();
    applyDeskVerdict("hide", { email: "asha@example.com", store: c.store, now: NOW, show });
    applyDeskVerdict("wait", { email: "asha@example.com", store: c.store, now: NOW, show });
    applyDeskVerdict("show", { email: null, store: c.store, now: NOW, show });
    expect(m.size).toBe(0);
    expect(show).not.toHaveBeenCalled();
  });

  it("the sheet acts on its check through this one function", () => {
    const src = readFileSync(new URL("./PushPromptSheet.tsx", import.meta.url), "utf8");
    expect(src).toContain("applyDeskVerdict(verdict, { email, store, now: new Date(), show: setKind });");
  });
});

describe("a failure that names a browser address (task 6379)", () => {
  it("draws the note and a Copy button, on the card and the sheet", () => {
    for (const kind of ["desk", "turn-on"] as const) {
      const { html } = setup({ kind, note: "Open brave://settings/privacy.", copy: "brave://settings/privacy" });
      expect(html).toContain("Open brave://settings/privacy.");
      expect(html).toContain("Copy address");
    }
    expect(setup({ note: "No address here." }).html).not.toContain("Copy address");
  });

  it("copyAddress writes the address, and answers false on a refusal", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    expect(await copyAddress("brave://settings/privacy")).toBe(true);
    expect(writeText).toHaveBeenCalledWith("brave://settings/privacy");
    writeText.mockRejectedValueOnce(new Error("no"));
    expect(await copyAddress("x")).toBe(false);
    vi.unstubAllGlobals();
  });
});
