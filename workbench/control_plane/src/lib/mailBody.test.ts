import { describe, expect, it } from "vitest";

import {
  insertLink,
  linkAddress,
  sendsTextOnly,
  shownFor,
  toggleInline,
  toggleList,
} from "./mailBody";
import { hasMailMarks } from "./mailBody";

describe("toggleInline (task 5536)", () => {
  it("wraps the selection in bold, and takes it off again", () => {
    const on = toggleInline("Done today", 0, 4, "bold");
    expect(on).toEqual({ text: "**Done** today", start: 2, end: 6 });
    expect(toggleInline(on.text, on.start, on.end, "bold")).toEqual({ text: "Done today", start: 0, end: 4 });
  });

  it("keeps spaces outside the marks, so the mark is real Markdown", () => {
    expect(toggleInline("a word b", 1, 7, "italic").text).toBe("a *word* b");
  });

  it("puts the caret between two marks with no selection", () => {
    expect(toggleInline("ab", 1, 1, "bold")).toEqual({ text: "a****b", start: 3, end: 3 });
  });

  it("does not read the inside of a bold mark as italics", () => {
    // `**x**`: the selection x has `*` on each side, but it is bold.
    expect(toggleInline("**x**", 2, 3, "italic").text).toBe("***x***");
  });
});

describe("toggleList", () => {
  it("makes each line a bullet, with a blank line above the list", () => {
    const text = "Hi Kim,\nRates\nTerms";
    const out = toggleList(text, 8, text.length, "bullet");
    expect(out.text).toBe("Hi Kim,\n\n- Rates\n- Terms");
  });

  it("numbers from 1 and skips a blank line", () => {
    expect(toggleList("a\n\nb", 0, 4, "number").text).toBe("1. a\n\n2. b");
  });

  it("takes the list off when each line is one", () => {
    expect(toggleList("- a\n- b", 0, 7, "bullet").text).toBe("a\nb");
  });

  it("turns a numbered list into bullets", () => {
    expect(toggleList("1. a\n2. b", 0, 9, "bullet").text).toBe("- a\n- b");
  });
});

describe("links", () => {
  it("keeps only https, mailto and tel, and adds a scheme to a bare host", () => {
    expect(linkAddress("acme.test/pay")).toBe("https://acme.test/pay");
    expect(linkAddress("kim@client.test")).toBe("mailto:kim@client.test");
    expect(linkAddress("https://acme.test")).toBe("https://acme.test");
    expect(linkAddress("tel:+911234")).toBe("tel:+911234");
    for (const bad of ["http://acme.test", "javascript:alert(1)", "data:text/html,x", "a b", "x)", ""]) {
      expect(linkAddress(bad), bad).toBeNull();
    }
  });

  it("links the selection, and escapes a bracket in the words", () => {
    expect(insertLink("see [the] plan", 4, 9, "https://e.test").text).toBe("see [\\[the\\]](https://e.test) plan");
    expect(insertLink("x ", 2, 2, "mailto:k@c.test").text).toBe("x [k@c.test](mailto:k@c.test)");
  });
});

describe("sendsTextOnly", () => {
  it("is true for a held new mail and a held reply, false for an open card", () => {
    expect(sendsTextOnly({ maxBody: 3000 }, 20_000)).toBe(true);
    expect(sendsTextOnly({ held: true }, 20_000)).toBe(true);
    // A reply card with classes is an open card when it is not held: its act
    // sends HTML (verify of task 5536, P1).
    expect(sendsTextOnly({ classes: {} } as { maxBody?: number }, 20_000)).toBe(false);
    expect(sendsTextOnly({ maxBody: 20_000 }, 20_000)).toBe(false);
    expect(sendsTextOnly({}, 20_000)).toBe(false);
  });
});

describe("shownFor (review of task 5536, P1)", () => {
  const p = { body: "**a**", text: "a", html: "<strong>a</strong>" };
  it("never shows an older preview after a failed ask", () => {
    // The member changed the text, and the ask for it failed: Send sends
    // the new text, so the box shows it as written.
    expect(shownFor("**b**", p, true)).toEqual({ kind: "as-written" });
  });
  it("marks a preview of an older body as stale", () => {
    expect(shownFor("**b**", p, false)).toEqual({ kind: "html", stale: true });
    expect(shownFor("**a**", p, false)).toEqual({ kind: "html", stale: false });
  });
  it("waits for the first preview", () => {
    expect(shownFor("**a**", null, false)).toEqual({ kind: "loading" });
    expect(shownFor("a", { body: "a", text: "a", html: null }, false)).toEqual({ kind: "text", stale: false });
  });
});

describe("the held flag of a card form (task 5536)", () => {
  it("is read only when the server set it true", async () => {
    const { replyFromEvent } = await import("./replyCard");
    const base = {
      message_id: "m-1", mailbox: "Work", subject: "Re: x", body: "Hi", notices: [], note: "",
      original: { from: "k@c.test", subject: "x", received: "", excerpt: "" },
      recipients: { reply: { to: ["k@c.test"], cc: [] }, reply_all: { to: ["k@c.test"], cc: [] } },
    };
    expect(replyFromEvent({ ...base, held: true })!.held).toBe(true);
    expect(replyFromEvent({ ...base, held: "yes" })!.held).toBeUndefined();
    expect(replyFromEvent(base)!.held).toBeUndefined();
  });
});

describe("hasMailMarks (task 5909)", () => {
  it("finds the marks that the converter draws", () => {
    for (const t of ["**Hi**", "a *b* c", "- one\n- two", "1. one", "# Head", "[x](https://a.test)", "`code`", "> quote", "| a | b |"])
      expect(hasMailMarks(t), t).toBe(true);
  });
  it("reads a plain email as plain", () => {
    for (const t of ["Hi Kim,\n\nThe rates are attached.", "Call me at 3 * 4 pm", "snake_case_name", "a - b", ""])
      expect(hasMailMarks(t), t).toBe(false);
  });
});
