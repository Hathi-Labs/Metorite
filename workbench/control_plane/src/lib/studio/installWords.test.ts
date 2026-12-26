/**
 * STU-UX-1 fence (task 5592): the plain words of the install dialog (`installWords.ts`), dark behind
 * `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task 5554). The words of the panel of before stay in
 * `installConsent.test.ts`, unchanged.
 *
 * Mutation 1: map the keys through a fixed list in `sectionsOf`. "draws a key that it does not know" turns red.
 * Mutation 2: drop a row of `plainSummaryOf`. "says the Support desk in six plain rows" turns red.
 * Mutation 3: skip a leaf, such as the `min` of a rule, in `phraseOf`. "changes the words for each change of a term" turns red.
 * Mutation 4: drop a term from the detail. "shows each term that the app gets" turns red.
 * Mutation 5: show a set as its JSON text. "holds no brace, quote, key or count" turns red.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { type ConsentAnswer, namedApps, parseConsent, sectionsOf as rawSectionsOf } from "./installConsent";
import {
  emptyLineOf, labelOf, nameWords, parsed, phraseOf, pluralOf, plainSummaryOf, scopeTitle, sectionsOf, triggerLabel, wordsOf,
} from "./installWords";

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
    expect(added?.lines).toEqual([{ lead: null, text: "Name x, level high." }]);
  });
  it("says what the app does to the records of each object, one sentence for the same operations", () => {
    expect(wordsOf("reads", [{ object: "orders", ops: ["get", "list"] }, { object: "order_line", ops: ["get", "list"] }]))
      .toEqual(["Opens and looks through orders and order line records."]);
    expect(wordsOf("writes", [{ object: "ticket_reply", ops: ["create", "purge"] }])).toEqual(["Adds and runs purge on ticket reply records."]);
  });
  it("gives no line for an empty value", () => {
    expect(wordsOf("reads", [])).toEqual([]);
    expect(wordsOf("brand_new", { actions: [], mcp: [] })).toEqual(["Actions none.", "Mcp none."]);
    expect(wordsOf("run_as", null)).toEqual([]);
  });
  it("says the rules and layout in words, with no count and no fold", () => {
    const [row] = sectionsOf({ shapes: { fields: { "a.b": "{}", "a.c": "{\"type\":\"longText\"}" }, mode: "strict", gone: null } });
    expect(row.label).toBe("Rules and layout");
    expect(row.lines.map((l) => l.text)).toEqual(["A records hold the fields b and c (long text).", "Mode strict.", "Gone none."]);
    expect(row.detail).toBeUndefined();
    expect(sectionsOf({ shapes: {} })[0].lines).toEqual([]);
  });
  it("reads a JSON text with each number as its own text", () => {
    expect(phraseOf(parsed('{"min":1.0,"max":12345678901234567890,"to":null,"on":true}'))).toBe(
      "min 1.0, max 12345678901234567890, to none, on yes");
    expect(phraseOf(parsed("not json"))).toBe("not json");
    expect(phraseOf(parsed('{"__proto__":"x"}'))).toBe("proto x");
    expect([nameWords("crm.deal"), nameWords("multiSelect"), nameWords("mail.send"), nameWords("1.26"), nameWords("a-b")])
      .toEqual(["crm deal", "multi select", "mail send", "1.26", "a-b"]);
  });
});

/**
 * The consent of the Support desk of the owner, from the file that the Python fence reads too
 * (`test_studio_install_tool.py`), so the two twins hold one case and cannot drift.
 */
const CASES = JSON.parse(readFileSync(
  fileURLToPath(new URL("../../../../../tests/fixtures/install_words_cases.json", import.meta.url)), "utf8",
)) as {
  support_desk: Record<string, unknown>;
  support_desk_rows: Record<string, string[]>;
  shows_web: Record<string, string>;
  core_reads: { consent: Record<string, unknown>; reads: string[]; sends: string[] };
  core_writes: { consent: Record<string, unknown>; reads: string[]; changes: string[]; sends: string[] };
  exports: {
    wire: { consent: Record<string, unknown>; widens: string[]; apps: unknown };
    widens: string[]; reads: string[]; sees: string[]; detail: Record<string, string[]>; raw: [string, string, string][];
  };
  export_copy: { consent: Record<string, unknown>; sees: string[]; sends: string[]; detail: string[]; raw: [string, string, string][] };
  support_desk_detail: Record<string, string[]>;
  support_desk_screen_off: [string, string | null, string][];
};
export const SUPPORT_DESK = CASES.support_desk;

describe("plainSummaryOf (STU-UX-1)", () => {
  const rows = (c: Record<string, unknown>) => Object.fromEntries(plainSummaryOf(c).map((r) => [r.key, r.lines]));

  it("says the Support desk in six plain rows (the twin of `_plain_rows`)", () => {
    expect(plainSummaryOf(SUPPORT_DESK).map((r) => r.label)).toEqual(
      ["What it does", "What it reads", "What it changes", "Who sees it", "What it sends", "Where it runs"]);
    expect(rows(SUPPORT_DESK)).toEqual(CASES.support_desk_rows);
  });

  it("says what the app reads in CRM and Projects (BRAIN-8a, the twin of `_core_reads`)", () => {
    const found = rows(CASES.core_reads.consent);
    expect(found.reads).toEqual(CASES.core_reads.reads);
    expect(found.sends).toEqual(CASES.core_reads.sends);
  });

  it("says what the app changes in CRM and Projects, and never under what it sends (BRAIN-8c)", () => {
    const found = rows(CASES.core_writes.consent);
    expect(found.reads).toEqual(CASES.core_writes.reads);
    expect(found.changes).toEqual(CASES.core_writes.changes);
    expect(found.sends).toEqual(CASES.core_writes.sends);
  });

  it("says what the app reads of another app, and what other apps read of it (BRAIN-9a, the twin of `_wapp_reads`)", () => {
    const { wire, widens, reads, sees, detail } = CASES.exports;
    const read = namedApps(wire.consent, wire.widens, wire.apps);
    expect(read.widens).toEqual(widens);
    const found = rows(read.consent);
    expect(found.reads).toEqual(reads);
    expect(found.sees).toEqual(sees);
    expect(Object.fromEntries(sectionsOf(read.consent).map((s) => [s.key, s.lines.map((l) => l.text)]))).toEqual(detail);
  });

  // BRAIN-9c. Mutation: drop the copy line of `plainSummaryOf`, or the words of `exportLines` -> red.
  it("says that other apps can keep a copy, and who reads the copy then (the twin of `_wexports`)", () => {
    const { consent, sees, sends, detail } = CASES.export_copy;
    expect(rows(consent).sees).toEqual(sees);
    expect(rows(consent).sends).toEqual(sends);
    expect(sectionsOf(consent).map((s) => [s.key, s.lines.map((l) => l.text)])).toEqual([["exports", detail]]);
  });

  it("shows each term that the app gets: a scope, an access role, a package, an override and a timer rule", () => {
    const shown = sectionsOf(SUPPORT_DESK).flatMap((s) => [
      ...s.lines.map((l) => `${l.lead ?? ""} ${l.text}`), s.detail ?? ""]).join(" | ");
    for (const [what, token] of Object.entries(CASES.shows_web)) {
      expect(shown, what).toContain(token);
    }
  });

  it("gives a section to each key of the answer, so a key with a label always shows", () => {
    const sections = sectionsOf(SUPPORT_DESK);
    for (const key of Object.keys(SUPPORT_DESK)) {
      const found = sections.find((s) => s.key === key);
      expect(found, key).toBeDefined();
      expect(found?.label).toBe(labelOf(key));
    }
    expect(sectionsOf({ ...SUPPORT_DESK, brand_new_part: ["x"] }).at(-1)?.key).toBe("brand_new_part");
  });

  it("says a shared account is not the own access of each person", () => {
    const shared = rows({
      ...SUPPORT_DESK,
      connections: { providers: ["xero"], mcp_servers: [], needs: [{ name: "xero", as: "org", scopes: null }], unknown: [] },
    });
    expect(shared.runs).toEqual([
      "In each person's browser.", "Uses one shared account, not the access of each person, for: Xero."]);
    expect(shared.runs.join(" ")).not.toContain("with their own access");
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
    expect(labelled.changes).toEqual(["Adds and edits cases.", "Adds replies.", "Adds parts to the shell or to other apps."]);
  });

  it("makes plurals of the last word", () => {
    expect([pluralOf("ticket reply"), pluralOf("box"), pluralOf("day"), pluralOf("company")])
      .toEqual(["ticket replies", "boxes", "days", "companies"]);
  });
});

/** The whole detail as text: each label, then its sentences or its empty line. */
const detailText = (consent: Record<string, unknown>): string => sectionsOf(consent).flatMap((s) => [
  s.label, ...(s.lines.length > 0 ? s.lines.map((l) => l.text) : [emptyLineOf(s.key)])]).join("\n");

/** A number of `parsed`: an instance of its own class. A parsed map has no prototype, and an answer map has the plain one. */
const isNum = (v: unknown): v is { text: string } => !!v && typeof v === "object" && !Array.isArray(v)
  && ![null, Object.prototype].includes(Object.getPrototypeOf(v));

/** A value as a JSON text again, with each number as its own text (the inverse of `parsed`). */
function toJson(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(toJson).join(",")}]`;
  if (isNum(v)) return v.text;
  if (v && typeof v === "object") return `{${Object.entries(v).map(([k, x]) => `${JSON.stringify(k)}:${toJson(x)}`).join(",")}}`;
  return JSON.stringify(v);
}

/**
 * Each answer with one term changed, by a fixed rule: a text gains a letter, a number gains a digit,
 * a flag flips, a null becomes false, and a key gains a letter. A JSON text of the answer changes
 * inside, so a field key, a rule detail and an action id each change on their own.
 */
function mutants(v: unknown): unknown[] {
  if (typeof v === "string") {
    const inner = parsed(v);
    return inner === v ? [`${v}x`] : mutants(inner).map(toJson);
  }
  if (typeof v === "boolean") return [!v];
  if (v === null) return [false];
  if (Array.isArray(v)) return v.flatMap((x, i) => mutants(x).map((m) => v.map((y, j) => (j === i ? m : y))));
  if (isNum(v)) return [Object.assign(Object.create(Object.getPrototypeOf(v)) as object, { text: `${v.text}1` })];
  const entries = Object.entries(v as Record<string, unknown>);
  return entries.flatMap(([, x], i) => [
    Object.fromEntries(entries.map(([kk, y], j) => [j === i ? `${kk}x` : kk, y])),
    ...mutants(x).map((m) => Object.fromEntries(entries.map(([kk, y], j) => [kk, j === i ? m : y]))),
  ]);
}

describe("the detail in words (owner decision 2026-12-23)", () => {
  it("says the Support desk detail in the words of the Python twin (`_words_sections`)", () => {
    const shown = Object.fromEntries(sectionsOf(SUPPORT_DESK).map((s) => [s.key, s.lines.map((l) => l.text)]));
    expect(shown).toEqual(CASES.support_desk_detail);
    expect(sectionsOf(SUPPORT_DESK).every((s) => s.lines.every((l) => l.lead === null) && s.detail === undefined)).toBe(true);
  });

  it("changes the words for each change of a term, so no term hides (the lossless read)", () => {
    const base = detailText(SUPPORT_DESK);
    const all = mutants(SUPPORT_DESK) as Record<string, unknown>[];
    expect(all.length).toBeGreaterThan(150);
    for (const changed of all) {
      expect(detailText(changed), JSON.stringify(changed)).not.toBe(base);
    }
  });

  it("shows a hidden character of a JSON text as a visible escape (the twin of `test_a_hidden_character_inside_a_json_text_counts`)", () => {
    // The parse makes `\u200b` and `\u202e` real. The dialog must not draw a text that turns or hides,
    // so each shows as the escape of the approve screens (`showInvisible`).
    const [row] = sectionsOf({ shapes: {
      app: { id: '"a\\u200bb"' },
      rules: { ticket: { range: ['{"kind":"range","message":"\\u202eevil"}'] } },
    } });
    const text = row.lines.map((l) => l.text).join("\n");
    expect(text).toContain("The id of the app is a\\u200bb.");
    expect(text).toContain("message \\u202eevil");
    expect(text).not.toMatch(/[\u200b\u202e]/u);
    expect(plainSummaryOf(SUPPORT_DESK, "Answers\u202email")[0].lines).toEqual(["Answers\\u202email"]);
  });

  it("names the keys that the author wrote by their own names, never by the words of the consent", () => {
    // The action `close_it` with `set: {"open": false, "kind": "done"}` (canonical JSON, sorted keys).
    expect(wordsOf("shapes", { action_sets: { close_it: '{"kind":"done","open":false}' } }))
      .toEqual(["The action close it sets kind to done and open to no."]);
    const kind = wordsOf("shapes", { action_sets: { a: '{"kind":"done"}' } });
    expect(kind).toEqual(["The action a sets kind to done."]);
    expect(kind).not.toEqual(wordsOf("shapes", { action_sets: { a: '{"type":"done"}' } }));
    // A key of the consent answer itself keeps its words: the app kind reads as its type.
    expect(wordsOf("shapes", { app: { kind: "null" } })).toEqual(["The app has no type."]);
  });

  it("holds no brace, quote, key or count (the STU-UX-2 lint rule of the install detail)", () => {
    // STU-UX-2 (task 5593): no `{ } [ ] " _`, no `a.b` key with a letter on each side, and no count
    // line. A number such as 1.26 shows as it is.
    const text = detailText(SUPPORT_DESK);
    expect(text).not.toMatch(/[{}[\]"_]/);
    expect(text).not.toMatch(/\b[A-Za-z]\w*\.[A-Za-z]\w*/);
    expect(text).not.toMatch(/^\w[\w ]*: \d+$/m);
  });
});

describe("the panel of before (flag off)", () => {
  it("draws the Support desk byte for byte as before, with the counts and the raw fold", () => {
    const flat = rawSectionsOf(SUPPORT_DESK).flatMap((s) => [
      ...s.lines.map((l) => [s.label, l.lead, l.text]), ...(s.detail ? [[s.label, "detail", s.detail]] : [])]);
    expect(flat).toEqual(CASES.support_desk_screen_off);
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
