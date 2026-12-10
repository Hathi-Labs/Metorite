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
  STALE_DAYS,
  WATCH_EVERY_MS,
  WATCH_FOR_MS,
  WATCH_SLOW_MS,
  watchSeen,
} from "./embedDiagnose";
import type { FormEmbed, SeenOn } from "./types";

const NOW = Date.parse("2026-12-10T12:00:00Z");
const ago = (days: number, minutes = 0) => new Date(NOW - days * 86_400_000 - minutes * 60_000).toISOString();
const seen = (over: Partial<SeenOn> = {}): SeenOn => ({ host: "www.acme.com", via: "script", first_at: ago(30), last_at: ago(0, 5), ...over });
const embed: FormEmbed = JSON.parse(createFormsStub().handle("GET", "/api/crm/forms/form-live/embed").body);

describe("the states", () => {
  it("waits when no website loaded the form", () => {
    for (const none of [undefined, []]) {
      const c = connectionOf(none, NOW);
      expect(c.state).toBe("waiting");
      expect(connectionWords(c, NOW, true)).toEqual({
        title: "Waiting for your website",
        line: "Paste the code on your website, open the page and scroll to the form. This turns green by itself.",
      });
    }
  });
  it("never says that it turns green by itself after the reads end", () => {
    const { line } = connectionWords(connectionOf([], NOW), NOW, false);
    expect(line).not.toContain("by itself");
    expect(line).toContain("check again");
  });
  it("is connected with the website and the time", () => {
    const c = connectionOf([seen()], NOW);
    expect(c.state).toBe("connected");
    expect(connectionWords(c, NOW, true)).toEqual({ title: "www.acme.com", line: "Your form loaded on this website 5 min ago." });
  });
  it("says that it could not check, and never Waiting, after a read that failed", () => {
    const c = connectionOf([], NOW, true);
    expect(c.state).toBe("unknown");
    expect(connectionWords(c, NOW, true, true)).toEqual({
      title: "We could not check",
      line: "The connection dropped, or our server did not answer. We try again by itself.",
    });
    expect(connectionWords(c, NOW, false, true).line).toContain("Check again.");
    const green = connectionOf([seen()], NOW, true);
    expect(green.state).toBe("connected");
    expect(connectionWords(green, NOW, true, true).line).toBe("Your form loaded on this website 5 min ago. We could not check just now. We try again by itself.");
  });
  it("is not seen for a while after 14 days, and not before", () => {
    expect(connectionOf([seen({ last_at: ago(STALE_DAYS) })], NOW).state).toBe("connected");
    const c = connectionOf([seen({ last_at: ago(STALE_DAYS, 1) })], NOW);
    expect(c.state).toBe("stale");
    const { title, line } = connectionWords(c, NOW, true);
    expect(title).toBe("Not seen for a while");
    expect(line).toContain("www.acme.com, 14 days ago");
  });
  it("has a word for each state that fits the chip", () => {
    for (const s of ["waiting", "connected", "stale", "unknown"] as const) expect(connectionChip(s).label.length).toBeLessThan(12);
  });
  it("reads the keys that the server writes", () => {
    const source = readFileSync(new URL("../../../../../../../apps/services/gateway/gateway/routes/crm/form_seen.py", import.meta.url), "utf-8");
    for (const key of Object.keys(seen())) expect(source).toContain(`"${key}":`);
    expect(source).toContain('SCRIPT, IFRAME = "script", "iframe"');
    expect(source, "the server keeps no page").not.toContain('"path":');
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
    for (const w of ["not published", "blocks the form", "ad blocker", "cookie banner", "https://", "Scroll down to the form", "page builders hide their name", "preview of your website editor can count too"]) expect(text).toContain(w);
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

  it("reads at once, then every 15 seconds, and once a minute when it is green", async () => {
    let connected = false;
    const read = vi.fn(async () => connected);
    const { onEnd } = start(read);
    await step(0);
    expect(read).toHaveBeenCalledTimes(1);
    await step(WATCH_EVERY_MS - 1);
    expect(read).toHaveBeenCalledTimes(1);
    await step(1);
    expect(read).toHaveBeenCalledTimes(2);
    connected = true;
    await step();
    expect(read).toHaveBeenCalledTimes(3);
    await step(WATCH_SLOW_MS - 1);
    expect(read).toHaveBeenCalledTimes(3);
    await step(1);
    expect(read).toHaveBeenCalledTimes(4);
    expect(onEnd).not.toHaveBeenCalled();
  });
  it.each([[false, 40], [true, 10]])("stops after 10 minutes of a tab in view, and says so (green: %s)", async (green, reads) => {
    const read = vi.fn(async () => green);
    const { onEnd, doc } = start(read);
    await step(3 * WATCH_FOR_MS);
    expect(read).toHaveBeenCalledTimes(reads);
    expect(WATCH_FOR_MS).toBe(10 * 60_000);
    expect(onEnd).toHaveBeenCalledTimes(1);
    expect(doc.listeners.size).toBe(0);
    doc.show("visible");
    await step();
    expect(read).toHaveBeenCalledTimes(reads);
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
