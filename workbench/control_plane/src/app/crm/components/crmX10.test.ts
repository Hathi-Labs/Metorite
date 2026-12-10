// CRM-X10a and X10b (task 4603): "Log this call" after a tap on a phone number, and a
// composer that stays in view (spec section 21.7). The runner has no DOM, so
// the rules are pure functions and the wiring is read from the source.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { callAskNumber, OFFER_LABEL, offerFor, offerLine } from "../lib/callOffer";
import { contactValue, telHref } from "../lib/fields";
import {
  CLOSED_CHOICE,
  laneChoices,
  MOVE_LABEL,
  moveTargets,
  shownChoice,
  showsMoveTo,
} from "../lib/phoneLane";
import { planMove } from "../lib/board";
import { splitClosed } from "../lib/boardShape";
import CallOffer, { CallTap } from "./CallOffer";
import FieldValue from "./FieldValue";

const read = (name: string) => readFileSync(new URL(name, import.meta.url), "utf-8");

describe("the offer after a tap on a phone number", () => {
  it("shows for the record that was tapped, and for no other", () => {
    const pending = { id: "c1", phone: "+91 98450 12345" };
    expect(offerFor(pending, "c1")).toBe(pending);
    expect(offerFor(pending, "c2")).toBeNull();
    expect(offerFor(null, "c1")).toBeNull();
  });

  it("names the phone and the button 'Log this call'", () => {
    expect(OFFER_LABEL).toBe("Log this call");
    expect(offerLine("080 4123 4567")).toBe("Called 080 4123 4567?");
    const html = renderToStaticMarkup(
      createElement(CallOffer, { phone: "080 4123 4567", onLog: () => undefined, onDismiss: () => undefined }),
    );
    expect(html).toContain("Log this call");
    expect(html).toContain('aria-label="Dismiss"');
  });

  it("gives each tap on the offer, and each job of the command bar, a new composer ask", () => {
    expect(callAskNumber(0, 0)).toBe(0);
    expect(callAskNumber(3, 0)).toBe(3);
    expect(callAskNumber(3, 1)).not.toBe(callAskNumber(3, 0));
    expect(callAskNumber(3, 2)).not.toBe(callAskNumber(3, 1));
    // The command bar asks after an offer tap: the number must still change.
    expect(callAskNumber(4, 1)).not.toBe(callAskNumber(3, 1));
    // Every step of a mixed run reads as a new number.
    const steps: Array<[number, number]> = [[0, 0], [0, 1], [1, 1], [1, 2], [2, 2], [3, 2]];
    const seen = steps.map(([j, o]) => callAskNumber(j, o));
    expect(new Set(seen).size).toBe(seen.length);
  });
  it("bumps the offer counter on each tap of the button", () => {
    const sheet = read("./RecordSheet.tsx");
    expect(sheet).toContain("setOfferAsk((n) => n + 1);");
  });
});

describe("the phone link still dials", () => {
  const tel = contactValue("phone", "+91 98450 12345");
  it("keeps a tel: link of digits only", () => {
    expect(telHref("+91 98450 12345")).toBe("tel:+919845012345");
    expect(tel).toMatchObject({ kind: "tel", href: "tel:+919845012345" });
  });

  it("draws the same link with or without a record page around it", () => {
    const bare = renderToStaticMarkup(createElement(FieldValue, { value: tel! }));
    const inside = renderToStaticMarkup(
      createElement(CallTap.Provider, { value: () => undefined }, createElement(FieldValue, { value: tel! })),
    );
    expect(bare).toContain('href="tel:+919845012345"');
    expect(inside).toBe(bare);
  });

  it("tells the record page on a tap, and does not log", () => {
    const src = read("./FieldValue.tsx");
    expect(src).toContain('if (value.kind === "tel") onCallTap?.(value.text);');
    expect(src).not.toMatch(/preventDefault/);
  });
});

describe("the record page wires the offer", () => {
  const sheet = read("./RecordSheet.tsx");
  it("keeps the pending call in component state, not in the browser store", () => {
    expect(sheet).toContain("useState<PendingCall | null>(null)");
    expect(sheet).not.toMatch(/localStorage|sessionStorage/);
  });
  it("opens the Timeline tab and asks for the Call composer on the tap", () => {
    expect(sheet).toContain('onTab("timeline");');
    expect(sheet).toContain("callRequest={callAskNumber(callRequest, offerAsk)}");
  });
  it("logs nothing by itself: the sheet has no onLog call in the offer", () => {
    const block = sheet.slice(sheet.indexOf("<CallOffer"), sheet.indexOf("<RecordTabBar"));
    expect(block).not.toContain("onLog(");
  });
});

describe("the composer stays in view", () => {
  const timeline = read("./Timeline.tsx");
  it("scrolls the focused field into place after focus and on a viewport resize", () => {
    expect(timeline).toContain('viewport?.addEventListener("resize", keep);');
    expect(timeline).toContain('field()?.scrollIntoView?.({ block: "nearest" });');
    expect(timeline).toContain("field()?.focus();\n      keep();");
  });
});

// CRM-X10b: one lane at a time on a phone, and a stage move with no drag
// (spec section 21.8).
const lane = (id: string, name: string, type: "open" | "ongoing" | "won" | "lost", count: number, extra = {}) => ({
  count,
  status: { id, name, type, ...extra },
});
const lanes = [
  lane("q", "Qualification", "open", 3),
  lane("p", "Proposal", "ongoing", 2),
  lane("old", "Old stage", "ongoing", 0, { hidden: true }),
  lane("w", "Closed Won", "won", 4),
  lane("l", "Closed Lost", "lost", 1),
];

describe("the lane picker", () => {
  it("lists each lane with its name and its count, in board order", () => {
    expect(laneChoices(lanes, [], "Won and lost").map((c) => [c.label, c.count])).toEqual([
      ["Qualification", 3],
      ["Proposal", 2],
      ["Old stage", 0],
      ["Closed Won", 4],
      ["Closed Lost", 1],
    ]);
  });
  it("puts the merged won and lost lane last, with the sum of its counts", () => {
    const { open, closed } = splitClosed(lanes);
    const choices = laneChoices(open, closed, "Won and lost");
    expect(choices.at(-1)).toEqual({ id: CLOSED_CHOICE, label: "Won and lost", count: 5 });
    expect(choices.map((c) => c.id)).not.toContain("w");
  });
  it("shows the pick while the lane exists, else the first lane, else none", () => {
    const choices = laneChoices(lanes, [], "x");
    expect(shownChoice("p", choices)).toBe("p");
    expect(shownChoice(null, choices)).toBe("q");
    expect(shownChoice("gone", choices)).toBe("q");
    expect(shownChoice("q", [])).toBeNull();
  });
});

describe("the stage list on a card", () => {
  it("offers every stage except the current one and a hidden one", () => {
    expect(moveTargets(lanes, "q").map((s) => s.id)).toEqual(["p", "w", "l"]);
    expect(moveTargets(lanes, "w").map((s) => s.id)).toEqual(["q", "p", "l"]);
  });
  it("keeps a won stage and a lost stage, so the gates of a drop still run", () => {
    const types = moveTargets(lanes, "q").map((s) => s.type);
    expect(types).toContain("won");
    expect(types).toContain("lost");
  });
  it("makes the same move as a drop", () => {
    expect(planMove({ id: "d1", status_id: "q" }, "l")).toEqual({
      dealId: "d1",
      fromStatusId: "q",
      toStatusId: "l",
    });
  });
  it("shows only on a phone, for a card that can move, with a stage to go to", () => {
    expect(showsMoveTo(true, true, 3)).toBe(true);
    expect(showsMoveTo(false, true, 3)).toBe(false);
    expect(showsMoveTo(true, false, 3)).toBe(false);
    expect(showsMoveTo(true, true, 0)).toBe(false);
  });
  it("is named 'Move to…'", () => {
    expect(MOVE_LABEL).toBe("Move to…");
  });
});

describe("the board wires the phone lane", () => {
  const board = read("./KanbanBoard.tsx");
  const column = read("../../../components/board/BoardColumn.tsx");
  it("keeps the pick in component state, not in the browser store", () => {
    expect(board).toContain("useState<string | null>(null);\n  const isDeals");
    expect(board).not.toMatch(/localStorage|sessionStorage/);
  });
  it("draws the picker and one lane only when the width is a phone", () => {
    expect(board).toContain("const { isMobile: phone } = useViewMode();");
    expect(board).toContain("  if (phone) {\n    // CRM-X10b: one lane");
    // The desktop branch still maps every lane, and draws no picker.
    expect(board).toContain("{open.map(openLane)}");
    expect(board.indexOf("data-phone-lane-picker")).toBeGreaterThan(board.indexOf("if (phone) {"));
    expect(board.indexOf("data-phone-lane-picker")).toBeLessThan(board.indexOf("{open.map(openLane)}"));
  });
  it("moves through the same onMove as a drop, and Mirror mode offers no list", () => {
    expect(board).toContain("const move = planMove(card, target.id);\n          if (move) onMove(move, target);");
    expect(board).toContain("phone && !readOnly ? moveTargets(all, lane.status.id) : []");
    expect(board).toContain("draggable={canMove}");
    expect(board).toContain("showsMoveTo(phone, canMove, targets.length)");
  });
  it("keeps a tap on the list from opening the record", () => {
    expect(board).toContain("onClick={(e) => e.stopPropagation()}");
    expect(board).toContain("onKeyDown={(e) => e.stopPropagation()}");
  });
  it("fills the width on a phone, and folds nothing there", () => {
    expect(board).toContain("const isFolded = !phone && folded.has(lane.status.id);");
    expect(board).toContain("fullWidth={phone}");
    expect(column).toContain('`${fullWidth ? "w-full" : quiet ? "w-56" : "w-72"} p-2`');
  });
  it("leaves the move gates in the page: the board only calls onMove", () => {
    const page = read("../page.tsx");
    expect(page).toContain("const needsReason = Boolean(deal && needsLostReason(deal, target));");
    expect(board).not.toContain("needsLostReason(deal");
  });
});
