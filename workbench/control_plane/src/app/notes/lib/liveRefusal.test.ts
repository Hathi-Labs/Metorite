import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LiveTranscription } from "./live";
import { MeetingRecorder } from "./recorder";

/** Task 6836. The gateway refuses the captions of a closed organization with words
 *  for the member. The recorder dropped them, and asked again each 30 seconds. */
describe("refused live captions", () => {
  afterEach(() => vi.unstubAllGlobals());

  const refusal = async (status: number, body: string) => {
    vi.stubGlobal("fetch", async () => new Response(body, { status }));
    const got: [string, boolean | undefined][] = [];
    const live = new LiveTranscription({
      onCaption: () => {},
      onUnavailable: (reason, refused) => got.push([reason, refused]),
    });
    expect(await live.start("m1")).toBe(false);
    return got;
  };

  it("marks a 403 as a refusal and keeps its words", async () => {
    const detail = "Your organization is suspended or closed, so live captions are off.";
    expect(await refusal(403, JSON.stringify({ detail }))).toEqual([[detail, true]]);
  });

  it("does not mark a copilot that is off, an outage, or a 403 with no words", async () => {
    expect((await refusal(409, '{"detail":"copilot_off"}'))[0][1]).toBe(false);
    expect((await refusal(503, "<html>"))[0][1]).toBe(false);
    expect((await refusal(403, "<html>"))[0]).toEqual(["token 403", false]);
  });

  it.each([
    [403, "Live captions are off.", 1],
    [409, "copilot_off", 3],
  ])("after a %i the recorder asks this often in 70 seconds", async (status, detail, asks) => {
    vi.useFakeTimers();
    try {
      const fetched = vi.fn(async () => new Response(JSON.stringify({ detail }), { status }));
      vi.stubGlobal("fetch", fetched);
      // Only the parts of a started recorder that the captions read.
      const rec = new MeetingRecorder("m1") as unknown as {
        audioCtx: object; stream: object; setupLive: () => Promise<void>;
      };
      Object.assign(rec, { audioCtx: {}, stream: {} });
      await rec.setupLive();
      await vi.advanceTimersByTimeAsync(70_000);
      expect(fetched).toHaveBeenCalledTimes(asks);
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the words on the page", () => {
    const read = (p: string) => readFileSync(join(__dirname, p), "utf-8");
    expect(read("recordingStore.ts")).toContain("liveRefusal: refused ? reason : null");
    expect(read("../session/[id]/page.tsx")).toMatch(/role="status"[\s\S]{0,300}\{liveRefusal\}/);
  });
});
