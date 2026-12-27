/** The panel before the page of a provider (`onboarding.md` §12.5, OB-16c). */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";

import { answerConsent, askConsent, consentAsked, consentWords, subscribeConsent, type ConsentSurface } from "./consent";

const SURFACES: ConsentSurface[] = ["google_calendar", "outlook_calendar", "google_drive"];
const repo = (path: string) => readFileSync(fileURLToPath(new URL(`../../../../${path}`, import.meta.url)), "utf8");
const src = (path: string) => readFileSync(fileURLToPath(new URL(`../${path}`, import.meta.url)), "utf8");

afterEach(() => {
  answerConsent(false);
  vi.unstubAllEnvs();
});

describe("the words", () => {
  it("say what it reads, what it never does and how to stop, for each surface", () => {
    for (const surface of SURFACES) {
      const words = consentWords(surface);
      const ids = words.points.map((p) => p.id);
      expect(ids).toEqual(expect.arrayContaining(["reads", "never", "stop"]));
      expect(words.points.find((p) => p.id === "stop")?.text).toContain("Disconnect");
      // Each sentence is short enough to read (docs/style_ste.md).
      for (const { text } of words.points) {
        for (const sentence of text.split(/(?<=\.)\s/)) expect(sentence.split(/\s+/).length, sentence).toBeLessThanOrEqual(25);
      }
    }
  });

  it("name the write of the calendar, and Drive has none", () => {
    for (const s of ["google_calendar", "outlook_calendar"] as const) {
      expect(consentWords(s).points.map((p) => p.id)).toContain("writes");
    }
    expect(consentWords("google_drive").points.map((p) => p.id)).not.toContain("writes");
  });

  // A new scope makes a sentence false. So the words and the scopes change in one pull request.
  it("match the scopes that the gateway asks for", () => {
    const gateway = "apps/services/gateway/gateway";
    expect(repo(`${gateway}/calendar_sync/google.py`)).toContain(
      'SCOPES: tuple[str, ...] = ("openid", "email", SCOPE_READ, SCOPE_APP)',
    );
    const outlook = repo(`${gateway}/calendar_sync/outlook.py`);
    expect([...outlook.matchAll(/"https:\/\/graph\.microsoft\.com\/([A-Za-z.]+)"/g)].map((m) => m[1])).toEqual([
      "User.Read",
      "Calendars.ReadWrite",
    ]);
    expect(new Set(repo(`${gateway}/kb_sources/google_drive/auth.py`).match(/auth\/drive[a-z.]*/g))).toEqual(
      new Set(["auth/drive.readonly"]),
    );
  });
});

describe("the question", () => {
  it("asks nothing with the flag off, or with no host to draw it", async () => {
    const off = subscribeConsent(() => undefined);
    vi.stubEnv("NEXT_PUBLIC_CONSENT_PANEL", "");
    expect(await askConsent("google_drive")).toBe(true);
    off();
    vi.stubEnv("NEXT_PUBLIC_CONSENT_PANEL", "1");
    expect(await askConsent("google_drive")).toBe(true);
    expect(consentAsked()).toBeNull();
  });

  it("holds the connect until the member answers", async () => {
    vi.stubEnv("NEXT_PUBLIC_CONSENT_PANEL", "1");
    const host = vi.fn();
    const off = subscribeConsent(host);
    for (const go of [true, false]) {
      const asked = askConsent("google_calendar");
      expect(consentAsked()).toBe("google_calendar");
      answerConsent(go);
      expect(await asked).toBe(go);
      expect(consentAsked()).toBeNull();
    }
    expect(host).toHaveBeenCalledTimes(4);
    off();
  });

  it("ends with a no when another question comes, or when the host goes", async () => {
    vi.stubEnv("NEXT_PUBLIC_CONSENT_PANEL", "1");
    const off = subscribeConsent(() => undefined);
    const first = askConsent("google_calendar");
    const second = askConsent("google_drive");
    expect(await first).toBe(false);
    expect(consentAsked()).toBe("google_drive");
    off();
    expect(await second).toBe(false);
  });
});

describe("each connect asks first", () => {
  it("in the calendar hook and in the Drive view, and a Reconnect does not", () => {
    expect(src("app/calendar/lib/useCalendarConnect.ts")).toContain("if (!again && !(await askConsent(CONSENT_SURFACE[p])))");
    expect(src("app/knowledge/components/SourcesView.tsx")).toContain('if (!again && !(await askConsent("google_drive")))');
    expect(src("app/knowledge/components/SourcesView.tsx")).toContain("onReconnect={() => void connect(true)}");
    expect(src("components/AppShell.tsx").match(/<ConsentPanelHost \/>/g)).toHaveLength(1);
  });
});
