/**
 * Task 5646. The panel itself follows the assistant: it stops where a dock
 * beside the page starts, and it hides under the full view.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ open: false, mode: "dock" as "dock" | "full", width: 400, mobile: false }));

vi.mock("@/lib/shell/assistant", async (original) => ({
  ...(await original<typeof import("@/lib/shell/assistant")>()),
  useAssistant: () => state,
}));
vi.mock("@/components/ViewModeProvider", async (original) => ({
  ...(await original<typeof import("@/components/ViewModeProvider")>()),
  useViewMode: () => ({ isMobile: state.mobile }),
}));

import { StandInsPanel } from "./StandInsPanel";

/** The opening tag of the panel, rendered over the page at 1440 px. */
function panelTag(): string {
  const html = renderToStaticMarkup(
    createElement(StandInsPanel, {
      page: { mine: [], for_others: [] },
      error: null,
      via: "settings",
      docked: false,
      asks: 0,
      onReload: () => {},
      onClose: () => {},
    }),
  );
  return html.match(/<[a-z]+[^>]*data-stand-ins-panel[^>]*>/)![0];
}

const classes = (tag: string) => tag.match(/class="([^"]*)"/)![1].split(/\s+/);

describe("StandInsPanel beside the assistant", () => {
  beforeEach(() => Object.assign(state, { open: false, mode: "dock", mobile: false }));

  it("takes the whole width with no assistant", () => {
    expect(panelTag()).not.toContain("style=");
    expect(classes(panelTag())).toContain("flex");
  });

  it("stops where a dock beside the page starts", () => {
    state.open = true;
    expect(panelTag()).toContain('style="right:400px;max-width:calc(100vw - 400px)"');
  });

  it("hides under the full view", () => {
    Object.assign(state, { open: true, mode: "full" });
    expect(classes(panelTag())).toContain("hidden");
    expect(classes(panelTag())).not.toContain("flex");
  });

  it("stays as it is on a phone, where the sheet covers it", () => {
    Object.assign(state, { open: true, mode: "full", mobile: true });
    expect(classes(panelTag())).toContain("flex");
  });
});
