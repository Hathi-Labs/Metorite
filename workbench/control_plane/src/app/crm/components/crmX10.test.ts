// CRM-X10a (task 4603): "Log this call" after a tap on a phone number, and a
// composer that stays in view (spec section 21.7). The runner has no DOM, so
// the rules are pure functions and the wiring is read from the source.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { callAskNumber, OFFER_LABEL, offerFor, offerLine } from "../lib/callOffer";
import { contactValue, telHref } from "../lib/fields";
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
