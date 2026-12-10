/**
 * FORGE-W4 (task 5993): the card that starts a coding agent shows each name
 * whole, and it shows the exact text that the agent gets.
 *
 * The two bodies come from the tool itself: `tests/unit/test_start_agent_tool.py`
 * (`test_the_client_draws_the_cards_of_this_tool`) holds the fixture. Before fix
 * round 1, a new task title of 121 to 200 characters drew as a task pill, which
 * is one line and cuts.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import ConfirmationCard, { parseCardBody } from "@/components/ConfirmationCard";
import { CARD_FIELDS, cardKey, fieldSpec } from "@/lib/cardFields";
import { unfenced } from "@/lib/fencedText";

interface Card { title: string; detail: string; context: string; sent: string }
const CARDS: Record<string, Card> = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../tests/fixtures/start_agent_card.json"), "utf-8"),
);
/** The text of some markup, as a person reads it. */
const words = (html: string) =>
  html.replace(/<[^>]*>/g, "").replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, "&");

describe.each(Object.entries(CARDS))("the start card: %s", (name, card) => {
  const body = parseCardBody(card.context);
  const html = renderToStaticMarkup(
    createElement(ConfirmationCard, {
      title: card.title, detail: card.detail, context: card.context, fenced: true,
      onApprove: () => {}, onReject: () => {},
    }),
  );
  const rows = html.slice(html.indexOf("<dl"), html.indexOf("</dl>"));

  it("draws rows, and not a block of text", () => {
    expect(body.text).toBeUndefined();
    expect(body.fields.map((f) => f.key)).toContain(name === "task" ? "on task" : "new task");
    expect(rows).not.toBe("");
  });

  // Mutation caught: `kind: "task"` back on `new task`, or a key with a pill.
  it("draws each row as text, so no row is cut", () => {
    for (const field of body.fields) expect(fieldSpec(field.key).kind, field.key).toBeUndefined();
    expect(rows).not.toMatch(/\btruncate\b|line-clamp|text-ellipsis|overflow-hidden/);
    for (const field of body.fields.filter((f) => !f.values)) {
      expect(words(rows), field.key).toContain(unfenced(field.value));
    }
  });

  it("has a label for each row", () => {
    for (const field of body.fields) expect(CARD_FIELDS[cardKey(field.key)], field.key).toBeDefined();
    expect(body.fields.filter((f) => f.key.startsWith("instruction")).map((f) => f.label)).toEqual(["The agent gets"]);
  });

  // Mutation caught: the first line of the text left off the card.
  it("shows the exact text that the agent gets, line by line", () => {
    const text = body.fields.find((f) => f.key === "instruction 1");
    expect(text?.values?.map(unfenced).join("\n")).toBe(card.sent);
    const lines = [...rows.matchAll(/<li\b[^>]*>(.*?)<\/li>/g)].map((m) => words(m[1]));
    expect(lines.join("\n")).toBe(card.sent);
  });

  it("says that the assistant wrote the text", () => {
    expect(words(rows)).toContain("Who wrote itThe assistant wrote this. The agent runs it on Machine");
    expect(words(rows)).toContain("with your sign-ins.");
  });
});
