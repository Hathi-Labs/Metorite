import { expect, it, vi } from "vitest";

// CRX 2a (task 6055): a PATCH answers with no touch. The "Came from" line of
// the card must stay after a save. Remove `keepTouch` from the store -> red.

vi.mock("./api", () => ({
  CrmError: class CrmError extends Error {},
  getRecord: vi.fn(async () => ({ id: "a", name: "A", touch: { came_from: "Contact us form" } })),
  getTimeline: vi.fn(async () => ({ entries: [] })),
  listDealContacts: vi.fn(async () => ({ rows: [] })),
  listRecords: vi.fn(async () => ({ rows: [], total: 0 })),
  patchRecord: vi.fn(async () => ({ id: "a", name: "B" })),
}));

import { useCrmStore } from "./store";

it("a save keeps the touch of the record on screen", async () => {
  await useCrmStore.getState().loadRecord("leads", "a");
  await useCrmStore.getState().patchRecord("leads", "a", { name: "B" });
  expect(useCrmStore.getState().record).toEqual({
    id: "a",
    name: "B",
    touch: { came_from: "Contact us form" },
  });
});
