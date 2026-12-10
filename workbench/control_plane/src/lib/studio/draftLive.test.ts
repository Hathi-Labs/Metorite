/**
 * The Draft / Live switch of the Studio IDE (STU-RUN-2, task 6019). The pure half.
 *
 * Mutation 1: let `shownView` return the pick with no version. "with nothing published" turns red.
 * Mutation 2: let `draftDiffers` answer true for a side that is not known. "says nothing while" turns red.
 * Mutation 3: drop the check of `live` in `getLivePackage`. "an answer that holds the draft" turns red.
 */
import { describe, expect, it } from "vitest";

import { NOT_LIVE_YET, appViewTabs, draftDiffers, draftHashes, getVersionHashes, liveViewLine, readVersionHashes, pickFor, shownView, switchedQuery } from "./draftLive";
import { PackageReadError, getLivePackage } from "./realDoor";
import { TEST_LINE } from "./sampleRows";

const PKG = "11111111-2222-3333-4444-555555555555";
const reply = (body: unknown, status = 200, seen: string[] = []) => (async (url: string) => {
  seen.push(url);
  return new Response(JSON.stringify(body), { status });
}) as unknown as typeof fetch;

describe("the switch", () => {
  it("with nothing published, Live is off, says so, and Draft shows whatever the pick is", () => {
    expect(appViewTabs(null)).toEqual([
      expect.objectContaining({ id: "draft", label: "Draft" }),
      expect.objectContaining({ id: "live", label: "Live", note: NOT_LIVE_YET, disabled: true }),
    ]);
    expect(shownView("live", null)).toBe("draft");
  });

  it("names the version, and Draft comes first", () => {
    const tabs = appViewTabs(3);
    expect(tabs.map((t) => t.label)).toEqual(["Draft", "Live v3"]);
    expect(tabs.some((t) => t.disabled)).toBe(false);
    expect(shownView("live", 3)).toBe("live");
    expect(shownView("draft", 3)).toBe("draft");
  });

  it("has two lines that nobody can mistake", () => {
    expect(TEST_LINE).toBe("Draft · test data. Try anything, nothing is saved.");
    expect(liveViewLine(1)).toBe("Live v1 · real data. What you do here is saved.");
  });
});

describe("the draft against the live version", () => {
  const same = { manifest: "m", files: "f" };
  it("differs by the manifest or by the files, and is the same when both are", () => {
    expect(draftDiffers(same, same)).toBe(false);
    expect(draftDiffers({ ...same, manifest: "m2" }, same)).toBe(true);
    expect(draftDiffers({ ...same, files: "f2" }, same)).toBe(true);
    expect(draftDiffers({ manifest: "m", files: null }, { manifest: "m", files: null })).toBe(false);
    expect(draftDiffers({ manifest: "m", files: null }, same)).toBe(true);
  });

  it("says nothing while one side is not known", () => {
    expect(draftDiffers(same, null)).toBeNull();
    expect(draftDiffers({ ...same, manifest: null }, same)).toBeNull();
    expect(draftDiffers(same, { manifest: undefined, files: "f" })).toBeNull();
    expect(draftDiffers({ ...same, files: undefined }, same)).toBeNull();
    expect(draftDiffers(same, { manifest: "m", files: undefined })).toBeNull();
    // A manifest that differs is enough.
    expect(draftDiffers({ manifest: "m2", files: undefined }, same)).toBe(true);
  });

  it("does not know the files that the page did not read", () => {
    expect(draftHashes("m", false, null).files).toBeUndefined();
    expect(draftHashes("m", true, null).files).toBeUndefined();
    expect(draftHashes("m", true, { sha: null }).files).toBeNull();
    expect(draftHashes("m", true, { sha: "f" })).toEqual(same);
  });

  it("reads the two hashes of a version, and an older gateway gives no files hash", async () => {
    const seen: string[] = [];
    const got = await getVersionHashes(PKG, 2, reply({ version: { version: 2 }, manifest_hash: "m", files_sha256: "f" }, 200, seen));
    expect(seen).toEqual([`/api/studio/packages/${PKG}/versions/2`]);
    expect(got).toEqual(same);
    expect(readVersionHashes({ manifest_hash: "m", files_sha256: null })).toEqual({ manifest: "m", files: null });
    expect(readVersionHashes({ manifest_hash: "m" })).toEqual({ manifest: "m", files: undefined });
    await expect(getVersionHashes(PKG, 2, reply({}, 500))).rejects.toThrow();
  });
});

describe("the query after a change of the switch", () => {
  it("drops the record, the filters and the tab of the other view, and keeps the app and its page", () => {
    const q = new URLSearchParams(switchedQuery("pkg=p&object=visit&page=home&rec=s1&ro=visit&tab=mine&q=abc&f.status=open&sort=-site"));
    expect(Object.fromEntries(q)).toEqual({ pkg: "p", object: "visit", page: "home" });
    expect(switchedQuery("pkg=p")).toBe("pkg=p");
  });
});

describe("getLivePackage", () => {
  const manifest = { id: "v", actions: [{ id: "list", uses: "object:visit.list" }], objects: [{ name: "visit" }] };

  it("asks for the live app and names no version", async () => {
    const seen: string[] = [];
    const got = await getLivePackage(PKG, reply({
      package: { id: PKG, name: "Visits", access: "owner", live: true, version: 2, live_version: 2, status: "live", manifest, manifest_hash: "a".repeat(64) }, objects: [],
    }, 200, seen));
    expect(seen).toEqual([`/api/studio/packages/${PKG}?live=1`]);
    expect(got).toMatchObject({ access: "owner", live: true, liveVersion: 2 });
    expect(got.actions.map((a) => a.id)).toEqual(["list"]);
    // It holds no part of the draft.
    expect(got.draftHash).toBeUndefined();
    expect(got.manifest).toBeUndefined();
    expect(got.draft).toBeUndefined();
  });

  it("an answer that holds the draft of a published app is a failed read, and never the live app", async () => {
    const draft = { package: { id: PKG, name: "Visits", live_version: 2, status: "live", manifest, manifest_hash: "a".repeat(64) }, objects: [] };
    await expect(getLivePackage(PKG, reply(draft))).rejects.toBeInstanceOf(PackageReadError);
  });

  it("an app that was never published is a draft, and a viewer reads the installed version", async () => {
    const never = await getLivePackage(PKG, reply({ package: { id: PKG, name: "Visits", live_version: null, status: "draft", manifest }, objects: [] }));
    expect(never).toMatchObject({ access: "owner", draft: true });
    expect(never.live).toBeUndefined();
    const viewer = await getLivePackage(PKG, reply({ package: { id: PKG, name: "Visits", access: "viewer", version: 1, manifest }, objects: [] }));
    expect(viewer).toMatchObject({ access: "viewer", liveVersion: 1 });
    expect(viewer.live).toBeUndefined();
  });
});

describe("the pick of the switch", () => {
  it("holds for the app that it was made in, and another app starts on Draft", () => {
    const held = { pkg: "a", view: "live" as const };
    // The same object, so the shell sets no state on each draw.
    expect(pickFor(held, "a")).toBe(held);
    expect(pickFor(held, "b")).toEqual({ pkg: "b", view: "draft" });
    // App b has nothing published now, and then it publishes version 1. It stays on Draft.
    expect(shownView(pickFor(held, "b").view, null)).toBe("draft");
    expect(shownView(pickFor(held, "b").view, 1)).toBe("draft");
  });
});
