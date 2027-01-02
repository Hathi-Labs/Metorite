/**
 * A confirmation card's fields, as a member reads them (owner reports,
 * 2026-10-07). `cardFields.ts` is the one key → label map; the Python fakes
 * read it too (`tests/unit/_card_words.py`). Each rule names its mutation.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import CardFieldValue, { ValueElement } from "@/components/CardFieldValue";
import ConfirmationCard, { parseCardBody, runKey } from "@/components/ConfirmationCard";
import {
  CARD_FIELDS,
  cardKey,
  fieldSpec,
  formatCardDate,
  formatMinutes,
  parseFieldValue,
  repeatsLine,
} from "@/lib/cardFields";
import { categoricalAccent } from "@/lib/categorical";

/** The words a member sees: the markup with every tag (and attribute) removed. */
const visible = (html: string) => html.replace(/<[^>]*>/g, " ");

const card = (props: Record<string, unknown>) =>
  renderToStaticMarkup(
    createElement(ConfirmationCard, { title: "", fenced: true, onApprove: () => {}, onReject: () => {}, ...props } as never),
  );

describe("the map", () => {
  // Mutation caught: a label that is the raw key again.
  it("every label is product words, never a wire key", () => {
    for (const [key, spec] of Object.entries(CARD_FIELDS)) {
      expect(spec.label, key).not.toMatch(/_/);
      expect(spec.label.charAt(0), key).toBe(spec.label.charAt(0).toUpperCase());
    }
  });

  it("reads numbered keys, custom fields, and an unknown key as words", () => {
    expect(cardKey("task 12")).toBe("task N");
    expect(fieldSpec("task 3").kind).toBe("task");
    expect(fieldSpec("field Cost centre").label).toBe("Cost centre");
    expect(fieldSpec("tags_add")).toMatchObject({ label: "Add tags", kind: "tag" });
    expect(fieldSpec("some_new_key").label).toBe("Some new key");
  });

  // MCP-P1b-1 re-review P1. A key from agent data may name a member of
  // `Object.prototype`. The map lookup read the prototype chain, so the spec
  // was a function with no label, and the card threw on `.trim()`.
  // Mutation caught: read CARD_FIELDS with a bare index again.
  it.each(["constructor", "toString", "valueOf", "hasOwnProperty", "__proto__", "isPrototypeOf"])(
    "reads the key %s as words, never as a member of Object.prototype",
    (key) => {
      const spec = fieldSpec(key);
      expect(typeof spec.label).toBe("string");
      expect(spec.label.trim().length).toBeGreaterThan(0);
      expect(spec.kind).toBeUndefined();
      expect(typeof fieldSpec(`field ${key}`).label).toBe("string");
      expect(cardKey(key)).toBe(key);
    },
  );

  it("reads `__proto__` as the word Proto", () => {
    expect(fieldSpec("__proto__").label).toBe("Proto");
  });
});

describe("a value", () => {
  it("splits a change at the arrow outside the marks", () => {
    const v = parseFieldValue("«a → b» → «c»");
    expect(v.before).toEqual([{ text: "a → b", named: true }]);
    expect(v.after).toEqual([{ text: "c", named: true }]);
  });

  it("reads a fenced list, a Python list and None", () => {
    expect(parseFieldValue("«q4», «Bug»", true).after.map((i) => i.text)).toEqual(["q4", "Bug"]);
    expect(parseFieldValue("['urgent', 'p0']", true).after.map((i) => i.text)).toEqual(["urgent", "p0"]);
    expect(parseFieldValue("None → 30").before).toEqual([{ text: "None", named: false }]);
  });

  it("formats a date by hand and a duration", () => {
    expect(formatCardDate("2026-10-07")).toBe("7 Oct 2026");
    expect(formatCardDate("2026-10-07T14:05:00+00:00")).toBe("7 Oct 2026, 14:05");
    expect(formatCardDate("cleared")).toBe("cleared");
    expect(formatMinutes("90")).toBe("1 h 30 min");
  });

  it("knows when a field only repeats a line", () => {
    expect(repeatsLine("4 tasks changed", [undefined, "4 tasks  changed"])).toBe(true);
    expect(repeatsLine("#7 «x»", ["#7 x"])).toBe(true);
    expect(repeatsLine("other", ["4 tasks"])).toBe(false);
  });
});

describe("screenshot A: the batch card", () => {
  const html = card({
    title: "Create 8 tasks in «Email Application»?",
    detail: "one batch in «Email Application» · untick a task to leave it out",
    rows: [{ id: "r1", label: "Draft the spec", hint: "nobody assigned · due 9 Oct 2026", checked: true }],
  });

  // Mutation caught: `{summary}` drawn as text again.
  it("shows no mark, and the project as a quiet emphasis", () => {
    expect(html).not.toContain("«");
    expect(html).not.toContain("»");
    expect(html).toContain('aria-label="Create 8 tasks in Email Application?"');
    expect(html).toMatch(/data-fenced-name[^>]*>Email Application<\/span>/);
  });
});

describe("the bulk card (owner's second screenshot)", () => {
  const LONG = "Fix the conversation view when the thread is very long and wraps";
  const html = card({
    title: "Change 4 tasks at once?",
    detail: "one change across 4 tasks",
    context: [
      "This change is recorded as yours, made through the Projects assistant.",
      "impact: one change across 4 tasks",
      "tags_add: «Bug»",
      "status: «Done»",
      "due_at: «2026-10-09»",
      "subtasks: «stay as they are, unless you ask for them too»",
      "task 1: #28 «Fix Inbox Cleaner 'Keep Approved' doing nothing»",
      "task 2: #29 «Ship it»",
      `task 3: #30 «${LONG}»`,
    ].join("\n"),
  });

  // Mutation caught: the raw key as the label (`label(key)` humanised).
  it("labels each key in product words, and no raw key shows", () => {
    expect(visible(html)).not.toContain("tags_add");
    expect(visible(html)).not.toContain("due_at");
    expect(html).toContain(">Add tags<");
    expect(html).toContain(">Due<");
  });

  // Mutation caught: dropping the dedupe (`withoutRepeats`).
  it("does not repeat the detail as an Impact row", () => {
    expect(html).not.toContain(">Impact<");
  });

  // Mutation caught: kind ignored, every value drawn as text.
  it("draws a tag as its pill, a status as its chip and a date formatted", () => {
    expect(html).toContain(categoricalAccent("Bug").chip);
    expect(html).toContain("9 Oct 2026");
    expect(visible(html)).not.toContain("2026-10-09");
    expect(html).toMatch(/Done/);
  });

  // Mutation caught: one "Task 1"/"Task 2" row each, or a title cut in the text.
  it("lists the tasks as one Tasks field of task pills, with each title whole", () => {
    expect(html).toContain(">Tasks<");
    expect(html).not.toContain(">Task 1<");
    expect(html).toContain("#28");
    expect(html).toContain(LONG);
    expect(html).not.toContain("«");
  });
});

describe("review round 1", () => {
  // Mutation caught: grouping every key with a digit (the Budget label was lost).
  it("keeps two custom fields apart, and groups only a word then a number", () => {
    const body = parseCardBody(
      "This change is recorded as yours.\nfield Budget: «10000»\nfield Q3 target: «2026-12-31»\nfield Phase 2: «yes»",
    );
    expect(body.fields.map((f) => f.label)).toEqual(["Budget", "Q3 target", "Phase 2"]);
    expect(body.fields.every((f) => f.values === undefined)).toBe(true);
    expect(runKey("task 12")).toBe("task");
    expect(runKey("source 2")).toBe("source");
    expect(runKey("field Q3 target")).toBe("");
  });

  // Mutation caught: drawing an unfenced card (an email) through FencedText.
  it("shows a card the server did not fence exactly as it will be sent", () => {
    const html = card({
      fenced: false,
      title: "Send this email?",
      detail: "To a@b.io · Subject: «Devis» final",
      context: "Il a dit « oui ».\nMerci",
    });
    expect(html).toContain("«Devis»");
    expect(html).toContain("Il a dit « oui ».");
    expect(html).not.toContain("data-fenced-name");
  });

  it("keeps an unfenced date as written", () => {
    const html = card({ fenced: false, title: "Log this?", context: "due: 2026-10-08\nstage: Won" });
    expect(html).toContain("2026-10-08");
  });
});

describe("the one-card batches (file_tasks, link_tasks_batch, 2026-10-18)", () => {
  // Mutation caught: a run of "cannot move" rows read as "Cannot moves".
  it("names a run of numbered keys by its own plural when it has one", () => {
    const body = parseCardBody(
      "This change is recorded as yours.\n" +
        "destination 1: «Website» · 2 tasks\ndestination 2: «Ops» · 1 task\n" +
        "cannot move 1: #12 «Order the nozzle»: needs «Cost centre»\n" +
        "cannot move 2: task «a9»: not found, or not visible to you",
    );
    expect(body.fields.map((f) => f.label)).toEqual(["Destinations", "Cannot move"]);
    expect(body.fields.map((f) => f.values?.length)).toEqual([2, 2]);
  });
});

describe("the plan cards of the CRM Field mapping (task 3953)", () => {
  // Mutation caught: the key "field 1" read as a custom field called "1".
  it("draws the rules of a plan as one Rules row, and its other items as Plan items", () => {
    expect(cardKey("rule 1")).toBe("rule N");
    expect(fieldSpec("rule 1").label).toBe("Rule");
    expect(runKey("rule 2")).toBe("rule");
    const body = parseCardBody(
      "This approves a new version of the field mapping.\n" +
        "state: draft → approved\n" +
        "rule 1: Deal «Segment» goes to the column «description»\n" +
        "rule 2: Deal «Region» leaves the plan\n" +
        "plan item 1: the slot «deals» moves from the module «A» to «B»",
    );
    expect(body.fields.map((f) => f.label)).toEqual(["State", "Rules", "Plan item"]);
    expect(body.fields.map((f) => f.values?.length)).toEqual([undefined, 2, undefined]);
  });
});

describe("the cards of the CRM setup questions (task 3955)", () => {
  // Mutation caught: drop "best guess N" and the batch reads "Best guess 1", "Best guess 2".
  it("draws a batch as one Best guesses row, and names what an answer changes", () => {
    expect(cardKey("best guess 3")).toBe("best guess N");
    expect(runKey("best guess 2")).toBe("best guess");
    expect(fieldSpec("what changes").label).toBe("What changes");
    const body = parseCardBody(
      "This answer is for the whole organization.\n" +
        "best guess 1: Totals of «Invoices» now use «Grand Total».\n" +
        "best guess 2: «Payments» is now a module of the purpose «Payment received».",
    );
    expect(body.fields.map((f) => f.label)).toEqual(["Best guesses"]);
    expect(body.fields.map((f) => f.values?.length)).toEqual([2]);
  });
});

describe("the cards of a change, an Undo and a clear of a CRM question (P-3e, task 3955)", () => {
  // Mutation caught: drop a line of CARD_FIELDS and the key reads as raw words.
  it("names the answer now, the new answer and the member's own pick", () => {
    expect(fieldSpec("in use now").label).toBe("In use now");
    expect(fieldSpec("new answer").label).toBe("New answer");
    expect(fieldSpec("your pick").label).toBe("Your pick");
    const body = parseCardBody(
      "This changes an answer for the whole organization.\n" +
        "in use now: «Grand Total», set by «Veena Rao»\n" +
        "new answer: «Sub Total»",
    );
    expect(body.fields.map((f) => f.label)).toEqual(["In use now", "New answer"]);
  });
});

describe("the color kind (PJP-1)", () => {
  it("the one `color` key draws a swatch for status, tag and type cards alike", () => {
    expect(fieldSpec("color").kind).toBe("color");
    const html = renderToStaticMarkup(
      createElement(ValueElement, { item: { text: "#6366F1", named: true }, kind: "color" }),
    );
    expect(visible(html)).toContain("Blue");
    expect(html).toContain("bg-info");
  });

  it("draws a hue name as its swatch, and a change as old swatch to new swatch", () => {
    const html = renderToStaticMarkup(
      createElement(CardFieldValue, { value: "«gray» → «green»", kind: "color" }),
    );
    expect(html.indexOf("Gray")).toBeLessThan(html.indexOf("Green"));
    expect(html).toContain("bg-success");
  });
});

describe("the cards of a share of an app (SHARE-3a-3b)", () => {
  // `test_studio_people_tool.py` holds the file equal to the text that the tool sends.
  const cards = JSON.parse(
    readFileSync(path.resolve(__dirname, "../../../../tests/fixtures/studio_people_cards.json"), "utf8"),
  ) as Record<string, { title: string; detail: string; context: string }>;

  // Mutation: drop the `person N` line of the map -> "Person 2s" -> red.
  it("draws three people as one list under People", () => {
    const body = parseCardBody(cards.roles.context);
    expect(body.text).toBeUndefined();
    expect(body.fields.map((f) => f.label)).toEqual(["App", "Version", "People", "Later versions", "End date", "Message"]);
    const people = body.fields.find((f) => f.label === "People");
    expect(people?.values).toHaveLength(3);
    expect(people?.values?.[2]).toContain("«Ben», «ben@acme.test». Has the app now through the team «Sales»");
  });

  it("each card draws as rows, and no label holds a number", () => {
    for (const [name, card] of Object.entries(cards)) {
      const body = parseCardBody(card.context);
      expect(body.text, name).toBeUndefined();
      for (const f of body.fields) expect(f.label).not.toMatch(/\d/);
    }
    expect(fieldSpec("Person 1").label).toBe("Person");
    expect(fieldSpec("Team 1").label).toBe("Team");
  });

  // SHARE-1c-3b. Mutation: drop the `Team N` or the `Opens N` line of the map -> "Team 2s" -> red.
  it("draws the card of a role with its teams as one list", () => {
    const body = parseCardBody(cards.give_role_team.context);
    expect(body.fields.map((f) => f.label)).toEqual([
      "App", "Version", "List", "Role", "Teams", "Everyone", "Later", "Opens", "Records", "Message"]);
    expect(body.fields.find((f) => f.label === "Teams")?.values).toHaveLength(2);
    expect(parseCardBody(cards.take_role.context).fields.map((f) => f.label)).toContain("People");
  });
});

describe("the cards of who can write code (J7-CHAT)", () => {
  // `test_studio_code_writers_tool.py` holds the file equal to the text that the tool sends.
  const cards = JSON.parse(
    readFileSync(path.resolve(__dirname, "../../../../tests/fixtures/studio_code_cards.json"), "utf8"),
  ) as Record<string, { title: string; detail: string; context: string }>;

  // Mutation: drop the `Group N` line of the map -> "Group 1" -> red.
  it("each card draws as rows, with the people and the groups by name", () => {
    for (const [name, card] of Object.entries(cards)) {
      const body = parseCardBody(card.context);
      expect(body.text, name).toBeUndefined();
      for (const f of body.fields) expect(f.label, name).not.toMatch(/\d/);
    }
    const add = parseCardBody(cards.add.context).fields;
    expect(add.map((f) => f.label)).toEqual(
      ["People", "Group", "Right", "Later", "List after", "Paused"]);
    expect(add[0].values).toHaveLength(2);
    expect(fieldSpec("Group 1").label).toBe("Group");
  });
});
