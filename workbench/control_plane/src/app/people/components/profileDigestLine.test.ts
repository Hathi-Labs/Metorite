/**
 * "Leave my line out of team standups" on My Profile (CH-TEAM-3c-1).
 *
 * The SERVER decides whether the section draws: the prefs read gives
 * `team_digest_open: true` only in an org where a team standup can post. The
 * gateway half is `tests/unit/test_my_day_prefs.py`. These cases chain the
 * real prefs client into the real panel, rendered to markup, so no DOM is
 * needed.
 */
import { readFileSync } from "node:fs";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { loadFeedPrefs } from "@/lib/shell/feed";

import {
  LINE_OFF_LABEL,
  LINE_OFF_SAVE_FAILED,
  TeamStandupPanel,
  TeamStandupSection,
  lineOffView,
  loadLineOffView,
  saveLineOff,
} from "./TeamStandupSection";

/** A prefs route that stores each PUT, for an org that is open or off. */
function route(open: boolean) {
  const stored: Record<string, unknown> = {};
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    expect(url).toBe("/api/shell/feed/prefs");
    if (init?.method === "PUT") {
      const body = JSON.parse(init.body as string);
      // The body names the key and the value, and no org and no member.
      expect(Object.keys(body)).toEqual(["key", "value"]);
      stored[body.key] = body.value;
      return Response.json({ ...stored });
    }
    return Response.json(open ? { ...stored, team_digest_open: true } : { ...stored });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { stored, fetch: fetchMock };
}

const panel = (lineOff: boolean | null, extra: { saving?: boolean; failed?: boolean } = {}) =>
  renderToStaticMarkup(
    createElement(TeamStandupPanel, { lineOff, onChange: () => undefined, ...extra }),
  );

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the server decides whether the section draws", () => {
  it("draws the switch with its state in an org with team channels open", async () => {
    route(true);
    const view = lineOffView(await loadFeedPrefs());
    expect(view).toBe(false);
    const html = panel(view);
    expect(html).toContain('role="switch"');
    expect(html).toContain('aria-checked="false"');
    expect(html).toContain(`aria-label="${LINE_OFF_LABEL}"`);
    expect(LINE_OFF_LABEL).toBe("Leave my line out of team standups");
  });

  it("draws NOTHING in an org that is off, even with a stored value", async () => {
    const r = route(false);
    r.stored.team_digest_line_off = true;
    const view = lineOffView(await loadFeedPrefs());
    expect(view).toBeNull();
    expect(panel(view)).toBe("");
  });

  it.each([
    ["a failed read", null],
    ["a false", { team_digest_open: false }],
    ["a text", { team_digest_open: "true" }],
  ])("draws nothing on %s", (_why, prefs) => {
    expect(lineOffView(prefs)).toBeNull();
  });

  it("the section draws nothing before the server answers, and asks nothing while it renders", () => {
    const r = route(true);
    expect(renderToStaticMarkup(createElement(TeamStandupSection))).toBe("");
    expect(r.fetch).not.toHaveBeenCalled();
  });
});

describe("the read of the section keeps the org gate", () => {
  const answer = (body: unknown, status = 200) =>
    vi.stubGlobal("fetch", vi.fn(async () => Response.json(body, { status })));

  it("gives null with no team_digest_open, even with a stored value", async () => {
    answer({ team_digest_line_off: true });
    expect(await loadLineOffView()).toBeNull();
  });

  it("gives null on a failed read", async () => {
    answer({ team_digest_open: true }, 503);
    expect(await loadLineOffView()).toBeNull();
  });

  it.each([true, false])("gives %s in an open org", async (off) => {
    answer({ team_digest_open: true, team_digest_line_off: off });
    expect(await loadLineOffView()).toBe(off);
  });

  it("the effect reads through loadLineOffView only", () => {
    const src = readFileSync(new URL("./TeamStandupSection.tsx", import.meta.url), "utf8");
    const effect = src.slice(src.indexOf("useEffect(() => {"), src.indexOf("}, []);"));
    expect(effect).toContain("loadLineOffView().then(");
    expect(effect).not.toContain("loadFeedPrefs");
    expect(effect).not.toContain("team_digest");
  });
});

describe("the switch saves the key", () => {
  it("sets team_digest_line_off, then clears it, and reads it back", async () => {
    const r = route(true);
    expect(await saveLineOff(true)).toBe(true);
    expect(r.stored.team_digest_line_off).toBe(true);
    expect(lineOffView(await loadFeedPrefs())).toBe(true);
    expect(panel(true)).toContain('aria-checked="true"');
    expect(await saveLineOff(false)).toBe(false);
    expect(r.stored.team_digest_line_off).toBe(false);
    expect(lineOffView(await loadFeedPrefs())).toBe(false);
  });

  it("a failed save gives null, never a guess", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({}, { status: 503 })));
    expect(await saveLineOff(true)).toBeNull();
    // The handler keeps the old value on null.
    const src = readFileSync(new URL("./TeamStandupSection.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/if \(stored === null\) setFailed\(true\);\s+else setLineOff\(stored\)/);
  });

  it("draws the saving line, and the error under the switch", () => {
    const saving = panel(false, { saving: true });
    expect(saving).toContain("Saving…");
    expect(saving).toMatch(/<button[^>]*\sdisabled=""/);
    const failed = panel(true, { failed: true });
    expect(failed).toContain(LINE_OFF_SAVE_FAILED);
    expect(failed).toMatch(/role="alert"/);
    expect(failed).toContain('aria-checked="true"');
    expect(panel(false)).not.toContain("Saving…");
  });
});

describe("My profile", () => {
  it("draws the section beside Notifications", () => {
    const page = readFileSync(new URL("../me/page.tsx", import.meta.url), "utf8");
    expect(page).toMatch(/<NotificationsSection \/>[\s\S]{0,200}<TeamStandupSection \/>/);
  });
});
