/**
 * STU-ART-2 (task 6545, `ai_studio.md` §14 Group ART): `cc.door.asset` and the kit part `AppImage`.
 *
 * Mutations:
 *   - drop `opts.art === true` in `buildScreenSdk` -> "has asset only on both facts" turns red.
 *   - drop the name check of `door.asset` -> "gives null for a bad name" turns red.
 *   - make `createRealDoor` read `view=draft` -> "reads the live map" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { buildScreenSdk, screenDispatcher, TransferAnswer } from "@/app/build/apps/lib/ccBridge";
import { studioArtOn } from "@/lib/shell/shellPrefs";

import type { StudioDataDoor } from "./dataDoor";
import { webpSize } from "./fileThumb";
import { AppImage } from "./kit/app";
import { createLivePreviewDoor, createRealDoor, draftAsset, MAX_ASSET_BYTES } from "./realDoor";
import { makeSampleDoor } from "./sampleDoor";
import { frameDoor } from "./screenRuntime";

const PKG = "123e4567-e89b-12d3-a456-426614174000";
const webp = (size = 4, type = "image/webp") => () => new Response(new Uint8Array(size), { status: 200, headers: { "Content-Type": type } });

/** A fetch that keeps each URL. */
function spy(make: () => Response) {
  const urls: string[] = [];
  const fetchImpl = (async (u: RequestInfo | URL) => { urls.push(String(u)); return make(); }) as unknown as typeof fetch;
  return { urls, fetchImpl };
}

describe("the SDK of a screen (STU-ART)", () => {
  it("has asset only on both facts, and no marker stays", () => {
    const base = { slug: "s", nonce: "n" };
    expect(buildScreenSdk({ ...base, codeFirst: true, art: true })).toContain('call("door.asset"');
    for (const sdk of [
      buildScreenSdk(base), buildScreenSdk({ ...base, codeFirst: true }), buildScreenSdk({ ...base, art: true }),
    ]) {
      expect(sdk).not.toContain("door.asset");
      expect(sdk).not.toContain("__SA_");
    }
    // Off the art fact the script is the script with no art at all.
    expect(buildScreenSdk({ ...base, codeFirst: true, art: false })).toBe(buildScreenSdk({ ...base, codeFirst: true }));
  });

  it("reads the shell fact, and a missing field is off", () => {
    expect(studioArtOn({ studio_art: true })).toBe(true);
    for (const body of [{}, { studio_art: "true" }, null]) expect(studioArtOn(body)).toBe(false);
  });
});

describe("the door of the frame (STU-ART)", () => {
  it("has asset only when the SDK holds it, and passes the bytes through", async () => {
    const bytes = new ArrayBuffer(2);
    const door: Record<string, unknown> = { read: async () => [], run: async () => ({}) };
    vi.stubGlobal("window", { cc: { door } });
    try {
      expect(frameDoor().asset).toBeUndefined();
      door.asset = async (name: string) => (name === "hero" ? { mime: "image/webp", bytes } : null);
      expect(await frameDoor().asset?.("hero")).toEqual({ mime: "image/webp", bytes });
      expect(await frameDoor().asset?.("other")).toBeNull();
      let calls = 0;
      door.asset = async () => { calls += 1; return { mime: "image/webp", bytes }; };
      const kit = frameDoor();
      await Promise.all([kit.asset?.("hero"), kit.asset?.("hero"), kit.asset?.("hero")]);
      expect(calls).toBe(1);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe("door.asset in the parent", () => {
  const dispatch = (door: StudioDataDoor) => screenDispatcher({ door, navigate: () => undefined });
  const base = (): StudioDataDoor => ({ ...makeSampleDoor() });

  it("gives the bytes of a graphic, moved to the frame", async () => {
    const bytes = new ArrayBuffer(3);
    const answer = await dispatch({ ...base(), asset: async () => ({ mime: "image/webp", bytes }) })({ method: "door.asset", args: ["hero"] });
    expect(answer).toBeInstanceOf(TransferAnswer);
    expect((answer as TransferAnswer).value).toEqual({ mime: "image/webp", bytes });
  });

  it("keeps pictures out of the queue of the data reads", async () => {
    let open = 0;
    const door: StudioDataDoor = { ...base(), asset: async () => { open += 1; return null; } };
    const d = dispatch({ ...door, read: async () => [] });
    const pictures = Array.from({ length: 30 }, (_v, i) => d({ method: "door.asset", args: [`p${i}`] }));
    await expect(d({ method: "door.read", args: [{ action: "object:visit.list" }] })).resolves.toEqual([]);
    await expect(Promise.all(pictures)).resolves.toHaveLength(30);
    expect(open).toBe(30);
  });

  it("gives null for a bad name, a door with no read and a name the app does not have", async () => {
    const read = vi.fn(async () => null);
    const d = dispatch({ ...base(), asset: read });
    for (const name of ["", "A", "a/b", "..", 3, undefined]) expect(await d({ method: "door.asset", args: [name] })).toBeNull();
    expect(read).not.toHaveBeenCalled();
    expect(await d({ method: "door.asset", args: ["hero"] })).toBeNull();
    expect(await dispatch(base())({ method: "door.asset", args: ["hero"] })).toBeNull();
  });
});

describe("the doors that read a graphic", () => {
  it("reads the live map on the live door, and checks the answer", async () => {
    const ok = spy(webp());
    const got = await createRealDoor({ packageId: PKG, actions: [], fetchImpl: ok.fetchImpl }).asset?.("hero");
    expect(ok.urls).toEqual([`/api/studio/packages/${PKG}/assets/hero?view=live`]);
    expect(got?.mime).toBe("image/webp");
    expect(got?.bytes.byteLength).toBe(4);
    const door = (make: () => Response) => createRealDoor({ packageId: PKG, actions: [], fetchImpl: spy(make).fetchImpl });
    expect(await door(() => new Response("{}", { status: 404 })).asset?.("hero")).toBeNull();
    await expect(door(webp(4, "text/html")).asset?.("hero")).rejects.toMatchObject({ status: 502 });
    await expect(door(webp(MAX_ASSET_BYTES + 1)).asset?.("hero")).rejects.toMatchObject({ status: 413 });
    await expect(door(() => new Response("{}", { status: 500 })).asset?.("hero")).rejects.toMatchObject({ status: 500 });
  });

  it("reads the draft map on the preview doors, and sends nothing for a bad name or a sample package", async () => {
    const ok = spy(webp());
    const preview = createLivePreviewDoor({ base: makeSampleDoor(), packageId: PKG, actions: [], fetchImpl: ok.fetchImpl, onLive: () => undefined });
    await preview.asset?.("hero");
    await draftAsset(PKG, ok.fetchImpl)("hero");
    expect(ok.urls).toEqual(Array(2).fill(`/api/studio/packages/${PKG}/assets/hero?view=draft`));
    expect(await draftAsset(PKG, ok.fetchImpl)("../x")).toBeNull();
    expect(await draftAsset("sample", ok.fetchImpl)("hero")).toBeNull();
    expect(ok.urls).toHaveLength(2);
  });
});

describe("AppImage", () => {
  const draw = (props: Parameters<typeof AppImage>[0]) => renderToStaticMarkup(createElement(AppImage, props));

  it("draws the fallback that the screen gives before the bytes are there, or nothing", () => {
    const door = { ...makeSampleDoor(), asset: async () => null };
    expect(draw({ door, name: "hero", fallback: "No picture." })).toBe("No picture.");
    expect(draw({ door, name: "hero" })).toBe("");
  });
});

// Real WebP files of 33 by 17 pixels, written by Pillow: the three kinds of head.
describe("webpSize", () => {
  const bytes = (b64: string) => new Uint8Array(Buffer.from(b64, "base64"));
  const REAL = {
    "VP8 ": "UklGRkwAAABXRUJQVlA4IEAAAABQAwCdASohABEAPm02l0ikIyIhJWgAgA2JZwB2AABYzxq0AAD+8iJf/+xZy2BKD//7nA/7nA/7nA/isc2A0AAA",
    VP8L: "UklGRh4AAABXRUJQVlA4TBEAAAAvIAAEAAdQhSJXof+BiOh/AAA=",
    VP8X: "UklGRnAAAABXRUJQVlA4WAoAAAAQAAAAIAAAEAAAQUxQSAoAAAABB1DAiAhERP8DVlA4IEAAAABQAwCdASohABEAPm02l0ikIyIhJWgAgA2JZwB2AABYzxq0AAD+8iJf/+xZy2BKD//7nA/7nA/7nA/isc2A0AAA",
  };

  it("reads the size of each kind of head, and gives null for any other bytes", () => {
    for (const [kind, b64] of Object.entries(REAL)) {
      expect(String.fromCharCode(...bytes(b64).subarray(12, 16))).toBe(kind);
      expect(webpSize(bytes(b64)), kind).toEqual({ width: 33, height: 17 });
    }
    expect(webpSize(bytes(REAL.VP8L).subarray(0, 20))).toBeNull();
    expect(webpSize(new Uint8Array(64))).toBeNull();
  });
});
