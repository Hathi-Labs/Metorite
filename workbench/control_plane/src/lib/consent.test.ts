/** The panel before the page of a provider (`onboarding.md` §12.5, OB-16c). */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";

import { disconnectCopy } from "@/app/calendar/lib/calendarConnections";
import { answerConsent, askConsent, consentAsked, consentWords, subscribeConsent, type ConsentSurface } from "./consent";

const SURFACES: ConsentSurface[] = ["google_calendar", "outlook_calendar", "google_drive"];
const repo = (path: string) => readFileSync(fileURLToPath(new URL(`../../../../${path}`, import.meta.url)), "utf8");
const text = (s: ConsentSurface, id: string) => consentWords(s).points.find((p) => p.id === id)!.text;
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
    // The one scope outside the tuple: only an org that may send invites (MEET-1).
    expect(repo(`${gateway}/calendar_sync/google.py`)).toContain('"scope": " ".join((*SCOPES, SCOPE_SEND) if send else SCOPES)');
    expect(text("google_calendar", "writes")).toContain("Google also asks to let it change events on calendars that you own.");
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

describe("the facts behind the words", () => {
  it("the calendar tool gives the AI the title, the time and the place, and nothing more", () => {
    const line = repo("apps/skills/skill-my-tasks/skill_my_tasks/core.py").split("def _event_line")[1].split("\nasync def")[0];
    expect(new Set([...line.matchAll(/entry\.get\("(\w+)"/g)].map((m) => m[1]))).toEqual(
      new Set(["source", "status", "busy", "title", "location"]),
    );
    for (const s of ["google_calendar", "outlook_calendar"] as const) {
      expect(text(s, "reads")).toContain("The AI can read the title, the time, the place and the call link when it helps you with your calendar or your customers.");
    }
  });

  it("the AI reads the names of Drive files, and the panel says it", () => {
    expect(repo("packages/acb_skills/acb_skills/knowledge_tools.py")).toMatch(/async def list_sources\([\s\S]*?\/tree"[\s\S]*?node\.get\('name'\)/);
    expect(text("google_drive", "reads")).toContain("The AI reads the names when it helps you with Knowledge.");
  });

  it("the meeting line of a deal gives the AI the title, the time and the place, and nothing more", () => {
    const line = repo("apps/agents/agent-crm/agents.py").split('entry.get("meeting") or {}')[1].split("continue")[0];
    expect(new Set([...line.matchAll(/meeting(?:\.get\('|\.get\("|\[')(\w+)/g)].map((m) => m[1]))).toEqual(new Set(["title", "location"]));
    // Code that the AI writes can read the whole answer of the timeline, so the words name the call link too.
    const row = repo("apps/services/gateway/gateway/routes/tasks/entries.py").split("async def read_record_entries")[1].split("\nasync def")[0];
    expect(row).toContain('"conference_url"');
    expect(row).not.toMatch(/"(description|notes|attendees|guests)":/);
  });

  it("no code reads the text of a Drive file yet", () => {
    // KC-5b turns this red. That slice names the text in the panel, and who sees it.
    expect(repo("apps/services/gateway/gateway/kb_sources/google_drive/client.py")).toContain("raise NotImplementedError(NOT_IN_KC5A)");
    expect(text("google_drive", "reads")).toContain("does not read the text in your files");
  });

  it("a disconnect leaves the calendar at the provider, as its own dialog says", () => {
    for (const [s, p] of [["google_calendar", "google"], ["outlook_calendar", "outlook"]] as const) {
      const stays = `calendar in ${p === "google" ? "Google" : "Outlook"} stays until you delete it.`;
      expect(text(s, "stop")).toContain(stays);
      expect(disconnectCopy(p).body).toContain(stays);
    }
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
    expect(src("app/calendar/lib/useCalendarConnect.ts")).toContain("if (!(again && agreedBefore(p, rowId)) && !(await askConsent(CONSENT_SURFACE[p])))");
    expect(src("app/knowledge/components/SourcesView.tsx")).toContain('if (!again && !(await askConsent("google_drive")))');
    expect(src("app/knowledge/components/SourcesView.tsx")).toContain("onReconnect={() => void connect(true)}");
    expect(src("components/AppShell.tsx").match(/<ConsentPanelHost \/>/g)).toHaveLength(1);
  });
});
