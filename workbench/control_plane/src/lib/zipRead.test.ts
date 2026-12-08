/**
 * The one zip reader (STORE-2, task 5573). The two passes, with the limits
 * that each caller passes. Knowledge's own words stay in
 * `app/knowledge/lib/importExport/zip.test.ts`.
 */
import { describe, expect, it } from "vitest";

import { ZipTooManyEntries, ZipUnreadable, listZipEntries, streamZipEntries, zipEntryPath } from "./zipRead";

async function zipOf(files: Record<string, string>): Promise<Uint8Array> {
  const { zipSync, strToU8 } = await import("fflate");
  const tree: Record<string, Uint8Array> = {};
  for (const [name, text] of Object.entries(files)) tree[name] = strToU8(text);
  return zipSync(tree);
}

describe("listZipEntries", () => {
  it("lists the names and the declared sizes, and inflates none", async () => {
    expect(await listZipEntries(await zipOf({ "a.md": "abc", "b/c.md": "de" }), 10)).toEqual([
      { name: "a.md", size: 3 },
      { name: "b/c.md", size: 2 },
    ]);
  });
  it("stops at the first entry over the caller's limit", async () => {
    await expect(listZipEntries(await zipOf({ a: "1", b: "2", c: "3" }), 2)).rejects.toBeInstanceOf(ZipTooManyEntries);
  });
  it("refuses bytes that are not a zip", async () => {
    await expect(listZipEntries(new Uint8Array([1, 2, 3]), 10)).rejects.toBeInstanceOf(ZipUnreadable);
  });
});

describe("streamZipEntries", () => {
  it("reads the wanted entries only, at the caller's limits", async () => {
    const zip = await zipOf({ "a.md": "abc", "b.md": "de" });
    const declared = new Map([["a.md", 3], ["b.md", 2]]);
    const out = await streamZipEntries(zip, new Set(["a.md"]), declared, { maxFileBytes: 10, maxTotalBytes: 10 });
    expect(out.entries.map((e) => [e.name, new TextDecoder().decode(e.bytes)])).toEqual([["a.md", "abc"]]);
    expect(out.over).toBeNull();
    const small = await streamZipEntries(zip, new Set(["a.md", "b.md"]), declared, { maxFileBytes: 10, maxTotalBytes: 4 });
    expect(small.over).toBe("b.md");
  });
  it("returns an entry whose declared size is not its real size, and keeps it out", async () => {
    const zip = await zipOf({ "a.md": "abc" });
    const out = await streamZipEntries(zip, new Set(["a.md"]), new Map([["a.md", 1]]), { maxFileBytes: 10, maxTotalBytes: 10 });
    expect(out.entries).toEqual([]);
    expect(out.lied).toEqual([{ name: "a.md", declared: 1, real: 3 }]);
  });
});

describe("zipEntryPath", () => {
  it("cleans a path, and refuses one that is not safe", () => {
    expect(zipEntryPath("./a\\b.md")).toEqual({ path: "a/b.md" });
    expect(zipEntryPath("dir/")).toEqual({ path: "dir/" });
    expect(zipEntryPath("/etc/x")).toEqual({ unsafe: "absolute" });
    expect(zipEntryPath("C:x")).toEqual({ unsafe: "absolute" });
    expect(zipEntryPath("a/../b")).toEqual({ unsafe: "leaves" });
    expect(zipEntryPath("a\0b")).toEqual({ unsafe: "nul" });
  });
});
