/**
 * The admin switch of the work log (SRV-5d, task 7396, `metorite_forge.md`
 * §23.5 C and F).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { saveWorkLogSetting, workLogReadOf, type WorkLogSetting } from "./workLogSetting";
import { WorkLogView } from "./WorkLogCard";

const ON: WorkLogSetting = { on: true, works: true, why: null, days: 14 };
const NO_DELETE = "The work log cannot be on now. Old lines are deleted by a daily job.";
const draw = (setting: WorkLogSetting, refused: string | null = null) =>
  renderToStaticMarkup(createElement(WorkLogView, { setting, refused, saving: false, onChange: () => undefined }));

afterEach(() => vi.unstubAllGlobals());

describe("the switch", () => {
  it("shows the promise word for word", () => {
    expect(draw(ON)).toContain(
      "Metorite hides known forms of secrets. It cannot know each secret, and the agent can repeat a part of a file in its own words.",
    );
  });

  it("shows on, off and the days", () => {
    expect(draw(ON)).toContain('role="switch" aria-checked="true"');
    expect(draw(ON)).toContain("14 days");
    const off = draw({ ...ON, on: false, works: false, days: 1 });
    expect(off).toContain('aria-checked="false"');
    expect(off).toContain("1 day");
    expect(off).toContain("On again shows the lines that are left.");
    expect(off).not.toContain('role="alert"');
  });

  it("shows the result of a save", () => {
    const view = (over: { saving: boolean; saved?: boolean }) =>
      renderToStaticMarkup(createElement(WorkLogView, { setting: ON, refused: null, onChange: () => undefined, ...over }));
    expect(view({ saving: true })).toContain("Saving\u2026");
    expect(view({ saving: false, saved: true })).toContain("Saved.");
    expect(view({ saving: false })).not.toContain("Sav");
  });

  it("shows why the log cannot run, and the words of a refused press", () => {
    expect(draw({ ...ON, on: false, works: false, why: NO_DELETE })).toContain(NO_DELETE);
    expect(draw({ ...ON, works: false, why: NO_DELETE })).toContain(NO_DELETE);
    expect(draw({ ...ON, on: false, works: false }, "Only a person changes this setting.")).toContain(
      "Only a person changes this setting.",
    );
  });
});

describe("the reads and the write", () => {
  it("draws no card for a flag that is off or a person with no right", () => {
    expect(workLogReadOf(404, { detail: "Not Found" })).toEqual({ kind: "off" });
    expect(workLogReadOf(403, { detail: "No." })).toEqual({ kind: "off" });
    expect(workLogReadOf(200, ON)).toEqual({ kind: "ok", setting: ON });
  });

  it("says that another answer failed", () => {
    expect(() => workLogReadOf(502, null)).toThrow("did not load");
    expect(() => workLogReadOf(200, { rows: [] })).toThrow("did not load");
  });

  it("sends the whole value, and gives the words of a refusal", async () => {
    const sent: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      sent.push({ url, init });
      return Response.json({ detail: NO_DELETE }, { status: 409 });
    });
    expect(await saveWorkLogSetting(true, 7)).toEqual({ ok: false, why: NO_DELETE });
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe("/api/admin/agent-work-log");
    expect(sent[0].init?.method).toBe("PUT");
    expect(JSON.parse(String(sent[0].init?.body))).toEqual({ on: true, days: 7 });
  });

  it("gives a plain line when the server gives no words", async () => {
    vi.stubGlobal("fetch", async () => {
      throw new Error("down");
    });
    expect(await saveWorkLogSetting(false, 30)).toEqual({ ok: false, why: "The work log setting was not saved. Try again." });
  });
});
