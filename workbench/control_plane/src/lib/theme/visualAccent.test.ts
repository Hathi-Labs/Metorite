/**
 * Task 5611. The accent context of the visual rig writes what the app writes.
 * The rig set only `--primary`, so its violet capture changed nothing.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { accentProperties } from "../../../e2e/visual/harness";
import { useAppearanceStore } from "./store";

describe("the accent context of the visual rig", () => {
  afterEach(() => vi.unstubAllGlobals());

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
