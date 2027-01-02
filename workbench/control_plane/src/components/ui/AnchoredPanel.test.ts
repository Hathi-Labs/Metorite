/**
 * `AnchoredPanel`'s placement (S6g repair round). The `align` prop is additive:
 * the default must still hang the panel from the anchor's LEFT edge, as every
 * caller before S6g expects.
 */
import { readFileSync, readdirSync } from "node:fs";
import { resolve, sep } from "node:path";

import { describe, expect, it } from "vitest";

import { panelBox, panelFit, panelStyle } from "./AnchoredPanel";

const rect = { left: 100, right: 180, top: 40, bottom: 70, width: 80 };
const viewport = { width: 1440, height: 900 };

describe("panelBox / panelStyle", () => {
  it("the default align gives left = box.left, and no right", () => {
    const box = panelBox(rect, viewport, 256);
    expect(box.left).toBe(100);
    const style = panelStyle(box, "start", 256);
    expect(style.left).toBe(box.left);
    expect(style).not.toHaveProperty("right");
    expect(style).toMatchObject({ top: 72, minWidth: 80, maxHeight: 256 });
  });

  it("align end hangs from the right edge, measured from the window", () => {
    const box = panelBox(rect, viewport, 256);
    const style = panelStyle(box, "end", 256);
    expect(style.right).toBe(1440 - 180);
    expect(style).not.toHaveProperty("left");
  });

  it("flips above when there is no room below, and never off the top", () => {
    const low = { ...rect, top: 800, bottom: 830 };
    expect(panelBox(low, viewport, 256).top).toBe(800 - 256 - 2);
    const tall = panelBox({ ...rect, top: 100, bottom: 130 }, { width: 1440, height: 200 }, 256);
    // No room below and more above: it flips, clamped to 8px from the top.
    expect(tall.top).toBe(8);
  });

  // A short window (fix round 1, 2026-10-10). At 1280x420 the More actions
  // menu ran to y611, because the panel kept its full max height.
  it("keeps the panel inside a short window, below and above", () => {
    const short = { width: 1280, height: 420 };
    const below = panelBox({ ...rect, top: 100, bottom: 130 }, short, 480);
    // 420 - 130 - 2 - 8 = 280 below, and 100 above: it opens below.
    expect(below.top).toBe(132);
    expect(panelStyle(below, "start", 480).maxHeight).toBe(280);
    expect(below.top + below.height).toBeLessThanOrEqual(420 - 8);
    const above = panelBox({ ...rect, top: 300, bottom: 330 }, short, 480);
    // 80 below and 300 above: it flips, and fits the 290px above.
    expect(panelStyle(above, "start", 480).maxHeight).toBe(290);
    expect(above.top).toBe(8);
  });

  // Metorite #412 (2026-10-25). The CANCELLED ⓘ at the bottom of the
  // Statuses dialog opened its 120px tip at the TOP of the dialog: a flipped
  // panel took its `top` from the most it MAY be (`InfoTip`'s 480), not its
  // real height. A flipped panel now hangs from its bottom edge, 2px above
  // the anchor, whatever its height turns out to be.
  it("a flipped panel hangs from its bottom edge, right on the anchor", () => {
    const icon = { ...rect, top: 790, bottom: 806 };
    for (const maxHeight of [120, 480]) {
      const box = panelBox(icon, viewport, maxHeight);
      expect(box.bottom).toBe(900 - 790 + 2);
      const style = panelStyle(box, "start", maxHeight);
      expect(style.bottom).toBe(900 - 790 + 2);
      expect(style).not.toHaveProperty("top");
      expect(style.maxHeight).toBe(maxHeight);
    }
  });

  it("a panel that opens below has no bottom", () => {
    const box = panelBox(rect, viewport, 256);
    expect(box.bottom).toBeNull();
    expect(panelStyle(box, "start", 256)).not.toHaveProperty("bottom");
  });

  // MOB-9 (task 2002): the phone's bottom bar paints above every panel. The
  // room below an anchor ends at the bar's top edge, not at the window's foot.
  describe("with the phone's bottom bar", () => {
    const phone = { width: 390, height: 844 };
    const barTop = 844 - 56;

    it("measures the room below against the bar's top edge", () => {
      const anchor = { ...rect, top: 600, bottom: 630 };
      const bare = panelBox(anchor, phone, 480);
      const clear = panelBox(anchor, { ...phone, floor: barTop }, 480);
      // Without the bar: 844 - 630 - 10 = 204 below, and 600 above. It flips.
      // With the bar: 788 - 630 - 10 = 148 below, and it flips the same way.
      expect(bare.bottom).not.toBeNull();
      expect(clear.bottom).not.toBeNull();
      const roomy = { ...rect, top: 100, bottom: 130 };
      const down = panelBox(roomy, { ...phone, floor: barTop }, 900);
      expect(down.bottom).toBeNull();
      expect(down.top + down.height).toBeLessThanOrEqual(barTop - 8);
      const noBar = panelBox(roomy, phone, 900);
      expect(noBar.height).toBe(844 - 130 - 10);
      expect(down.height).toBe(barTop - 130 - 10);
    });

    it("hangs a flipped panel from the window's real bottom", () => {
      const anchor = { ...rect, top: 700, bottom: 730 };
      const box = panelBox(anchor, { ...phone, floor: barTop }, 480);
      expect(box.bottom).toBe(844 - 700 + 2);
    });

    it("reads the bar only while the phone layout sets the attribute", () => {
      const src = readFileSync(resolve(__dirname, "AnchoredPanel.tsx"), "utf-8");
      expect(src).toMatch(/hasAttribute\("data-phone-nav"\)/);
      expect(src).toMatch(/querySelector\("\[data-phone-nav-bar\]"\)/);
      expect(src).toMatch(/floor: phoneBarTop\(\) \?\? undefined/);
    });
  });

  // Task 4735 (SF-7a repair 1). At 390 px the repository picker ran off the
  // screen: a long name was cut at the window edge, and the hint of each row
  // was past it. The panel set a min width and no max width.
  describe("inside the window, left and right (task 4735)", () => {
    const phone = 390;

    it("leaves a panel that fits alone, so a short dropdown does not change", () => {
      expect(panelFit({ left: 30, right: 200, width: 170 }, phone)).toBeNull();
      // A panel that touches an edge is still inside the window.
      expect(panelFit({ left: 0, right: 390, width: 390 }, phone)).toBeNull();
      const box = panelBox(rect, viewport, 256);
      expect(panelStyle(box, "start", 256, null)).toEqual(panelStyle(box, "start", 256));
      expect(panelStyle(box, "start", 256)).not.toHaveProperty("maxWidth");
    });

    it("pins a panel that runs off the right edge to that edge, 8px clear", () => {
      const fit = panelFit({ left: 30, right: 620, width: 590 }, phone);
      expect(fit).toEqual({ pin: "right", maxWidth: 390 - 16 });
      const anchor = { left: 30, right: 360, top: 40, bottom: 70, width: 330 };
      const style = panelStyle(panelBox(anchor, { width: phone, height: 844 }, 256), "start", 256, fit);
      expect(style.right).toBe(8);
      expect(style).not.toHaveProperty("left");
      expect(style.maxWidth).toBe(374);
      expect(style.minWidth).toBe(330);
    });

    it("pins a panel that runs off the left edge to that edge", () => {
      const fit = panelFit({ left: -120, right: 200, width: 320 }, phone);
      expect(fit).toEqual({ pin: "left", maxWidth: 320 });
      const style = panelStyle(panelBox(rect, { width: phone, height: 844 }, 256), "end", 256, fit);
      expect(style.left).toBe(8);
      expect(style).not.toHaveProperty("right");
    });

    it("keeps a narrow panel's own width, so a caller's max width still holds", () => {
      // A 288px menu near the right edge moves left, and it does not grow.
      expect(panelFit({ left: 200, right: 488, width: 288 }, phone)).toEqual({
        pin: "right",
        maxWidth: 288,
      });
    });

    it("never lets the trigger's width push the panel past the window", () => {
      // A trigger wider than the window's room: the min width gives way.
      const wide = { left: 20, right: 520, top: 40, bottom: 70, width: 500 };
      const box = panelBox(wide, { width: phone, height: 844 }, 256);
      const fit = panelFit({ left: 20, right: 520, width: 500 }, phone);
      const style = panelStyle(box, "start", 256, fit);
      expect(style.minWidth).toBe(374);
      expect(style.maxWidth).toBe(374);
    });

    it("the component measures the panel before paint, and re-checks a stale fit", () => {
      const src = readFileSync(resolve(__dirname, "AnchoredPanel.tsx"), "utf-8");
      expect(src).toMatch(/useLayoutEffect\(\(\) => \{\s*\/\/ Task 4735/);
      expect(src).toMatch(/panelFit\(node\.getBoundingClientRect\(\), window\.innerWidth\)/);
    });
  });

  it("the component's own default is start", () => {
    const src = readFileSync(resolve(__dirname, "AnchoredPanel.tsx"), "utf-8");
    expect(src).toMatch(/align = "start",/);
  });
});

// Task 4909. The CRM's Board options panel portals to the end of <body>, so
// Tab went from its button to "Export" and never reached a toggle. The rules
// live in `lib/panelFocus.ts` (and its test). These pin the wiring, and that
// the behaviour stays opt-in: most callers move the focus themselves.
describe("containFocus (task 4909)", () => {
  const src = readFileSync(resolve(__dirname, "AnchoredPanel.tsx"), "utf-8");

  it("is off by default", () => {
    expect(src).toMatch(/containFocus = false,/);
  });

  it("notes the opener on open and gives the focus back on close", () => {
    expect(src).toMatch(/if \(!containFocus \|\| !open\) return;\s*const active = document\.activeElement;/);
    expect(src).toMatch(/const back = closeFocus\(opener\.current, lost\);/);
    expect(src).toMatch(/back\?\.focus\(\{ preventScroll: true \}\);/);
  });

  it("keeps the opener that it notes, and adds no tabIndex outside the prop", () => {
    expect(src).toMatch(/opener\.current = active instanceof HTMLElement && active !== document\.body \? active : null;/);
    // One tabIndex in the file, and it sits inside the `containFocus` spread.
    expect(src.match(/tabIndex/g)?.length).toBe(1);
  });

  it("moves the focus in once the panel draws", () => {
    expect(src).toMatch(/openFocus\(node, document\.activeElement\)\?\.focus\(/);
  });

  it("wraps Tab inside the panel, after the caller's own key handler", () => {
    expect(src).toMatch(/panelProps\?\.onKeyDown\?\.\(event\);/);
    expect(src).toMatch(/if \(trapTab\(event, event\.currentTarget, document\.activeElement\)\) event\.preventDefault\(\);/);
    expect(src).toMatch(/\{\.\.\.\(containFocus \? \{ tabIndex: -1, onKeyDown \} : \{\}\)\}/);
  });

  it("the CRM's Board options panel holds the focus", () => {
    const bar = readFileSync(resolve(__dirname, "../../app/crm/components/CrmViewBar.tsx"), "utf-8");
    expect(bar).toMatch(/maxHeight=\{360\}[\s\S]{0,200}?\bcontainFocus\b[\s\S]{0,80}?"aria-label": "Board options"/);
  });

  it("only the callers that were checked by keyboard set it", () => {
    const root = resolve(__dirname, "../..");
    const users = (readdirSync(root, { recursive: true }) as string[])
      .filter((f) => /\.tsx$/.test(f) && !/\.test\.tsx$/.test(f) && !f.includes("components/ui/AnchoredPanel"))
      .filter((f) => /\bcontainFocus\b/.test(readFileSync(resolve(root, f), "utf-8")))
      .map((f) => f.split(sep).join("/"));
    // WF-2d (task 5897): the list of the places of a form ends in "New module". `SelectButton` passes the prop on.
    expect(users.sort()).toEqual([
      "app/crm/components/CrmViewBar.tsx",
      // CRX-HELP (task 6300): the help popover has text and one button, and focus goes in and back.
      "app/crm/components/ModuleHelpLine.tsx",
      // CRX 10g-2 (task 7295): the state of an address of a quote, as on the Company details form.
      "app/crm/components/QuoteEditor.tsx",
      // CRX 10j-5 (task 7565): "Save it as" in the save dialog. Tab stays in the list, and Enter and Escape give the focus back.
      "app/crm/components/QuoteTemplates.tsx",
      "app/crm/components/forms/PlacePicker.tsx",
      // FORGE-STEER (task 6527): a link and two buttons. `SheetButton` passes the prop on.
      "app/projects/components/AgentOpenSession.tsx",
      // EM-3 (task 7175): the New menu has three rows. Tab, the arrows, Enter and Escape were checked.
      "app/projects/components/NewMenu.tsx",
      "app/projects/components/SheetButton.tsx",
      // OI-6a (task 7092): the state and the currency of the company details, in a form that a keyboard fills in.
      "app/settings/organization/CompanyDetailsTab.tsx",
      // PLN-5a (task 1284): the tier list of a seat row. Focus goes in, and Escape gives it back.
      "app/settings/organization/SeatsTab.tsx",
      // BRAIN-5d-2 (task 6774): "Fixed value" of the list is the one way back, so Tab must reach it.
      "app/workflows/components/RecordValues.tsx",
      // BRAIN-5f-2 (task 6847): the field and the value of a trigger condition, in the same way.
      "app/workflows/components/StudioCondition.tsx",
      "components/ui/SelectButton.tsx",
    ]);
  });
});
