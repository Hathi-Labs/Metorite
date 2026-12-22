/**
 * MIQ-5a (task 5690): `mapEmail` writes no `related` key when the server sends
 * none. The store spreads a server copy over a list row, so `related: undefined`
 * would erase the row's `related: true` after an open, a star or a label
 * (review of 9c9f82cf0c, P1).
 */
import { describe, expect, it } from "vitest";

import { mapEmail } from "./api";
import { moreToLoad } from "./relatedHits";
import type { Email } from "./types";

const raw = { id: "e1", account_id: "box-a", subject: "s" };

describe("MIQ-5a: mapEmail and the related mark", () => {
  it("has no related key when the server sends none", () => {
    expect("related" in mapEmail(raw)).toBe(false);
    expect("related" in mapEmail({ ...raw, related: false })).toBe(false);
  });

  it("keeps related: true when the server sends it", () => {
    expect(mapEmail({ ...raw, related: true }).related).toBe(true);
  });

  it("a server copy spread over a related row keeps the mark and the paging", () => {
    const listRow = { ...mapEmail({ ...raw, related: true }) } as Email;
    // The open, star and label paths spread a copy that carries no `related`.
    const merged = { ...listRow, ...mapEmail(raw) } as Email;
    expect(merged.related).toBe(true);
    // T = 102, 10 related rows and 100 keyword rows loaded: hit 101 still loads.
    const rows = [
      ...Array.from({ length: 100 }, (_, i) => ({ id: `k${i}` }) as Email),
      ...Array.from({ length: 10 }, (_, i) => ({ id: `r${i}`, related: true }) as Email),
    ];
    expect(moreToLoad(rows, 102)).toBe(true);
  });
});
