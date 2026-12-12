// The preview of unsaved edits (WF-1a, task 5891).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createFormsStub } from "./__fixtures__/formsStub";
import { blankModel } from "./editorState";
import { getFormsApi } from "./formsApi";
import { defaultKind, FRAME_WIDTHS, frameScale, NARROW_PANE, PREVIEW_DELAY_MS, previewInput, startPreview } from "./livePreview";

const model = () => ({ ...blankModel({ owners: [] }), name: "Contact us", design: { headline: "Get a quote" } });

describe("what the preview sends", () => {
  it("holds only what a visitor can see", () => {
    expect(Object.keys(previewInput(model())).sort()).toEqual(["design", "fields", "landing", "name", "privacy_contact", "show_marketing_box"]);
    const same = JSON.stringify(previewInput(model()));
    expect(JSON.stringify(previewInput({ ...model(), source_tags: ["poster"], daily_cap: 3 }))).toBe(same);
    expect(JSON.stringify(previewInput({ ...model(), design: { look: "bold" } }))).not.toBe(same);
    // WF-4: the parts of a landing page that the chat wrote (task 5900).
    expect(JSON.stringify(previewInput({ ...model(), landing: { parts: [{ kind: "form" }] } }))).not.toBe(same);
  });
});

describe("the load of the page", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("waits for a pause, and a newer edit stops the older one", async () => {
    const load = vi.fn(async () => "<p>1</p>");
    const page = vi.fn();
    const stop = startPreview(load, PREVIEW_DELAY_MS, { page, fail: vi.fn() });
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS - 1);
    stop();
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS);
    expect(load).not.toHaveBeenCalled();
    startPreview(load, PREVIEW_DELAY_MS, { page, fail: vi.fn() });
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS);
    expect(page).toHaveBeenCalledWith("<p>1</p>");
  });
  it("drops the answer of an edit that is old, and the failure of its stop", async () => {
    let answer: (html: string) => void = () => {};
    let refuse: (e: Error) => void = () => {};
    const on = { page: vi.fn(), fail: vi.fn() };
    const a = startPreview(() => new Promise((ok) => (answer = ok)), 0, on);
    await vi.advanceTimersByTimeAsync(0);
    a();
    answer("<p>old</p>");
    const b = startPreview(() => new Promise((_, no) => (refuse = no)), 0, on);
    await vi.advanceTimersByTimeAsync(0);
    b();
    refuse(new Error("aborted"));
    await vi.advanceTimersByTimeAsync(0);
    expect(on.page).not.toHaveBeenCalled();
    expect(on.fail).not.toHaveBeenCalled();
  });
  it("says a load that failed", async () => {
    const on = { page: vi.fn(), fail: vi.fn() };
    startPreview(() => Promise.reject(new Error("502")), 0, on);
    await vi.advanceTimersByTimeAsync(0);
    expect(on.fail).toHaveBeenCalledTimes(1);
  });
});

describe("the frame", () => {
  it("shrinks a wide page and never grows a narrow one", () => {
    expect(frameScale(360, "desktop")).toBe(0.5);
    expect(frameScale(900, "desktop")).toBe(1);
    expect(frameScale(0, "desktop")).toBe(1);
  });
  it("shows a phone smaller than life, and smaller still in a narrow room", () => {
    expect(frameScale(800, "phone")).toBe(0.78);
    expect(frameScale(180, "phone")).toBe(0.5);
  });
});

describe("the frame fits its pane", () => {
  it("is never wider than the room it is in, for either page, in any pane", () => {
    for (const kind of ["desktop", "phone"] as const) {
      for (const narrow of [false, true]) {
        for (let room = 120; room <= 1200; room += 10) {
          expect(FRAME_WIDTHS[kind] * frameScale(room, kind, narrow)).toBeLessThanOrEqual(room + 1e-9);
        }
      }
    }
  });
  it("starts on the Phone page in a narrow pane, at true size, and on Desktop in a wide one", () => {
    expect(defaultKind(390)).toBe("phone");
    expect(defaultKind(NARROW_PANE - 1)).toBe("phone");
    expect(defaultKind(NARROW_PANE)).toBe("desktop");
    expect(defaultKind(1180)).toBe("desktop");
    expect(defaultKind(0)).toBe("desktop");
    expect(frameScale(390, "phone", true)).toBe(1);
    expect(frameScale(800, "phone")).toBe(0.78);
  });
});

describe("the client", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("posts the edits and reads a page", async () => {
    const stub = createFormsStub();
    vi.stubGlobal("fetch", stub.fetch);
    expect(await getFormsApi().preview(previewInput(model()))).toContain("<h1>Get a quote</h1>");
    expect(stub.calls[0]).toMatchObject({ method: "POST", path: "/api/crm/forms/preview" });
  });
  it.each([
    ["a refusal", new Response("{}", { status: 404, headers: { "Content-Type": "application/json" } })],
    ["an answer that is no page", new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })],
    ["a sign-in page", Object.defineProperty(new Response("<p>", { headers: { "Content-Type": "text/html" } }), "redirected", { value: true })],
  ])("throws for %s", async (_name, res) => {
    vi.stubGlobal("fetch", async () => res);
    await expect(getFormsApi().preview(previewInput(model()))).rejects.toThrow();
  });
});
