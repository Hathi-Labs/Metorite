import { describe, expect, it } from "vitest";

import { readResult } from "./readResult";

describe("readResult (task 5554, round 3)", () => {
  const rows = [{ id: "s1", title: "Printer jam" }, { id: "s2", title: "VPN down" }];

  it("stays an array for map, spread and JSON", () => {
    const res = readResult(rows);
    expect(Array.isArray(res)).toBe(true);
    expect(res.map((r) => r.id)).toEqual(["s1", "s2"]);
    expect([...res]).toEqual(rows);
    expect(JSON.parse(JSON.stringify(res))).toEqual(rows);
    expect(Object.keys(res)).toEqual(["0", "1"]);
  });

  it("answers the shape of a write that a model writes for a read", () => {
    const res = readResult(rows) as unknown as { ok: boolean; rows: unknown; records: unknown; data: unknown; message: string };
    expect(res.ok).toBe(true);
    expect(res.rows).toBe(res);
    expect(res.records).toBe(res);
    expect(res.data).toBe(res);
    expect(res.message).toBe("");
  });

  it("does not change the rows it was given", () => {
    const given = [{ id: "s1" }];
    const res = readResult(given);
    expect(res).not.toBe(given);
    expect((given as unknown as { ok?: boolean }).ok).toBeUndefined();
  });
});
