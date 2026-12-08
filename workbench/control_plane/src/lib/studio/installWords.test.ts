/**
 * STU-UX-1 fence (task 5592): the plain words of the install dialog (`installWords.ts`), dark behind
 * `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task 5554). The words of the panel of before stay in
 * `installConsent.test.ts`, unchanged.
 *
 * Mutation 1: map the keys through a fixed list in `sectionsOf`. "draws a key that it does not know" turns red.
 * Mutation 2: drop a row of `plainSummaryOf`. "says the Support desk in six plain rows" turns red.
 * Mutation 3: show the raw shapes. "gives the rules and layout one line" turns red.
 */
import { describe, expect, it } from "vitest";

import { type ConsentAnswer, parseConsent } from "./installConsent";
import { SHAPES_LINE, linesOf, pluralOf, plainSummaryOf, scopeTitle, sectionsOf, triggerLabel } from "./installWords";

const answer = (over: Record<string, unknown> = {}): Record<string, unknown> => ({
  scope_kind: "org", scope: "org", version: 2, installed_version: null,
  consent: {
    reads: [{ object: "orders", ops: ["get", "list"] }],
    writes: [],
    sends: { actions: ["slack.post"], mcp: [], app_workflows: [] },
    runtime: { kind: "none", packages: {} },
    sensitive_fields: [],
    run_as: null,
  },
  consent_hash: "a".repeat(64), widens: null, ...over,
});
const typed = (over: Record<string, unknown> = {}) => parseConsent(answer(over)) as ConsentAnswer;

describe("sectionsOf in words", () => {
  it("gives one section for each key, in the order of the answer", () => {
    expect(sectionsOf(typed().consent).map((s) => s.key)).toEqual(
      ["reads", "writes", "sends", "runtime", "sensitive_fields", "run_as"]);
  });
  it("draws a key that it does not know", () => {
    const sections = sectionsOf({ ...typed().consent, brand_new_part: [{ name: "x", level: "high" }] });
    const added = sections.find((s) => s.key === "brand_new_part");
    expect(added?.label).toBe("Brand new part");
    expect(added?.lines).toEqual([{ lead: "x", text: "level: high" }]);
  });
  it("leads a row with its object and says its ops in words", () => {
    expect(linesOf([{ object: "orders", ops: ["get", "list"] }])).toEqual([{ lead: "orders", text: "open, look through" }]);
    expect(linesOf([{ object: "ticket_reply", ops: ["create"] }])).toEqual([{ lead: "ticket reply", text: "add" }]);
  });
  it("gives no line for an empty value", () => {
    expect(linesOf([])).toEqual([]);
    expect(linesOf({ actions: [], mcp: [] })).toEqual([]);
    expect(linesOf(null)).toEqual([]);
  });
  it("names a nested map in words", () => {
    expect(linesOf({ runtime: { kind: "python", packages: { numpy: "1.2" } } })).toEqual(
      [{ lead: "Runtime", text: "Type: python, Libraries: (numpy: 1.2)" }]);
  });
  it("gives the rules and layout one line, with no raw JSON and no count", () => {
    const [row] = sectionsOf({ shapes: { fields: { "a.b": "{}", "a.c": "{}" }, mode: "strict", gone: null } });
    expect(row.label).toBe("Rules and layout");
    expect(row.lines).toEqual([{ lead: null, text: SHAPES_LINE }]);
    expect(sectionsOf({ shapes: {} })[0].lines).toEqual([]);
  });
});

/** The consent of the Support desk of the owner: two objects, one of them `ticket_reply`. The Python twin holds the same case. */
export const SUPPORT_DESK = {
  reads: [{ object: "ticket", ops: ["get", "list"] }, { object: "ticket_reply", ops: ["list"] }],
  writes: [{ object: "ticket", ops: ["create", "update"] }, { object: "ticket_reply", ops: ["create"] }],
  links: [],
  sends: { integrations: ["gmail"], mcp_tools: [], workflows: [], logic: [], door_ops: [], unknown: [], app_workflows: [] },
  connections: { providers: ["gmail"], mcp_servers: [], needs: [{ name: "gmail", as: "member", scopes: null }], unknown: [] },
  viewers: { roles: ["agent", "admin"], restricted: [], open: ["ticket", "ticket_reply"], access: {} },
  knowledge: [],
  hooks: { extends: null, contributes: [], slots: [], needs: [], overrides: [] },
  runtime: { kind: "none", packages: {} },
  sensitive_fields: [{ object: "ticket", field: "customer_email" }],
  unclassified: {},
  shapes: { app: { name: '"Support desk"' }, action_sets: { a: "{}" }, fields: { "ticket.subject": "{}" }, view_sources: { t: "{}" } },
  run_as: null,
};

describe("plainSummaryOf (STU-UX-1)", () => {
  const rows = (c: Record<string, unknown>) => Object.fromEntries(plainSummaryOf(c).map((r) => [r.key, r.lines]));

  it("says the Support desk in six plain rows (the twin of `_plain_rows`)", () => {
    expect(plainSummaryOf(SUPPORT_DESK).map((r) => r.label)).toEqual(
      ["What it does", "What it reads", "What it changes", "Who sees it", "What it sends", "Where it runs"]);
    expect(rows(SUPPORT_DESK)).toEqual({
      does: ["Keeps your tickets and replies."],
      reads: ["Tickets and Ticket replies."],
      changes: ["Adds and edits tickets.", "Adds replies."],
      sees: ["Everyone who opens the app sees: Tickets and Ticket replies.", "Marked private: customer email in tickets."],
      sends: ["Sends through: Gmail."],
      runs: ["In each person's browser, with their own access."],
    });
  });

  it("holds no snake_case id and none of the banned terms, in the summary or the detail", () => {
    const sectionText = sectionsOf(SUPPORT_DESK).flatMap((s) => [s.label, ...s.lines.flatMap((l) => [l.lead ?? "", l.text])]);
    const text = [...plainSummaryOf(SUPPORT_DESK).flatMap((r) => [r.label, ...r.lines]), ...sectionText].join("\n");
    expect(text).not.toMatch(/[a-z]+_[a-z]+/);
    for (const banned of ["ops:", "Kind", "Action sets", "View sources", "ticket_reply"]) {
      expect(text).not.toContain(banned);
    }
    // No count of an internal part either.
    expect(text).not.toMatch(/:\s*\d+\s*$/m);
  });

  it("reads a named member and a runtime as true sentences, never the fixed one", () => {
    const named = rows({ ...SUPPORT_DESK, run_as: "ann@x.test", runtime: { kind: "python", packages: {} } });
    expect(named.runs).toEqual([
      "In each person's browser.", "A run uses the access of ann@x.test, not of the person who starts it.",
      "Part of it runs as python code on a server.",
    ]);
  });

  it("lets no part drop out: hooks, an unknown part, a shared account and a restricted object show", () => {
    const wide = rows({
      ...SUPPORT_DESK,
      hooks: { extends: "crm", contributes: [], slots: [], needs: [], overrides: [] },
      unclassified: { brand_new: "{}" },
      viewers: { roles: [], restricted: ["ticket"], open: [], access: {} },
      connections: { providers: ["xero"], mcp_servers: [], needs: [{ name: "xero", as: "org", scopes: null }], unknown: [] },
    });
    expect(wide.changes).toContain("Adds parts to the shell or to other apps.");
    expect(wide.does).toContain("Has parts that this screen cannot describe: brand new.");
    expect(wide.sees[0]).toBe("Only some roles see: Tickets.");
    expect(wide.sends).toContain("Connects to: Xero.");
    expect(wide.sends).toContain("Uses one shared account for: Xero.");
  });

  it("says nothing leaves, and nothing changes, for an app that only reads", () => {
    const quiet = rows({ reads: [{ object: "visit", ops: ["list"] }], sends: {}, viewers: {}, runtime: { kind: "none" } });
    expect(quiet.changes).toEqual(["Nothing. It does not change records."]);
    expect(quiet.sends).toEqual(["Nothing leaves this app."]);
    expect(quiet.sees).toEqual(["Everyone who opens the app."]);
  });

  it("puts the purpose of the app first, and never lists the records as its purpose", () => {
    const does = plainSummaryOf(SUPPORT_DESK, " Answers customer mail. ")[0].lines;
    expect(does).toEqual(["Answers customer mail."]);
  });

  it("uses the label of an object when the manifest has one", () => {
    const labelled = Object.fromEntries(plainSummaryOf(SUPPORT_DESK, null, { ticket: "Case", ticket_reply: "Reply" })
      .map((r) => [r.key, r.lines]));
    expect(labelled.does).toEqual(["Keeps your cases and replies."]);
    expect(labelled.reads).toEqual(["Cases and Replies."]);
    expect(labelled.changes).toEqual(["Adds and edits cases.", "Adds replies."]);
  });

  it("makes plurals of the last word", () => {
    expect([pluralOf("ticket reply"), pluralOf("box"), pluralOf("day"), pluralOf("company")])
      .toEqual(["ticket replies", "boxes", "days", "companies"]);
  });
});

describe("the words of the button", () => {
  it("reads Install for the team, Installed ✓, and the words of a move", () => {
    expect(scopeTitle("org")).toBe("Install for the team");
    expect(triggerLabel(typed(), "org")).toBe("Install for the team");
    expect(triggerLabel(typed({ installed_version: 2, widens: [] }), "org")).toBe("Installed ✓");
    expect(triggerLabel(typed({ installed_version: 1, widens: [] }), "org")).toBe("Update for the team");
    expect(triggerLabel(typed({ installed_version: 1, widens: ["x"] }), "org")).toBe("Review the update");
    expect(triggerLabel(typed(), "group:ops")).toBe("Install for the group ops");
  });
});
