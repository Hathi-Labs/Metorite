/**
 * Task 5611. The accent context of the visual rig writes what the app writes.
 * The rig set only `--primary`, so its violet capture changed nothing.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { accentProperties, CONTEXTS } from "../../../e2e/visual/harness";
import { useAppearanceStore } from "./store";

describe("the accent context of the visual rig", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("the violet context sets and clears those properties", async () => {
    const written: Record<string, string> = {};
    vi.stubGlobal("document", {
      documentElement: {
        style: {
          setProperty: (name: string, value: string) => {
            written[name] = value;
          },
          removeProperty: (name: string) => {
            delete written[name];
          },
        },
      },
    });
    const page = { evaluate: async (fn: (arg: unknown) => void, arg: unknown) => fn(arg) };
    const context = CONTEXTS.find((c) => c.name === "accent-violet-1440")!;
    await context.apply!(page as never);
    expect(written).toEqual(accentProperties("#9333ea"));
    await context.undo!(page as never);
    expect(written).toEqual({});
  });

  for (const accent of ["#9333ea", "#fde047"]) {
    it(`writes the same properties as the store for ${accent}`, () => {
      const written: Record<string, string> = {};
      vi.stubGlobal("document", {
        documentElement: {
          style: {
            setProperty: (name: string, value: string) => {
              written[name] = value;
            },
            removeProperty: (name: string) => {
              delete written[name];
            },
          },
        },
      });
      useAppearanceStore.getState().setAccent(accent, "server");
      delete written["--ui-scale"];
      expect(accentProperties(accent)).toEqual(written);
    });
  }
});
