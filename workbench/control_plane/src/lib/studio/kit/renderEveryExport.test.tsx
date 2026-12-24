/**
 * Fence (STU-CF-R1, task 5554, K1): every export of `@cc/ui/blocks` draws with sensible props.
 *
 * The environment has no DOM, so a case draws to markup with `react-dom/server`. The real frame draws
 * the same table in `e2e/studio-kit-every-export.spec.ts`. A new export with no case fails here, and
 * so does a case for a name that the entry does not export.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import * as blocks from "@cc/ui/blocks";
import { ToastProvider } from "@/components/ui/Toast";

import { KIT_RENDER_CASES, KIT_SHAPE_CASES } from "./renderCases";

const NAMES = Object.keys(blocks).sort();

describe("every export of the kit draws", () => {
  it("has one render case for each export, and no case for a name that is gone", () => {
    expect(Object.keys(KIT_RENDER_CASES).sort()).toEqual(NAMES);
  });

  it.each(NAMES)("%s draws with its sample props and throws nothing", (name) => {
    const html = renderToStaticMarkup(<ToastProvider>{KIT_RENDER_CASES[name]()}</ToastProvider>);
    expect(typeof html).toBe("string");
  });

  it.each(Object.keys(KIT_SHAPE_CASES))("shape: %s", (name) => {
    expect(typeof renderToStaticMarkup(<ToastProvider>{KIT_SHAPE_CASES[name]()}</ToastProvider>)).toBe("string");
  });
});
