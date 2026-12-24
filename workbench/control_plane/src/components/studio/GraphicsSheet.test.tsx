// STU-ART-4 (task 6547): the graphics of the app in the IDE, and the cost that each generate names first.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import {
  ART_FAILED, ART_PENDING, ART_TOO_LARGE, ART_UPLOAD_BYTES, artUrl, deleteArt, graphicsOf, makeArt, uploadArt,
} from "@/lib/studio/artApi";
import { draftDiffers, draftHashes, picturesOf, readVersionHashes } from "@/lib/studio/draftLive";
import { NEW_TRACKER, observe } from "@/lib/studio/landedChange";
import type { PackageDraft } from "@/lib/studio/packageDraft";
import { ART_COST, artAsk } from "./GraphicsSheet";

const PKG = "6f1f7a3e-2b0f-4f43-a3a5-0d3f8f6f9c11";
const HERO = { name: "hero", stamp: "a".repeat(64), kind: "banner" as const };

const seen = (status = 200, body: unknown = {}) => {
  const calls: { url: string; init: RequestInit }[] = [];
  const fetchImpl = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Response(JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  return { calls, fetchImpl };
};

describe("the graphics of a manifest", () => {
  it("lists them by name and leaves out another shape", () => {
    const assets = { hero: { stamp: HERO.stamp, kind: "banner" }, "../x": { stamp: "b", kind: "icon" }, bad: { kind: "icon" },
      empty: { stamp: "c", kind: "poster" }, art: { stamp: "d", kind: "icon" } };
    expect(graphicsOf({ assets }).map((g) => g.name)).toEqual(["art", "hero"]);
    expect(graphicsOf(null)).toEqual([]);
    expect(graphicsOf({})).toEqual([]);
  });
  it("draws the draft picture with its stamp", () => {
    expect(artUrl(PKG, HERO)).toBe(`/api/studio/packages/${PKG}/assets/hero?view=draft&v=${"a".repeat(12)}`);
  });
});

describe("the question before an act", () => {
  // The done-when of ART-4. Mutation: give a first generate no question -> red.
  it("asks before EVERY generate and names the cost", () => {
    for (const held of [[], [HERO]]) {
      const ask = artAsk({ act: "make", name: "hero", kind: "banner", subject: "" }, held);
      expect(ask?.body).toContain(ART_COST);
    }
    expect(artAsk({ act: "make", name: "hero", kind: "banner", subject: "" }, [HERO])?.body).toContain("follows the name only");
    expect(artAsk({ act: "make", name: "hero", kind: "banner", subject: "a flag" }, [HERO])?.body).not.toContain("name only");
  });
  it("asks before a delete and before a replacing upload, and not before a first upload", () => {
    expect(artAsk({ act: "delete", name: "hero" }, [HERO])?.destructive).toBe(true);
    const upload = { act: "upload" as const, name: "hero", kind: "banner" as const, file: new Blob() };
    expect(artAsk(upload, [HERO])?.title).toBe('Replace "hero"?');
    expect(artAsk(upload, [])).toBeNull();
  });
  it("runs no act past the question: the buttons call `start`, and only `start` and the dialog call `run`", () => {
    const src = readFileSync(new URL("./GraphicsSheet.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    expect(src.match(/\brun\(a\)/g)).toHaveLength(2);
    expect(src).not.toMatch(/onClick=\{\(\) => (void )?run\(/);
    expect(src).not.toMatch(/onClick=\{[^}]*(makeArt|uploadArt|deleteArt)/);
  });
});

describe("the writes", () => {
  it("sends each one to the route of its name", async () => {
    const a = seen();
    await makeArt(PKG, "hero", "banner", "a red flag", a.fetchImpl);
    await uploadArt(PKG, "hero", "icon", new Blob([new Uint8Array([1])]), a.fetchImpl);
    await deleteArt(PKG, "hero", a.fetchImpl);
    expect(a.calls.map((c) => [c.init.method, c.url])).toEqual([
      ["POST", `/api/studio/packages/${PKG}/assets/hero`],
      ["PUT", `/api/studio/packages/${PKG}/assets/hero?kind=icon`],
      ["DELETE", `/api/studio/packages/${PKG}/assets/hero`],
    ]);
    expect(a.calls[0].init.body).toBe('{"kind":"banner","subject":"a red flag"}');
  });
  it("turns a refusal into its sentence, a late picture into pending, and a large file into no call", async () => {
    const credits = "Your organization is out of AI credits.";
    expect(await makeArt(PKG, "hero", "icon", "", seen(402, { detail: { code: "art_refused", message: credits } }).fetchImpl))
      .toEqual({ ok: false, message: credits });
    expect(await makeArt(PKG, "hero", "icon", "", seen(504, { detail: { code: "art_pending" } }).fetchImpl))
      .toEqual({ ok: false, pending: true, message: ART_PENDING });
    expect(await makeArt(PKG, "hero", "icon", "", seen(500).fetchImpl)).toEqual({ ok: false, message: ART_FAILED });
    // Task 6691: a send that drops waits for the draft, because the gateway may still bill and keep the picture.
    const down = (async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    expect(await makeArt(PKG, "hero", "icon", "", down)).toEqual({ ok: false, pending: true, message: ART_PENDING });
    const b = seen();
    const big = new Blob([new Uint8Array(ART_UPLOAD_BYTES + 1)]);
    expect(await uploadArt(PKG, "hero", "icon", big, b.fetchImpl)).toEqual({ ok: false, message: ART_TOO_LARGE });
    expect(b.calls).toEqual([]);
  });
});

describe("a change of graphics only is a change to publish", () => {
  const live = { version: { manifest: { name: "a" } }, manifest_hash: "h", files_sha256: "f" };
  const drafted = (manifest: unknown) => draftHashes("h", true, { sha: "f" }, manifest);
  // `manifest_hash` leaves out the pictures. Mutation: drop the pictures line of `draftDiffers` -> red.
  it("differs for a new graphic, a new stamp and a new logo", () => {
    const at = readVersionHashes(live);
    expect(draftDiffers(drafted({ name: "a" }), at)).toBe(false);
    expect(draftDiffers(drafted({ name: "a", assets: {} }), at)).toBe(false);
    expect(draftDiffers(drafted({ assets: { hero: { stamp: "1", kind: "icon" } } }), at)).toBe(true);
    expect(draftDiffers(drafted({ logo: "0123456789ab" }), at)).toBe(true);
    expect(picturesOf({ assets: { a: { stamp: "1" } } })).not.toBe(picturesOf({ assets: { a: { stamp: "2" } } }));
  });
  it("claims nothing when a side is not known", () => {
    expect(draftDiffers(drafted(undefined), readVersionHashes(live))).toBe(false);
    expect(picturesOf(null)).toBeUndefined();
  });
});

describe("a graphic change in the IDE", () => {
  const draft = (manifest: unknown, hash = "h") => ({ manifest, manifestHash: hash, liveVersion: null }) as unknown as PackageDraft;
  // Mutation: compare the whole manifest in `observe` -> the member's own picture lands as "another tab" -> red.
  it("lands no change of another tab and keeps the earlier change", () => {
    const first = observe(NEW_TRACKER, draft({ name: "a" }));
    const renamed = observe(first, draft({ name: "b" }, "h2"));
    expect(renamed.landed?.who).toBe("other");
    const drawn = observe(renamed, draft({ name: "b", logo: "1", assets: { hero: { stamp: "1", kind: "icon" } } }, "h2"));
    expect(drawn.landed).toBe(renamed.landed);
  });
  // Mutation: drop the key, the per-app open state or the `alive` check -> red.
  it("belongs to one app: keyed, closed on a move, and silent after it", () => {
    const shell = readFileSync(new URL("../../app/studio/build/components/OneShell.tsx", import.meta.url), "utf8");
    expect(shell).toContain("<GraphicsSheet key={pkg} open={graphicsFor === pkg}");
    expect(shell).toContain("if (graphicsFor !== null && graphicsFor !== pkg) setGraphicsFor(null);");
    const sheet = readFileSync(new URL("./GraphicsSheet.tsx", import.meta.url), "utf8");
    expect(sheet).toContain("if (!alive.current) return;");
  });
});
