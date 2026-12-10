// The "Connected" mark, as plain functions (CRM-M10-UX-5, task 5015).
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createFormsStub } from "./__fixtures__/formsStub";
import {
  connectionChip,
  connectionOf,
  connectionWords,
  cspLine,
  formsOrigin,
  helpItems,
  pageOf,
  STALE_DAYS,
  WATCH_EVERY_MS,
  WATCH_READS,
  watchSeen,
} from "./embedDiagnose";
import type { FormEmbed, SeenOn } from "./types";

const NOW = Date.parse("2026-12-10T12:00:00Z");
const ago = (days: number, minutes = 0) => new Date(NOW - days * 86_400_000 - minutes * 60_000).toISOString();
const seen = (over: Partial<SeenOn> = {}): SeenOn => ({ host: "www.acme.com", path: "/contact", via: "script", first_at: ago(30), last_at: ago(0, 5), ...over });
const embed: FormEmbed = JSON.parse(createFormsStub().handle("GET", "/api/crm/forms/form-live/embed").body);

describe("the three states", () => {
  it("waits when no website loaded the form", () => {
    for (const none of [undefined, []]) {
      const c = connectionOf(none, NOW);
      expect(c.state).toBe("waiting");
      expect(connectionWords(c, NOW, true)).toEqual({
        title: "Waiting for your website",
        line: "Paste the code on your website, then open the page. This turns green by itself.",
      });
    }
  });
  it("never says that it turns green by itself after the reads end", () => {
    const { line } = connectionWords(connectionOf([], NOW), NOW, false);
    expect(line).not.toContain("by itself");
    expect(line).toContain("check again");
  });
  it("is connected with the website, the page and the time", () => {
    const c = connectionOf([seen()], NOW);
    expect(c.state).toBe("connected");
    expect(connectionWords(c, NOW, true)).toEqual({ title: "www.acme.com/contact", line: "Your form loaded on this page 5 min ago." });
    const whole = connectionWords(connectionOf([seen({ path: "" })], NOW), NOW, true);
    expect(whole).toEqual({ title: "www.acme.com", line: "Your form loaded on this website 5 min ago." });
  });
  it("is not seen for a while after 14 days, and not before", () => {
    expect(connectionOf([seen({ last_at: ago(STALE_DAYS) })], NOW).state).toBe("connected");
    const c = connectionOf([seen({ last_at: ago(STALE_DAYS, 1) })], NOW);
    expect(c.state).toBe("stale");
    const { title, line } = connectionWords(c, NOW, true);
    expect(title).toBe("Not seen for a while");
    expect(line).toContain("www.acme.com/contact, 14 days ago");
  });
  it("shows only the website when the browser did not say which page", () => {
    expect(pageOf({ host: "acme.com", path: "" })).toBe("acme.com");
    expect(pageOf({ host: "acme.com", path: "/" })).toBe("acme.com");
  });
  it("has a word for each state that fits the chip", () => {
    for (const s of ["waiting", "connected", "stale"] as const) expect(connectionChip(s).label.length).toBeLessThan(12);
  });
  it("reads the keys that the server writes", () => {
    const source = readFileSync(new URL("../../../../../../../apps/services/gateway/gateway/routes/crm/form_seen.py", import.meta.url), "utf-8");
    for (const key of Object.keys(seen())) expect(source).toContain(`"${key}":`);
    expect(source).toContain('SCRIPT, IFRAME = "script", "iframe"');
  });
});

describe("why it does not show up", () => {
  it("gives the exact line for a site that blocks frames or scripts, with the real forms host", () => {
    const host = formsOrigin(embed);
    expect(host).toMatch(/^https:\/\/[^/]+$/);
    expect(embed.script_snippet).toContain(`src="${host}/f/embed.js"`);
    expect(cspLine(embed)).toBe(`Please add this to the Content-Security-Policy of our website: script-src ${host}; frame-src ${host}`);
    expect(helpItems(embed, []).find((i) => i.copy)?.copy).toBe(cspLine(embed));
  });
  it("never breaks on a link that is not an address", () => {
    expect(formsOrigin({ hosted_url: "nonsense" })).toBe("");
  });
  it("says each reason in plain words", () => {
    const text = helpItems(embed, []).map((i) => `${i.title} ${i.text}`).join("\n");
    for (const w of ["not published", "blocks the form", "ad blocker", "cookie banner", "https://"]) expect(text).toContain(w);
    expect(text).not.toContain("not on the list");
  });
  it("names the allowed websites when the form has a list", () => {
    const item = helpItems(embed, ["https://a.com", "https://b.org"])[1];
    expect(item.title).toBe("Your website is not on the list.");
    expect(item.text).toContain("Only https://a.com, https://b.org may show this form.");
  });
});

/** A tab that the test hides and shows. */
function fakeDoc() {
  const on = new Set<() => void>();
  return {
    visibilityState: "visible" as DocumentVisibilityState,
    addEventListener: (_: string, fn: unknown) => void on.add(fn as () => void),
    removeEventListener: (_: string, fn: unknown) => void on.delete(fn as () => void),
    show(state: DocumentVisibilityState) {
      this.visibilityState = state;
      on.forEach((fn) => fn());
    },
    listeners: on,
  };
}

describe("the watch", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());
  const step = (ms = WATCH_EVERY_MS) => vi.advanceTimersByTimeAsync(ms);
  const start = (read: () => Promise<boolean>) => {
    const doc = fakeDoc();
    const onEnd = vi.fn();
    return { doc, onEnd, stop: watchSeen(read, onEnd, { doc: doc as unknown as Document }) };
  };

  it("reads at once, then every 15 seconds, and stops when the website is there", async () => {
    let connected = false;
    const read = vi.fn(async () => connected);
    const { doc, onEnd } = start(read);
    await step(0);
    expect(read).toHaveBeenCalledTimes(1);
    await step(WATCH_EVERY_MS - 1);
    expect(read).toHaveBeenCalledTimes(1);
    await step(1);
    expect(read).toHaveBeenCalledTimes(2);
    connected = true;
    await step();
    await step(10 * WATCH_EVERY_MS);
    expect(read).toHaveBeenCalledTimes(3);
    expect(onEnd).not.toHaveBeenCalled();
    expect(doc.listeners.size).toBe(0);
  });
  it("stops after 10 minutes of a tab in view, and says so", async () => {
    const read = vi.fn(async () => false);
    const { onEnd, doc } = start(read);
    await step(WATCH_READS * 2 * WATCH_EVERY_MS);
    expect(read).toHaveBeenCalledTimes(WATCH_READS);
    expect(WATCH_READS * WATCH_EVERY_MS).toBe(10 * 60_000);
    expect(onEnd).toHaveBeenCalledTimes(1);
    doc.show("visible");
    await step();
    expect(read).toHaveBeenCalledTimes(WATCH_READS);
  });
  it("reads nothing while the tab is hidden, and reads when it comes back", async () => {
    const read = vi.fn(async () => false);
    const { doc } = start(read);
    await step(0);
    doc.show("hidden");
    await step(60 * 60_000);
    expect(read).toHaveBeenCalledTimes(1);
    doc.show("visible");
    await step(0);
    expect(read).toHaveBeenCalledTimes(2);
  });
  it("never reads more than once in 15 seconds when the tab flips", async () => {
    const read = vi.fn(async () => false);
    const { doc } = start(read);
    await step(0);
    for (let i = 0; i < 20; i++) {
      doc.show("hidden");
      doc.show("visible");
      await step(100);
    }
    expect(read).toHaveBeenCalledTimes(1);
    await step();
    expect(read).toHaveBeenCalledTimes(2);
  });
  it("goes on after a read that fails", async () => {
    const read = vi.fn().mockRejectedValueOnce(new Error("no")).mockResolvedValue(true);
    start(read);
    await step(0);
    await step();
    expect(read).toHaveBeenCalledTimes(2);
  });
  it("stops with the tab, also in the middle of a read", async () => {
    let answer: (done: boolean) => void = () => {};
    const read = vi.fn(() => new Promise<boolean>((r) => (answer = r)));
    const { stop, doc } = start(read);
    stop();
    answer(false);
    await step(10 * WATCH_EVERY_MS);
    expect(read).toHaveBeenCalledTimes(1);
    expect(doc.listeners.size).toBe(0);
  });
});
