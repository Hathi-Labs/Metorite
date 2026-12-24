// The mock door of the outside kit (ONE-6, task 5278).
//
// Mutations, each turns a case red:
//   - return the stored rows, not copies -> "a change to a read row changes no sample".
//   - accept any action in `read` -> "reads only the grammar of the real door".
//   - share one store between two doors -> "each door keeps its own rows".
//   - normalise a write with no codeFirst -> "off the code-first fact, refuses a flat write" (PR 4172 P1-2).
//   - drop writeBody -> "on the code-first fact, takes a flat write".
//   - drop datetimeRefusal -> "refuses a date and time with no seconds or offset" (PR 4172 re-review P2-B).
//   - put `cc.maps` on each mock -> "holds cc.maps only for an org with maps on" (MAPS-4, task 6252).
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { CREDIT_REASON } from "@/app/build/apps/lib/ccBridge";
import { PLACE_WORDS } from "@/lib/maps/place";
import { MAP_REQUEST_REASON } from "@/lib/maps/requests";
import { ROUTE_WORDS, straightRoute } from "@/lib/maps/route";
import { PREVIEW_KEPT, SAMPLE_REFUSAL } from "../sampleRows";
import type { MapLane } from "../kit/maps";
import { MOCK_CREDIT_REASON } from "./mapMock";
import { createMockDoor, installMockDoor, MOCK_KEPT, MOCK_REFUSAL, type MockRow } from "./mockDoor";

const VISITS: MockRow[] = [
  { id: "v1", title: "Install the press", status: "Planned" },
  { id: "v2", title: "Calibrate the line", status: "Closed" },
];

describe("the mock door", () => {
  it("lists and gets rows of an object", async () => {
    const door = createMockDoor({ visit: VISITS });
    expect(await door.read({ action: "object:visit.list" })).toEqual(VISITS);
    expect(await door.read({ action: "object:visit.get", args: { id: "v2" } })).toEqual([VISITS[1]]);
    expect(await door.read({ action: "object:customer.list" })).toEqual([]);
  });

  it("reads only the grammar of the real door", async () => {
    const door = createMockDoor({ visit: VISITS });
    for (const action of ["visit.list", "object:Visit.list", "object:visit.list;drop", "", "https://x.test"]) {
      expect(await door.read({ action })).toEqual([]);
    }
  });

  it("a change to a read row changes no sample", async () => {
    const door = createMockDoor({ visit: VISITS });
    const [row] = await door.read({ action: "object:visit.list" });
    row.title = "Changed";
    expect((await door.read({ action: "object:visit.list" }))[0].title).toBe("Install the press");
    expect(VISITS[0].title).toBe("Install the press");
  });

  it("creates, updates and deletes in memory, with the args of the real door", async () => {
    const door = createMockDoor({ visit: VISITS });
    expect(await door.run("object:visit.create", { data: { title: "New" } })).toEqual({ ok: true, message: MOCK_KEPT });
    expect(await door.run("object:visit.update", { id: "v1", data: { status: "Closed", title: null } })).toEqual({
      ok: true, message: MOCK_KEPT,
    });
    expect(await door.read({ action: "object:visit.get", args: { id: "v1" } })).toEqual([{ id: "v1", status: "Closed" }]);
    expect((await door.run("object:visit.delete", { id: "v2" })).ok).toBe(true);
    const rows = await door.read({ action: "object:visit.list" });
    expect(rows).toEqual([{ id: "v1", status: "Closed" }, { id: "s3", title: "New" }]);
  });

  it("off the code-first fact, refuses a flat write as the door of main does, and a gone record and an unknown action", async () => {
    for (const door of [createMockDoor({ visit: VISITS }), createMockDoor({ visit: VISITS }, { codeFirst: false })]) {
      expect((await door.run("object:visit.create", { title: "Flat" })).ok).toBe(false);
      expect((await door.run("object:visit.update", { id: "v1", status: "Closed" })).ok).toBe(false);
      expect((await door.read({ action: "object:visit.get", args: { id: "v1" } }))[0]).toMatchObject({ status: "Planned" });
    }
    const door = createMockDoor({ visit: VISITS });
    expect(await door.run("object:visit.update", { id: "nope", data: {} })).toEqual({ ok: false, message: "That record is gone." });
    expect(await door.run("object:visit.delete", { id: "nope" })).toEqual({ ok: false, message: "That record is gone." });
    expect(await door.run("object:customer.create", { data: {} })).toEqual({ ok: false, message: MOCK_REFUSAL });
    expect(await door.run("fetch", {})).toEqual({ ok: false, message: MOCK_REFUSAL });
  });

  it("on the code-first fact, takes a flat write as the real door does (STU-CF-R3)", async () => {
    const door = createMockDoor({ visit: VISITS }, { codeFirst: true });
    expect((await door.run("object:visit.create", { title: "Flat" })).ok).toBe(true);
    expect((await door.run("object:visit.update", { id: "v1", status: "Closed" })).ok).toBe(true);
    expect((await door.read({ action: "object:visit.get", args: { id: "v1" } }))[0]).toMatchObject({ status: "Closed" });
    expect(await door.run("object:visit.update", { id: "nope", data: {} })).toEqual({ ok: false, message: "That record is gone." });
    expect(await door.run("object:customer.create", { data: {} })).toEqual({ ok: false, message: MOCK_REFUSAL });
  });

  it("refuses a date and time with no seconds or offset, as the store does (PR 4172 P2-B)", async () => {
    const door = createMockDoor({ visit: VISITS });
    const local = "2026-12-10T14:30"; // the value of <input type="datetime-local">
    const words = "Field `when` takes a date and time with an offset, as 1999-12-31T23:59:00+05:30.";
    expect(await door.run("object:visit.create", { data: { title: "x", when: local } })).toEqual({ ok: false, message: words });
    expect(await door.run("object:visit.update", { id: "v1", data: { when: `${local}:00` } })).toEqual({ ok: false, message: words });
    expect((await door.run("object:visit.create", { data: { when: new Date(local).toISOString() } })).ok).toBe(true);
    // A text that only starts with a date stays a text.
    expect((await door.run("object:visit.create", { data: { title: "2026-12-10T14:30 kickoff" } })).ok).toBe(true);
  });

  it("never refuses a date and time that the store takes (studio_field_cases.json)", async () => {
    const root = resolve(__dirname, "../../../../../..");
    const golden = JSON.parse(readFileSync(join(root, "packages/acb_common/acb_common/studio_field_cases.json"), "utf-8")) as {
      values: { id: string; field: { type: string }; value: unknown; ok: boolean }[];
    };
    const cases = golden.values.filter((c) => c.field.type === "datetime" && typeof c.value === "string");
    expect(cases.length).toBeGreaterThan(10);
    for (const c of cases) {
      const res = await createMockDoor({ visit: [] }).run("object:visit.create", { data: { when: c.value } });
      if (c.ok) expect(res.ok, c.id).toBe(true);
      if (!res.ok) expect(c.ok, c.id).toBe(false);
    }
  });

  it("speaks the words of the sample door of the preview", () => {
    expect(MOCK_KEPT).toBe(PREVIEW_KEPT);
    expect(MOCK_REFUSAL).toBe(SAMPLE_REFUSAL);
  });

  it("each door keeps its own rows", async () => {
    const one = createMockDoor({ visit: VISITS });
    const two = createMockDoor({ visit: VISITS });
    expect((await one.run("object:visit.delete", { id: "v1" })).ok).toBe(true);
    expect(await two.read({ action: "object:visit.list" })).toHaveLength(2);
  });

  it("installs itself on window.cc, with the kit.json of the kit as the options", async () => {
    const target: { cc?: unknown } = {};
    const door = installMockDoor({ visit: VISITS }, target);
    expect(target.cc).toEqual({ door });
    const kit = { $comment: "The contract of the organization.", codeFirst: true };
    const onDoor = installMockDoor({ visit: VISITS }, target, kit);
    expect((await onDoor.run("object:visit.create", { title: "Flat" })).ok).toBe(true);
    expect((await door.run("object:visit.create", { title: "Flat" })).ok).toBe(false);
    // The call that the kit documents: globalThis as the target, kit.json as the options.
    const onGlobal = installMockDoor({ visit: VISITS }, globalThis, kit);
    try {
      expect((globalThis as { cc?: unknown }).cc).toEqual({ door: onGlobal });
    } finally {
      delete (globalThis as { cc?: unknown }).cc;
    }
  });

  it("holds cc.maps only for an org with maps on, and route only with the routes on (MAPS-4)", () => {
    const keys = (kit: object) => {
      const target: { cc?: { maps?: object } } = {};
      installMockDoor({ visit: VISITS }, target, kit);
      return target.cc?.maps ? Object.keys(target.cc.maps) : null;
    };
    expect(keys({ codeFirst: true, maps: true, mapsRoute: true })).toEqual(["tile", "openCredit", "route"]);
    expect(keys({ codeFirst: true, maps: true })).toEqual(["tile", "openCredit"]);
    // MAPS-3b (task 6452): `place` needs the maps, and not the routes.
    expect(keys({ codeFirst: true, maps: true, mapsPlace: true })).toEqual(["tile", "openCredit", "place"]);
    expect(keys({ codeFirst: true, mapsPlace: true })).toBeNull();
    for (const off of [{ codeFirst: true }, { maps: true, mapsRoute: true }, { codeFirst: true, mapsRoute: true }, { codeFirst: true, maps: "yes" }]) {
      expect(keys(off), JSON.stringify(off)).toBeNull();
    }
  });

  it("answers a blank tile and the sample route of the preview, with the refusals of the real lane (MAPS-4)", async () => {
    const target: { cc?: { maps: MapLane } } = {};
    installMockDoor({}, target, { codeFirst: true, maps: true, mapsRoute: true });
    const maps = target.cc!.maps;
    const tile = await maps.tile({ kind: "tile", z: 6, x: 45, y: 28 });
    expect(tile.status).toBe(200);
    expect(tile.bytes?.byteLength).toBe(0);
    expect(await maps.tile({ kind: "boundary", name: "countries" })).toEqual({ status: 204 });
    await expect(maps.tile({ kind: "tile", z: 40, x: 0, y: 0 })).rejects.toMatchObject({ code: "door_refused", reason: MAP_REQUEST_REASON });
    expect(MOCK_CREDIT_REASON).toBe(CREDIT_REASON);
    await expect(maps.openCredit("https://x.test")).rejects.toMatchObject({ code: "door_refused", reason: CREDIT_REASON });
    await maps.openCredit("Protomaps");
    const points = [{ lat: 12.97, lng: 77.59 }, { lat: 13.08, lng: 80.27 }];
    const got = await maps.route!({ points });
    expect(got).toEqual({ ...straightRoute({ points, profile: "car" }), at: got.at });
    expect(got.provider).toBe("sample");
    await expect(maps.route!({ points: points.slice(1) })).rejects.toMatchObject({ code: "door_refused", reason: ROUTE_WORDS.bad });
  });

  it("answers one marked sample place with no network, and refuses a bad text as the real lane does (MAPS-3b)", async () => {
    const fetched = vi.fn();
    vi.stubGlobal("fetch", fetched);
    const target: { cc?: { maps: MapLane } } = {};
    installMockDoor({}, target, { codeFirst: true, maps: true, mapsPlace: true });
    const got = await target.cc!.maps.place!({ q: "Pune" });
    expect(got.matches.map((m) => m.provider)).toEqual(["sample"]);
    await expect(target.cc!.maps.place!({ q: " " })).rejects.toMatchObject({ code: "door_refused", reason: PLACE_WORDS.bad });
    expect(fetched).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("imports only ./writeBody and ./mapMock, which the kit ships beside it", async () => {
    const { readFileSync } = await import("node:fs");
    const src = readFileSync(new URL("./mockDoor.ts", import.meta.url), "utf-8");
    expect(src.match(/^import .*$/gm)).toEqual([
      'import { createMockMaps } from "./mapMock";', 'import { writeBody } from "./writeBody";',
    ]);
    // The kit ships `mapMock.ts` as one file with the map rules inside, so it imports nothing and sends nothing.
    const kitMaps = readFileSync(resolve(__dirname, "../../../../../../packages/acb_playbook/acb_playbook/studio_kit/mock/mapMock.ts"), "utf-8");
    expect(kitMaps).not.toMatch(/^import |\bfetch\(|XMLHttpRequest|WebSocket/m);
    const body = readFileSync(new URL("./writeBody.ts", import.meta.url), "utf-8");
    expect(body).not.toMatch(/^import /m);
    expect(src).not.toMatch(/\bfetch\(/);
  });
});
