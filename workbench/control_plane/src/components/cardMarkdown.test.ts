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
  `${note}\n${LEAD}\nquestion: «${QUESTION}»\nanswer: «Approve the merge»`;

describe("the card of an answer to a question", () => {
  it.each([
    "This change is recorded as yours, made through the Projects assistant.",
    "This change is recorded as yours.",
  ])("reads the rows under the note and its lead: %s", (note) => {
    const parsed = parseCardBody(body(note));
    expect(parsed.text).toBeUndefined();
    expect(parsed.fields.map((f) => f.key)).toEqual(["question", "answer"]);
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

  it("shows the whole address of a link, and makes no link", () => {
    const html = draw("Read [the plan](https://attacker.example/x?y=1)");
    expect(html).toContain("the plan (https://attacker.example/x?y=1)");
    expect(html).not.toContain("<a ");
  });

  it("loads no remote image, and keeps HTML as text", () => {
    const html = draw('![x](https://attacker.example/p.png) <img src="https://attacker.example/q">');
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
  });
});
