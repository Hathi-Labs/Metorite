/**
 * Task 5535: an answered question card folds and stays at its place in time.
 * It never stays under a newer card or a newer message. Rule: `lib/cardSlots.ts`.
 */
import { describe, expect, it } from "vitest";

import { cardSlot, newestShown } from "@/lib/cardSlots";

describe("cardSlot (task 5535)", () => {
  it("no card has no slot", () => {
    expect(cardSlot(null, ["m1"])).toBeUndefined();
    expect(cardSlot(undefined, ["m1"])).toBeUndefined();
  });

  it("a card that waits draws after the newest message, or at the tail before any", () => {
    expect(cardSlot({ waits: true }, ["m1", "m2"])).toBe("m2");
    expect(cardSlot({ waits: true }, [])).toBeNull();
    expect(newestShown([])).toBeNull();
  });

  it("answered, then a newer message: the card stays under the message it was answered under", () => {
    const ids = ["u1", "a1"];
    // It waits under a1. The member answers under a1, so it keeps its slot:
    // no move and no remount at the click.
    const waiting = cardSlot({ waits: true }, ids);
    const answered = cardSlot({ waits: false, at: "a1" }, ids);
    expect(answered).toBe(waiting);
    // The run goes on in a new message, with a draft card that waits.
    const later = [...ids, "a2"];
    expect(cardSlot({ waits: false, at: "a1" }, later)).toBe("a1");
    expect(cardSlot({ waits: true }, later)).toBe("a2");
  });

  it("an answered card whose message is not shown draws after the newest one", () => {
    expect(cardSlot({ waits: false, at: "gone" }, ["m1", "m2"])).toBe("m2");
    expect(cardSlot({ waits: false }, ["m1", "m2"])).toBe("m2");
    expect(cardSlot({ waits: false, at: "gone" }, [])).toBeNull();
  });
});
