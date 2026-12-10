/**
 * STU-LAND (task 5554), item 4 of the verifier: off the code-first fact the bridge gets the door with no `vet`, so an
 * unknown action takes main's path. Each door that holds a `vet` keeps every other member, also when it is frozen.
 * Mutation: return the door itself, or a Proxy that throws on a frozen `vet` -> red.
 */
import { describe, expect, it } from "vitest";

import { withoutVet } from "@/components/studio/CustomScreen";
import { createDoorKeeper } from "@/lib/studio/realDoor";
import { makeRefusingDoor } from "@/lib/studio/sampleRows";

const FIELDS = { visit: [{ key: "site", type: "text" as const, required: false }] };

describe("withoutVet", () => {
  it("hides the vet of the refusing sample door, and its read still answers rows", async () => {
    const door = makeRefusingDoor("p:draft", FIELDS as never, { codeFirst: true });
    expect(typeof door.vet).toBe("function");
    expect(door.vet?.("ticket_list")).toMatch(/^Unknown action/);
    const plain = withoutVet(door);
    expect(plain.vet).toBeUndefined();
    expect(plain.scope).toBe(door.scope);
    const rows = await plain.read({ action: "object:visit.list" });
    expect(Array.isArray(rows)).toBe(true);
  });

  it("hides the vet of the door of the keeper, and of a frozen door", () => {
    const keeper = createDoorKeeper();
    const real = keeper("11111111-1111-4111-8111-111111111111", [{ id: "find", uses: "object:visit.list" }] as never);
    expect(typeof real.vet).toBe("function");
    expect(withoutVet(real).vet).toBeUndefined();
    expect(withoutVet(real).read).toBe(real.read);
    const frozen = Object.freeze({ ...makeRefusingDoor("p:frozen", FIELDS as never, { codeFirst: true }) });
    expect(() => withoutVet(frozen).vet).not.toThrow();
    expect(withoutVet(frozen).vet).toBeUndefined();
  });

  it("gives back a door with no vet as it is", () => {
    const door = { scope: "x", read: async () => [], run: async () => ({ ok: true }) } as never;
    expect(withoutVet(door)).toBe(door);
  });
});
