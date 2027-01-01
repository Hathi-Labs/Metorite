/** The calm chat notice at zero credits (task 7139). */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { NeedHelp } from "@/components/AddCredits";
import { ErrorCardView } from "@/components/ChatErrorCard";
import { OutOfCreditsView, type AskStep } from "@/components/OutOfCreditsCard";
import type { CreditState } from "@/lib/creditAsk";

const OUT: CreditState = { creditNotice: "out", creditContact: "credits@example.com" };
const draw = (admin: boolean, state: CreditState | null, step?: AskStep) =>
  renderToStaticMarkup(createElement(OutOfCreditsView, { admin, state, step }));

describe("the chat at zero credits", () => {
  it("keeps the old card, unseen until the Console says if there is a limit", () => {
    const html = renderToStaticMarkup(
      createElement(ErrorCardView, { error: { code: "credits", ref: "71a4d898", raw: "402 Payment required" } }),
    );
    expect(html).toContain('<div class="invisible">');
    expect(html).toContain("71a4d898");
  });

  it("is a calm notice: no reference, no raw text, no copy, no address", () => {
    const html = draw(false, OUT);
    expect(html).toContain("Out of AI credits");
    expect(html).toContain('role="status"');
    for (const w of ["71a4d898", "402", "Reference", "full error", "Copy", "@", "destructive"]) {
      expect(html).not.toContain(w);
    }
  });

  it("gives an admin Add credits, and a member Ask an admin", () => {
    expect(draw(true, OUT)).toContain("Add credits</");
    expect(draw(true, OUT)).not.toContain("Ask an admin</");
    expect(draw(false, OUT)).toContain("Ask an admin</");
    expect(draw(false, OUT)).not.toContain("Add credits</");
    expect(draw(false, OUT, "sent")).toContain("Your admins see that you asked.");
    expect(draw(false, OUT, "failed")).toContain("Try again in a minute");
  });

  it("offers no button with no limit", () => {
    expect(draw(false, null)).not.toContain("<button");
    expect(draw(false, {})).not.toContain("<button");
  });

  it("with credits left, never says that AI works, and keeps the button near the end", () => {
    // A top-up came, or the running answers hold the last credits.
    const some = draw(false, { creditNotice: null });
    expect(some).toContain("Not enough AI credits for this message");
    expect(some).toContain("Send it again.");
    expect(some).not.toContain("<button");
    expect(draw(false, { creditNotice: "low" })).toContain("Ask an admin</");
    expect(draw(true, { creditNotice: "low" })).toContain("Add credits</");
  });

  it("the help line shows the address, and nothing with none", () => {
    const help = (contact: string | null) => renderToStaticMarkup(createElement(NeedHelp, { contact }));
    expect(help("credits@example.com")).toContain("Need help?");
    expect([help(null), help("  ")]).toEqual(["", ""]);
  });
});
