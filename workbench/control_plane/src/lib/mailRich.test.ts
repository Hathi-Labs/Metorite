/**
 * Fence for the rich editing of a chat email card (task 5909, PR 2).
 * Each test names the mutation that turns it red (R7).
 */
import { getSchema, type JSONContent } from "@tiptap/core";
import { Node as PMNode } from "@tiptap/pm/model";
import { describe, expect, it } from "vitest";

import cases from "@/lib/mailRichCases.json";
import {
  baseOf, blockOk, canon, isBlank, mailExtensions, mailMarkdown, splitBlocks, survives, textOf, writeBack,
} from "@/lib/mailRich";

const schema = getSchema(mailExtensions());

/** The editor's nodes for a text that survives. */
function nodesOf(md: string): PMNode[] {
  const doc = PMNode.fromJSON(schema, mailMarkdown().parse(md));
  const out: PMNode[] = [];
  doc.forEach((n) => out.push(n));
  return out;
}

/** The nodes after the member changed the words of one paragraph. */
function edited(md: string, from: string, to: string): PMNode[] {
  const json = mailMarkdown().parse(md);
  const swap = (n: JSONContent): JSONContent => ({
    ...n,
    text: n.text === from ? to : n.text,
    content: n.content?.map(swap),
  });
  const next = swap(json);
  const doc = PMNode.fromJSON(schema, next);
  const out: PMNode[] = [];
  doc.forEach((n) => out.push(n));
  return out;
}

const MAIL =
  "**Hi** Kim,\n\nThe plan is ready.\n\nPlease read the third line.\n\n- one\n- two\n\n1. first\n2. second\n\n" +
  "Thanks,\nVij\n";

describe("survives: the text that opens in the rich editor", () => {
  it.each([
    ["bold, italic, a list and a link",
      "**Hi** Kim, see the [plan](https://x.test/plan) now.\n\n*Note:* this\n\n- a\n- b\n"],
    ["a numbered list", "Steps:\n\n1. one\n2. two"],
    ["a line break inside a paragraph", "**Hi**\n\nThanks,\nVij"],
    ["the long mail", MAIL],
  ])("%s survives", (_n, md) => {
    // Mutation: `survives` returns false for all -> red.
    expect(survives(md)).toBe(true);
  });

  it.each([
    ["an underscore word", "Use **x** and __init__ here"],
    ["a less-than sign", "**a** < b"],
    ["an ampersand", "**a** & b"],
    ["a raw tag", "**a** <b>x</b>"],
    ["a star in prose", "**a** and 2 * 3"],
    ["a star pair inside a word", "**a** and 2*3*4"],
    ["a bold mark inside a word", "x a**b**c"],
    ["an odd list marker", "**a**\n\n* one\n* two"],
    ["a hard break", "**a**\n\nline  \nbreak"],
    ["a table", "**a**\n\n| a | b |\n|---|---|\n| 1 | 2 |"],
    ["a heading", "# Title\n\n**a**"],
    ["a quote", "**a**\n\n> quoted"],
    ["a code span", "**a** `code`"],
    ["a loose list", "- a\n\n- b"],
    ["two blank lines", "**a**\n\n\n**b**"],
    ["a list that starts at 3", "3. a\n4. b"],
    ["a nested list", "- a\n  - b"],
    ["a link whose words are its address", "see [x.test](https://x.test)"],
    ["an http link", "see [x](http://x.test)"],
    ["a list under a paragraph with no blank line", "**a**\n- b"],
    ["no mark: empty", ""],
  ])("%s does not survive", (_n, md) => {
    // Mutation: the SPECIAL set, the node whitelist or the exact compare is
    // dropped -> the text that the converter reads another way opens -> red.
    expect(survives(md)).toBe(false);
  });

  it("allows a trailing newline difference and no other", () => {
    expect(survives("**a**\n")).toBe(true);
    // Mutation: the compare trims all whitespace -> red.
    expect(survives("**a**\n\n")).toBe(false);
    expect(survives("\n**a**")).toBe(false);
  });
});

describe("blockOk and isBlank", () => {
  it("refuses a heading node and a hard break", () => {
    expect(blockOk({ type: "heading", content: [{ type: "text", text: "x" }] })).toBe(false);
    expect(blockOk({ type: "paragraph", content: [{ type: "text", text: "a" }, { type: "hardBreak" }] })).toBe(false);
  });
  it("sees an empty paragraph and a list of empty items as blank", () => {
    expect(isBlank({ type: "paragraph" })).toBe(true);
    expect(isBlank({ type: "bulletList", content: [{ type: "listItem", content: [{ type: "paragraph" }] }] })).toBe(true);
    expect(isBlank({ type: "paragraph", content: [{ type: "text", text: "a" }] })).toBe(false);
  });
});

describe("writeBack: an edit changes only what the member changed", () => {
  it("an edit of line 3 leaves every other byte the same", () => {
    const base = baseOf(MAIL, nodesOf(MAIL));
    const out = writeBack(base, edited(MAIL, "Please read the third line.", "Please read the THIRD line."));
    // Mutation: write the whole body (`serialize` of the document) -> the
    // trailing newline goes -> red.
    expect(out.text).toBe(MAIL.replace("the third line", "the THIRD line"));
    expect(out.raw).toBe(false);
    expect(survives(out.text)).toBe(true);
  });

  it("an unchanged block keeps its source bytes, even bytes that the writer would change", () => {
    // Two spaces and a trailing mark spelled by hand. The writer would write
    // `**Hi** Kim,`. A block that did not change must not be written again.
    const md = "**Hi**  Kim,\n\nOne.\n\nTwo.\n";
    const nodes = nodesOf("**Hi** Kim,\n\nOne.\n\nTwo.\n");
    const base = baseOf(md, nodes);
    const next = edited("**Hi** Kim,\n\nOne.\n\nTwo.\n", "Two.", "Two!");
    const out = writeBack(base, next);
    // Mutation: the prefix compare is dropped (each block is written) -> red.
    expect(out.text).toBe("**Hi**  Kim,\n\nOne.\n\nTwo!\n");
  });

  it("an edit of the first block keeps the blocks after it", () => {
    const md = "One.\n\n- a\n- b\n\n**Z**  y\n";
    const base = baseOf(md, nodesOf("One.\n\n- a\n- b\n\n**Z** y\n"));
    const out = writeBack(base, edited("One.\n\n- a\n- b\n\n**Z** y\n", "One.", "Uno."));
    // Mutation: the suffix compare is dropped -> `**Z**  y` is written again -> red.
    expect(out.text).toBe("Uno.\n\n- a\n- b\n\n**Z**  y\n");
  });

  it("a new paragraph goes between two blocks and the others stay", () => {
    const md = "One.\n\nTwo.\n";
    const base = baseOf(md, nodesOf(md));
    const next = [...nodesOf("One.\n\nNew.\n\nTwo.\n")];
    const out = writeBack(base, next);
    expect(out.text).toBe("One.\n\nNew.\n\nTwo.\n");
    expect(out.caret).toBe("One.\n\nNew.".length);
  });

  it("a deleted block leaves the others and the trailing newline", () => {
    const md = "One.\n\nTwo.\n\nThree.\n";
    const base = baseOf(md, nodesOf(md));
    const out = writeBack(base, nodesOf("One.\n\nThree.\n"));
    expect(out.text).toBe("One.\n\nThree.\n");
  });

  it("a block with a character that the converter reads another way is as typed, and raw", () => {
    const md = "**a**\n\nOne.\n";
    const base = baseOf(md, nodesOf(md));
    // The member typed `<` and `&`. The writer would write `&lt;` and `&amp;`,
    // and the converter keeps those as typed. The text must be as typed.
    const out = writeBack(base, edited(md, "One.", "1 < 2 & 3"));
    // Mutation: the writer of the editor writes it -> `&lt;` goes out -> red.
    expect(out.text).toBe("**a**\n\n1 < 2 & 3\n");
    expect(out.raw).toBe(true);
    expect(survives(out.text)).toBe(false);
  });

  it("the text of the base is its blocks and its tail", () => {
    const b = baseOf(MAIL, nodesOf(MAIL));
    expect(textOf(b)).toBe(MAIL);
    expect(splitBlocks(MAIL).blocks).toHaveLength(6);
  });
});

describe("canon: what the member sees", () => {
  it("a literal star pair that the writer would turn into italic is not the same", () => {
    // The member typed `*x*` as words. The text `*x*` shows as italic x
    // in the converter. So the two documents differ, and the card leaves.
    const typed: JSONContent = { type: "doc", content: [{ type: "paragraph", content: [{ type: "text", text: "*x*" }] }] };
    const parsed = mailMarkdown().parse("*x*");
    // Mutation: `canon` ignores the marks -> equal -> red.
    expect(canon(typed)).not.toBe(canon(parsed));
  });
  it("merges the runs of one style", () => {
    const a: JSONContent = { type: "doc", content: [{ type: "paragraph", content: [
      { type: "text", text: "a", marks: [{ type: "bold" }] }, { type: "text", text: "b", marks: [{ type: "bold" }] }] }] };
    const b = mailMarkdown().parse("**ab**");
    expect(canon(a)).toBe(canon(b));
  });
});

// ── The same cases as the real converter (`test_email_rich_parity.py`) ──────

/** The doc as the converter draws it: a link shows its words and its address. */
function gatewayHtml(doc: JSONContent): string {
  const inline = (content: JSONContent[] | undefined) => (content ?? []).map((t) => {
    let s = (t.text ?? "").replace(/\n/g, "<br>");
    const marks = (t.marks ?? []).map((m) => m.type);
    if (marks.includes("italic")) s = `<em>${s}</em>`;
    if (marks.includes("bold")) s = `<strong>${s}</strong>`;
    const href = (t.marks ?? []).find((m) => m.type === "link")?.attrs?.href;
    return href ? `${s} (<a href="${href}">${href}</a>)` : s;
  }).join("");
  return (doc.content ?? []).map((n) => {
    if (n.type === "paragraph") return `<p>${inline(n.content)}</p>`;
    const tag = n.type === "bulletList" ? "ul" : "ol";
    return `<${tag}>${(n.content ?? []).map((li) => `<li>${inline(li.content?.[0]?.content)}</li>`).join("")}</${tag}>`;
  }).join("");
}

describe("the cases of the real converter", () => {
  it.each(cases)("$md", (c: { md: string; rich: boolean; html?: string }) => {
    // Mutation: `survives` opens a text that the converter draws another way
    // (or refuses one that it draws the same) -> red.
    expect(survives(c.md)).toBe(c.rich);
    if (c.rich) {
      // Mutation: the editor draws a mark, a list or a link by another rule
      // than the converter -> the two HTML strings differ -> red.
      expect(gatewayHtml(mailMarkdown().parse(c.md))).toBe(c.html);
    }
  });
});

describe("writeBack: the caret", () => {
  it("is where the cursor is in the new text, not at the end of the block", () => {
    const md = "**a**\n\nOne two three.\n";
    const base = baseOf(md, nodesOf(md));
    // The member typed `<` after "One two" (offset 7 of the paragraph).
    const out = writeBack(base, edited(md, "One two three.", "One two< three."), { index: 1, offset: 8 });
    // Mutation: the caret is the end of the changed blocks -> red.
    expect(out.text).toBe("**a**\n\nOne two< three.\n");
    expect(out.caret).toBe("**a**\n\nOne two<".length);
  });
});

describe("a line that starts like a list marker", () => {
  it.each(["- ", "1. a\n1.", "- 2024. Plan", "1. - x", "- \n\n- a", "**a**\n\n2024. Plan"])("%j does not survive", (md) => {
    // Mutation: LIST_LINE is dropped from `inlineOk` -> red.
    expect(survives(md)).toBe(false);
  });

  it("typing `2024. ` at the start of a line hands over as typed, and the number stays", () => {
    const md = "**a**\n\nOne.\n";
    const base = baseOf(md, nodesOf(md));
    // The input rule makes an ordered list that starts at 2024, with the words after it.
    const list = PMNode.fromJSON(schema, { type: "orderedList", attrs: { start: 2024 }, content: [
      { type: "listItem", content: [{ type: "paragraph", content: [{ type: "text", text: "Plan" }] }] }] });
    const out = writeBack(base, [nodesOf(md)[0], list]);
    // Mutation: plainText counts from 1 -> "1. Plan" -> red.
    expect(out.text).toBe("**a**\n\n2024. Plan\n");
    expect(out.raw).toBe(true);
    expect(survives(out.text)).toBe(false);
  });

  it("a delete that leaves an item empty in the middle of a list writes the list without it", () => {
    const md = "**a**\n\n- one\n- two\n- three\n";
    const base = baseOf(md, nodesOf(md));
    const json = mailMarkdown().parse(md);
    json.content![1].content![1].content![0] = { type: "paragraph" };
    const doc = PMNode.fromJSON(schema, json);
    const next: PMNode[] = [];
    doc.forEach((n) => next.push(n));
    const out = writeBack(base, next);
    expect(out.text).toBe("**a**\n\n- one\n- three\n");
    expect(survives(out.text)).toBe(true);
  });
});

describe("space at the end of a line", () => {
  it.each(["**Hi** \u00a0", "\u00a0\n*it*", "[plan](https://x.test/plan)\n  ", "**a**\n  \n\nb", "*a* \nb"])("%j does not survive", (md) => {
    // Mutation: PADDED is dropped -> the converter trims what the editor shows -> red.
    expect(survives(md)).toBe(false);
  });
});

describe("a text that only one of the two parsers reads in another way", () => {
  it.each(["a. x", "a. **b**: c", "ii. x", "i. 1.5 x", "Mr. Roy, **hi**", "**b**\n\na. x"])("a lettered marker, %j, does not survive", (md) => {
    // Mutation: `blockOk` does not read the type of a list -> red.
    expect(survives(md)).toBe(false);
  });

  it.each(["\u202e", "\u2066", "\u200f", "\u2028", "\u2029", "\r", "\u0085", "\u0000"])("a control character, %j, does not survive", (ch) => {
    // Mutation: UNSEEN is dropped from `survives` -> red.
    expect(survives(`**a**${ch}b`)).toBe(false);
  });

  it("a short word with a period inside a line still survives", () => {
    expect(survives("Dear Mr. Roy, **hi**")).toBe(true);
  });
});

describe("writeBack never drops a word", () => {
  // A document of the schema, from a seed: paragraphs and lists, items with
  // several paragraphs, nested lists and blank items. Each word is unique.
  function randomDoc(seed: number): { json: JSONContent; words: string[] } {
    let s = seed;
    const rnd = (n: number) => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s % n; };
    let w = 0;
    const words: string[] = [];
    const runs = (): JSONContent[] => Array.from({ length: 1 + rnd(3) }, () => {
      const t = `w${seed}x${w++}`;
      words.push(t);
      const marks: JSONContent[] = [];
      if (rnd(3) === 0) marks.push({ type: "bold" });
      if (rnd(4) === 0) marks.push({ type: "italic" });
      if (rnd(5) === 0) marks.push({ type: "link", attrs: { href: "https://x.test/a" } });
      return { type: "text", text: t, ...(marks.length ? { marks } : {}) } as JSONContent;
    });
    const para = (): JSONContent => ({ type: "paragraph", content: runs() });
    const list = (depth: number): JSONContent => ({
      type: rnd(2) ? "bulletList" : "orderedList",
      content: Array.from({ length: 1 + rnd(3) }, () => ({
        type: "listItem",
        content: rnd(5) === 0 ? [{ type: "paragraph" }] : [
          rnd(6) === 0 ? { type: "paragraph" } : para(),
          ...Array.from({ length: rnd(3) }, () => (depth < 2 && rnd(2) ? list(depth + 1) : para())),
        ],
      })),
    });
    const content = Array.from({ length: 1 + rnd(4) }, () => (rnd(2) ? para() : list(0)));
    // The words come in document order only for the nodes with text, so rebuild them from the JSON.
    const order: string[] = [];
    const walk = (n: JSONContent) => { if (n.text) order.push(n.text); n.content?.forEach(walk); };
    content.forEach(walk);
    return { json: { type: "doc", content }, words: order };
  }

  it("holds every word of each changed node, in order, for 300 random documents", () => {
    for (let seed = 1; seed <= 300; seed++) {
      const { json, words } = randomDoc(seed);
      const doc = PMNode.fromJSON(schema, json);
      const next: PMNode[] = [];
      doc.forEach((n) => { if (!isBlank(n.toJSON())) next.push(n); });
      const out = writeBack(baseOf("", []), next);
      // Mutation: `plainText` reads only the first paragraph of an item -> a
      // nested item is gone -> red.
      let at = 0;
      for (const word of words) {
        const i = out.text.indexOf(word, at);
        expect(i, `seed ${seed}: ${word} in ${JSON.stringify(out.text)}`).toBeGreaterThanOrEqual(at);
        at = i + word.length;
      }
    }
  });

  it("a nested item written by hand keeps both items", () => {
    const md = "- a\n- b\n";
    const base = baseOf(md, nodesOf(md));
    const json = mailMarkdown().parse(md);
    const [a, b] = json.content![0].content!;
    json.content![0].content = [{ type: "listItem", content: [a.content![0], { type: "bulletList", content: [b] }] }];
    const next: PMNode[] = [];
    PMNode.fromJSON(schema, json).forEach((n) => next.push(n));
    const out = writeBack(base, next);
    // Mutation: the old `plainText` wrote only "- a" -> red.
    expect(out.text).toBe("- a\n  - b\n");
    expect(survives(out.text)).toBe(false);
  });
});
