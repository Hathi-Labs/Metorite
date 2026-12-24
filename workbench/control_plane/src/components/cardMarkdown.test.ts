/**
 * The card of an answer to an agent question (task 4894). The body is the one
 * that `question_answers.py` sends. It drew as raw text: two fixed lines stood
 * above the rows, and the parser took one.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import CardFieldValue from "@/components/CardFieldValue";
import ConfirmationCard, { parseCardBody } from "@/components/ConfirmationCard";

const LEAD =
  "The answer goes on the task as a comment that everyone who can open the task reads. " +
  "The agent then reads it.";
const QUESTION = "**Approve the merge?**␞␞- **Head:** `0652b64`␞- **Tier:** HIGH";
const DETAIL = "«**Approve the merge?** - **Head:** `0652b64` - **Tier:** HIGH»";
const body = (note: string) =>
  `${note}\n${LEAD}\nagent question: «${QUESTION}»\nanswer: «Approve the merge»`;

describe("the card of an answer to a question", () => {
  it.each([
    "This change is recorded as yours, made through the Projects assistant.",
    "This change is recorded as yours.",
  ])("reads the rows under the note and its lead: %s", (note) => {
    const parsed = parseCardBody(body(note));
    expect(parsed.text).toBeUndefined();
    expect(parsed.fields.map((f) => f.key)).toEqual(["agent question", "answer"]);
    expect(parsed.notes).toEqual([note, LEAD]);
  });

  it("keeps any other two lines above rows as text", () => {
    expect(parseCardBody("Hello Priya,\nhere it is.\nDate: Friday").text).toBeDefined();
  });

  it("draws the question as Markdown, once, with no raw mark", () => {
    const html = renderToStaticMarkup(
      createElement(ConfirmationCard, {
        title: "Answer this agent question?",
        detail: DETAIL,
        context: body("This change is recorded as yours."),
        fenced: true,
        onApprove: () => {},
        onReject: () => {},
      }),
    );
    expect(html).toContain("<strong>Approve the merge?</strong>");
    expect(html.match(/<li>/g)).toHaveLength(2);
    expect(html.match(/Approve the merge\?/g)).toHaveLength(1);
    for (const raw of ["**", "␞", "«", "`"]) expect(html).not.toContain(raw);
  });

  const draw = (md: string) =>
    renderToStaticMarkup(createElement(CardFieldValue, { value: `«${md}»`, kind: "markdown" }));

  it.each([
    "Delete logs/** and tmp/** now?",
    "Set 2 ** 3 ** 4",
    "Is 2**8 more than 3**2?",
    "Delete logs/**/old and tmp/**/new?",
  ])("keeps a spaced mark: %s", (md) => {
    expect(draw(md)).toContain(md);
  });

  it.each([
    "Approve?\n\n[note]: https://x.example 'it also deletes the database'",
    "[a]: <it also deletes prod>",
    "Click [here](https://a.example \"it also deletes prod\")",
    "```sh rm -rf prod\nls\n```",
    "[safe](javascript:alert) [x](ftp://evil/x) [y](file:///etc)",
    "![x](https://attacker.example/p.png) <img src=q> <!-- hidden -->",
    "1. one\n7) seven\n> quoted\n| a | b |\n-\n##\n****",
  ])("draws every word of %j, and no link or image", (md) => {
    const html = draw(md);
    const shown = html
      .replace(/<[^>]+>/g, " ")
      .replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&quot;", '"')
      .replaceAll("&#x27;", "'").replaceAll("&amp;", "&");
    for (const word of md.split(/[\s`*]+/)) if (word) expect(shown).toContain(word);
    expect(html).not.toContain("<a ");
    expect(html).not.toContain("<img");
  });
});
