/**
 * The UX lint (task 5593, STU-UX-2): the fence of each rule of `UX_RUBRIC.md`,
 * of the fixtures, and of `project-docs/ux_ledger.md`.
 *
 * The rules live in `e2e/visual/uxRules.ts`, beside the rig that runs them on
 * each capture. This test lives under `src/` because the vitest include is
 * `src/**`. A test under `e2e/` would never run in CI.
 *
 * Each `describe` block below is the fence that the rubric names. Rename one
 * and the rubric test below fails, so the two cannot drift.
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ParentCrumb } from "@/components/TaskMeta";
import { EditableTaskTitle } from "@/components/TaskPanelHeader";
import type { ParentFact } from "@/lib/taskCard";

import {
  UX_RULES,
  decideAppFirst,
  decideCut,
  findDeveloperWords,
  findOldTaskWord,
  findRawId,
  lintBlocks,
  lintHtml,
  lintSnapshot,
  parseHtml,
  textOf,
  type UxBlock,
  type UxFinding,
} from "../../../e2e/visual/uxRules";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CP = path.resolve(HERE, "../../..");
const REPO = path.resolve(CP, "../..");
const FIXTURES = path.join(CP, "e2e/visual/ux-fixtures");

const read = (p: string) => fs.readFileSync(p, { encoding: "utf-8" });
const fixture = (name: string) => read(path.join(FIXTURES, name));
const rulesOf = (f: UxFinding[]) => [...new Set(f.map((x) => x.rule))].sort();
const only = (rule: string, html: string) => lintHtml(html, UX_RULES.filter((r) => r.id === rule));

describe("the snapshot parser", () => {
  it("reads tags, attributes, entities and void elements", () => {
    const root = parseHtml('<div class="a" data-x=1><p>One &amp; two<br>three</p><img src=x.png></div>');
    const div = root.children[0] as { tag: string; attrs: Record<string, string> };
    expect(div.tag).toBe("div");
    expect(div.attrs).toEqual({ class: "a", "data-x": "1" });
    expect(textOf(root)).toBe("One & two three");
  });

  it("drops comments, scripts, styles and hidden parts from the text", () => {
    const root = parseHtml('<!-- x_y --><script>a_b()</script><style>.c_d{}</style><p hidden>e_f</p><p aria-hidden="true">g_h</p><p>ok</p>');
    expect(textOf(root)).toBe("ok");
  });
});

describe("the install card of 2026-12-08", () => {
  const html = fixture("install-card.html");

  it("holds the four strings of the owner's capture", () => {
    const text = textOf(parseHtml(html));
    for (const s of ["ticket ops: aggregate, get, history, list", "Kind browser", "Action sets: 10", "Open ticket, ticket_reply"])
      expect(text).toContain(s);
  });

  it("fails the lint on U1, U2, U3, U4 and U8", () => {
    expect(rulesOf(lintHtml(html))).toEqual(["U1", "U2", "U3", "U4", "U8"]);
  });

  it("passes the lint when fixed as STU-UX-1 fixes it", () => {
    expect(lintHtml(fixture("install-card-fixed.html"))).toEqual([]);
  });
});

describe("U1", () => {
  it("flags a snake_case key, a dotted id and a colon id", () => {
    expect(findRawId("Open ticket, ticket_reply")).toBe("ticket_reply");
    expect(findRawId("Runs object:x.list now")).toBe("object:x.list");
    expect(findRawId("Reads ticket.list")).toBe("ticket.list");
    expect(findRawId("Shared with group:sales")).toBe("group:sales");
  });

  it("passes an email, a URL, a domain, a file name, a version and e.g.", () => {
    for (const ok of [
      "Mail ops_team@example.com today",
      "See https://example.com/a_b/c.d for more",
      "Open www.metorite.com/help",
      "Sign in at metorite.com",
      "Upload my_report.pdf or data_2026.csv",
      "Version 1.2.3 and v2.0.1",
      "Add a field, e.g. a date. Then save, i.e. press Enter.",
      "What time is it? 10:30 a.m. here.",
    ])
      expect(findRawId(ok), ok).toBeNull();
  });

  it("passes raw ids inside a code view, an editor or an opt-out", () => {
    expect(only("U1", "<pre>ticket_reply</pre><code>object:x.list</code>")).toEqual([]);
    expect(only("U1", '<div class="cm-editor"><span>ticket_reply</span></div>')).toEqual([]);
    expect(only("U1", "<div data-ux-ignore><span>ticket_reply</span></div>")).toEqual([]);
    expect(only("U1", "<p>ticket_reply</p>")).toHaveLength(1);
  });
});

describe("U2", () => {
  it("flags each raw term", () => {
    for (const bad of ["ticket ops: get", "Kind browser", "Action sets: 10", "View sources", "Edit the slug", "kind: browser", "The manifest says", "«ticket»", "Pair a local connector", "The registry name", "Pair it again", "Which agent has what", "Skill families", "Agent scope", "full injected tool context"])
      expect(only("U2", `<p>${bad}</p>`), bad).toHaveLength(1);
  });

  it("passes ordinary prose", () => {
    for (const ok of ["What kind of report do you want?", "Kind regards, the team", "A kind word", "Shops: open", "A manifesto", "The view shows your sources", "Be Kind to each other", "A pair of shoes", "Connect Tally from OFFICE-PC", "The airport is near", "Export the report", "Add an MCP server", "Port", "Agents of the insurance company", "A family business"])
      expect(only("U2", `<p>${ok}</p>`), ok).toEqual([]);
  });
});

describe("U3", () => {
  it("flags 3 rows that say None", () => {
    expect(only("U3", "<dl><dd>None</dd><dd>None yet</dd><dd>Hooks: None</dd></dl>")).toHaveLength(1);
  });

  it("passes 2 such rows, and a row that only starts with None", () => {
    expect(only("U3", "<ul><li>None</li><li>None yet</li><li>3 tasks</li></ul>")).toEqual([]);
    expect(only("U3", "<ul><li>None of these</li><li>None left here</li><li>None at all ok</li></ul>")).toEqual([]);
  });
});

describe("U4", () => {
  const b = (kind: UxBlock["kind"], order: number, top?: number): UxBlock => ({ kind, order, top, label: kind });

  it("decides on the layout when it has one", () => {
    expect(decideAppFirst([b("admin", 1, 100), b("app", 2, 500)], 900)).toMatch(/above/);
    expect(decideAppFirst([b("app", 1, 100), b("admin", 2, 500)], 900)).toBeNull();
    expect(decideAppFirst([b("admin", 1, 100), b("app", 2, 1200)], 900)).toMatch(/below the first viewport/);
  });

  it("decides on the document order with no layout", () => {
    expect(decideAppFirst([b("admin", 1), b("app", 2)])).toMatch(/before/);
    expect(decideAppFirst([b("app", 1), b("admin", 2)])).toBeNull();
  });

  it("passes a page with no app block, or with no admin block", () => {
    expect(decideAppFirst([b("admin", 1), b("admin", 2)])).toBeNull();
    expect(decideAppFirst([b("app", 1)])).toBeNull();
  });

  it("reads the data-ux marks before the heading words", () => {
    const marked = '<section data-ux="admin"><h2>Tickets</h2></section><section data-ux="app"><h2>Settings of the view</h2></section>';
    expect(only("U4", marked)).toHaveLength(1);
    const heading = "<section><h2>App settings</h2></section><section><h2>Open tickets</h2></section>";
    expect(only("U4", heading)).toHaveLength(1);
    expect(only("U4", `<div data-ux-page="admin">${heading}</div>`)).toEqual([]);
  });

  it("uses the boxes of a browser snapshot", () => {
    const root = parseHtml('<section data-ux="app"><h2>Tickets</h2></section><section data-ux="admin"><h2>About</h2></section>');
    const [app, admin] = root.children as { box?: { x: number; y: number; width: number; height: number } }[];
    app.box = { x: 0, y: 700, width: 100, height: 100 };
    admin.box = { x: 0, y: 80, width: 100, height: 100 };
    expect(lintSnapshot({ root, viewport: { width: 1440, height: 900 } }, UX_RULES.filter((r) => r.id === "U4"))).toHaveLength(1);
  });
});

describe("U5", () => {
  it("decides on data", () => {
    expect(decideCut({ text: "Customer Supp…", layoutCut: false, inkCut: true, allowed: false })).toBe(true);
    expect(decideCut({ text: "Customer Support", layoutCut: true, inkCut: false, allowed: false })).toBe(true);
    expect(decideCut({ text: "Customer Support", layoutCut: true, inkCut: false, allowed: true })).toBe(false);
    expect(decideCut({ text: "Customer Support", layoutCut: false, inkCut: false, allowed: false })).toBe(false);
    expect(decideCut({ text: "Billing Supp…", layoutCut: false, inkCut: true, allowed: false })).toBe(true);
  });

  it("passes progress words, a dialog label and a sentence", () => {
    for (const t of ["Loading…", "Saving the file...", "Save as…", "More…", "This is a long sentence that ends in a cut and is not a name…"])
      expect(decideCut({ text: t, layoutCut: false, inkCut: true, allowed: false }), t).toBe(false);
  });

  it("passes a cut in a table cell, a row or an allowed rail", () => {
    expect(only("U5", "<table><tr><td>Customer Supp…</td></tr></table>")).toEqual([]);
    expect(only("U5", '<div role="row"><span>Customer Supp…</span></div>')).toEqual([]);
    expect(only("U5", '<nav data-ux-truncate="ok"><span>Customer Supp…</span></nav>')).toEqual([]);
  });
});

describe("U6", () => {
  it("flags an error with no next step", () => {
    expect(only("U6", "<p>Could not save the task.</p>")).toHaveLength(1);
    expect(only("U6", '<div role="alert">The request failed.</div>')).toHaveLength(1);
  });

  it("passes a status chip or a column header of one word", () => {
    expect(only("U6", "<span>Failed</span>")).toEqual([]);
    expect(only("U6", "<table><tr><th>Error</th></tr></table>")).toEqual([]);
  });

  it("flags an error that starts with who failed", () => {
    expect(only("U6", "<p>We could not load your tasks.</p>")).toHaveLength(1);
  });

  it("passes an error that names what to do, in words or with a control", () => {
    expect(only("U6", "<p>Could not save the task. Try again.</p>")).toEqual([]);
    expect(only("U6", '<div role="alert">The request failed.<button>Retry</button></div>')).toEqual([]);
    expect(only("U6", '<div><p>Something went wrong.</p><a href="/x">Open the log</a></div>')).toEqual([]);
  });
});

describe("U7", () => {
  const p = (label: string, extra = "") => `<button data-variant="primary"${extra}>${label}</button>`;

  it("flags two primary buttons in one view", () => {
    expect(only("U7", p("Save") + p("Publish"))).toHaveLength(1);
  });

  it("passes one primary, a pressed toggle, and a dialog with its own primary", () => {
    expect(only("U7", p("Save") + '<button data-variant="secondary">Cancel</button>')).toEqual([]);
    expect(only("U7", p("Save") + p("Grid", ' aria-pressed="true"'))).toEqual([]);
    expect(only("U7", p("New") + `<div role="dialog">${p("Create")}</div>`)).toEqual([]);
  });
});

describe("U8", () => {
  it("flags a count of internal parts", () => {
    for (const bad of ["3 parts", "Has 10 fields", "Action sets: 10", "Objects: 4"])
      expect(only("U8", `<p>${bad}</p>`), bad).toHaveLength(1);
  });

  it("passes plain counts and a count with names", () => {
    for (const ok of ["3 tickets", "10 fields: Name, Email and 8 more", "42 tasks"])
      expect(only("U8", `<p>${ok}</p>`), ok).toEqual([]);
  });
});

describe("U9", () => {
  it("flags two Recommended marks in one choice, and one label that says it twice", () => {
    expect(only("U9", fixture("recommended-twice.html"))).toHaveLength(1);
    expect(only("U9", "<p>Blank (Recommended) (Recommended)</p>")).toHaveLength(1);
  });

  it("passes one mark in each of two choices", () => {
    const html = '<fieldset><label>A (Recommended)</label><label>B</label></fieldset><fieldset><label>C (Recommended)</label></fieldset>';
    expect(only("U9", html)).toEqual([]);
  });
});

describe("U10", () => {
  it("flags 3 receipts bunched after the reply", () => {
    expect(only("U10", fixture("receipts-bunched.html"))).toHaveLength(1);
  });

  it("passes receipts beside their steps", () => {
    const html = '<div><p>Step one.</p><div data-ux="receipt">Changed the form</div><p>Step two.</p><div data-ux="receipt">Saved</div><div data-ux="receipt">Opened the view</div></div>';
    expect(only("U10", html)).toEqual([]);
  });
});

describe("U11", () => {
  it("flags a receipt that names a tool", () => {
    expect(only("U11", "<li>Used studio patch</li>")).toHaveLength(1);
    expect(only("U11", "<li>Called ticket list</li>")).toHaveLength(1);
  });

  it("passes a receipt that says what happened", () => {
    for (const ok of ["Used the calendar", "Changed the ticket form", "Used your template", "Used by 3 agents", "Used by marketing", "Used storage", "Ran out", "Called yesterday"])
      expect(only("U11", `<li>${ok}</li>`), ok).toEqual([]);
  });
});

describe("U12", () => {
  it("flags the red box of the owner's capture", () => {
    expect(only("U12", fixture("developer-words.html"))).toHaveLength(1);
  });

  it("flags each phrase for a builder or a model", () => {
    for (const bad of [
      "The door refused the call",
      "Read its reason and try a new call",
      "Set based_on to the source",
      "Enter the package id",
      "Refresh the page and type continue",
    ])
      expect(findDeveloperWords(bad), bad).not.toBeNull();
  });

  it("passes ordinary member copy", () => {
    for (const ok of ["Door 4", "Call Asha", "Close the door", "Call us on Monday", "Read the reason in the note", "Refresh the page", "Type continue to the next step", "The package arrived"])
      expect(findDeveloperWords(ok), ok).toBeNull();
  });
});

describe("U13", () => {
  it("flags a field with an icon over it and no room for the icon", () => {
    expect(only("U13", fixture("icon-over-field-text.html"))).toHaveLength(1);
    expect(only("U13", '<div class="relative"><span data-icon="search" class="absolute left-3"></span><input class="px-3" /></div>')).toHaveLength(1);
  });

  it("passes a field with pl-7 or more, ps-8, or no icon", () => {
    expect(only("U13", fixture("icon-over-field-text-fixed.html"))).toEqual([]);
    expect(only("U13", '<div class="relative"><svg class="absolute left-2"></svg><input class="ps-8" /></div>')).toEqual([]);
    expect(only("U13", '<div class="relative"><svg class="absolute right-2"></svg><input class="px-2.5" /></div>')).toEqual([]);
    expect(only("U13", '<div class="relative"><input class="px-2.5" /></div>')).toEqual([]);
  });

  it("compares the icon with the padding of the field when the snapshot has boxes", () => {
    const html = '<div class="relative"><svg class="absolute left-2"></svg><input class="pl-8" /></div>';
    const make = (padLeft: number) => {
      const root = parseHtml(html);
      const wrap = root.children[0] as { children: { box?: unknown; padLeft?: number }[] };
      wrap.children[0].box = { x: 8, y: 8, width: 16, height: 16 };
      wrap.children[1].box = { x: 0, y: 0, width: 200, height: 32 };
      wrap.children[1].padLeft = padLeft;
      return { root };
    };
    const u13 = UX_RULES.filter((r) => r.id === "U13");
    expect(lintSnapshot(make(10), u13)).toHaveLength(1);
    expect(lintSnapshot(make(32), u13)).toEqual([]);
  });
});

describe("U14", () => {
  it("flags a sidebar and a main in a flex-col container with no row rule", () => {
    expect(only("U14", fixture("sidebar-stacked.html"))).toHaveLength(1);
  });

  it("passes a container that is a row at some width, or a single column page", () => {
    expect(only("U14", fixture("sidebar-stacked-fixed.html"))).toEqual([]);
    expect(only("U14", '<div class="flex flex-row"><aside></aside><main></main></div>')).toEqual([]);
    expect(only("U14", '<div class="flex flex-col"><main></main></div>')).toEqual([]);
  });

  it("uses the boxes of a browser snapshot", () => {
    const root = parseHtml('<div class="flex"><nav></nav><main></main></div>');
    const div = root.children[0] as { children: { box?: unknown }[] };
    div.children[0].box = { x: 0, y: 0, width: 224, height: 100 };
    div.children[1].box = { x: 0, y: 100, width: 224, height: 400 };
    const u14 = UX_RULES.filter((r) => r.id === "U14");
    expect(lintSnapshot({ root, viewport: { width: 1440, height: 900 } }, u14)).toHaveLength(1);
    expect(lintSnapshot({ root, viewport: { width: 390, height: 800 } }, u14)).toEqual([]);
  });
});

describe("U15", () => {
  it("flags text under 12 px in a class or a style", () => {
    expect(only("U15", fixture("small-text-dropdown.html")).length).toBeGreaterThanOrEqual(2);
    expect(only("U15", '<p class="mb-1 text-[10px] text-muted-foreground">Help</p>')).toHaveLength(1);
    expect(only("U15", '<p style="font-size: 11px">Help</p>')).toHaveLength(1);
  });

  it("passes 12 px and up, and an element with no text of its own", () => {
    expect(only("U15", '<p class="text-xs">Help</p>')).toEqual([]);
    expect(only("U15", '<p class="text-[12px]">Help</p>')).toEqual([]);
    expect(only("U15", '<div class="text-[10px]"><p class="text-sm">Help</p></div>')).toEqual([]);
  });
});

describe("U16", () => {
  const u16 = UX_RULES.filter((r) => r.id === "U16");

  it("flags each GTD word of the old inbox", () => {
    const found = only("U16", fixture("plain-words.html")).map((f) => findOldTaskWord(f.evidence)?.toLowerCase());
    expect(found).toEqual(["tickler", "mind sweep", "someday", "clarify", "re-clarify", "actionable", "waiting for", "next physical", "next action", "trigger list", "un-snooze"]);
  });

  it("passes a title that a member wrote, and a chat answer", () => {
    const title = "Clarify the renewal terms with the landlord";
    expect(only("U16", `<p>${title}</p>`)).toHaveLength(1);
    expect(only("U16", `<p data-ux="member">${title}</p>`)).toEqual([]);
    expect(only("U16", `<button data-ux="member"><span>${title}</span></button>`)).toEqual([]);
    expect(only("U16", `<div class="cc-prose text-sm"><p>${title}</p></div>`)).toEqual([]);
  });

  it("marks each member title of the list, the table, the timeline and the task panel", () => {
    const dir = path.join(CP, "src/app/projects/components");
    for (const [file, least] of [["TaskList.tsx", 2], ["TableView.tsx", 1], ["TimelineView.tsx", 3], ["RelationsBlock.tsx", 1]] as const) {
      const src = read(path.join(dir, file));
      const marked = [...src.matchAll(/data-ux="member"[^>]*>\s*\{(?:row\.)?(?:task|child)\.title\}/g)];
      expect(marked.length, file).toBeGreaterThanOrEqual(least);
      // A title that is drawn as text, and not as an attribute, has the mark.
      const drawn = [...src.matchAll(/(?:>|^)\s*\{(?:row\.)?(?:task|child)\.title\}/gm)];
      expect(drawn.length, file).toBe(marked.length);
      // The mark sits on the words only, so a label beside a title is still read.
      expect(src, file).not.toMatch(/data-ux="member"\s+className="flex /);
    }
  });

  it("reads the panel title and the parent line as member text, and the hidden parent as ours", () => {
    const title = "Clarify the renewal terms";
    const h = createElement;
    const panel = renderToStaticMarkup(h(EditableTaskTitle, { value: title, onSave: () => {} }));
    const crumb = renderToStaticMarkup(h(ParentCrumb, { parent: { id: "p", ref: "#7", title } as ParentFact }));
    const hidden = renderToStaticMarkup(h(ParentCrumb, { parent: { id: "p", hidden: true } as ParentFact }));
    for (const html of [panel, crumb]) {
      expect(html).toContain("Clarify");
      expect(only("U16", html)).toEqual([]);
    }
    expect(hidden).not.toContain("data-ux");
  });

  it("passes the plain words, and the plain use of waiting", () => {
    for (const ok of ["To sort", "Sort now", "Maybe later", "Waiting on someone", "Waiting for your approval", "Waiting for a person", "Take action", "Comes back on a date"])
      expect(findOldTaskWord(ok), ok).toBeNull();
  });

  it("reads the task pages only, when the snapshot has a path", () => {
    const root = parseHtml("<p>Clarify next</p>");
    for (const path of ["/", "/projects", "/tasks", "/calendar", "/chat/abc"]) expect(lintSnapshot({ root, path }, u16), path).toHaveLength(1);
    for (const path of ["/crm", "/email", "/projectsx"]) expect(lintSnapshot({ root, path }, u16), path).toEqual([]);
  });
});

describe("the UX_LINT switch", () => {
  const f = (rank: UxFinding["rank"]): UxFinding => ({ rule: "U1", rank, message: "", evidence: "", where: "" });

  it("warns by default, and fails on P0 or P1 only with UX_LINT=fail", () => {
    expect(lintBlocks([f("P1")], undefined)).toBe(false);
    expect(lintBlocks([f("P1")], "warn")).toBe(false);
    expect(lintBlocks([f("P1")], "fail")).toBe(true);
    expect(lintBlocks([f("P0")], "FAIL")).toBe(true);
    expect(lintBlocks([f("P2"), f("P3")], "fail")).toBe(false);
  });
});

describe("the rubric", () => {
  const rubric = read(path.join(CP, "UX_RUBRIC.md"));
  const rows = new Map(
    [...rubric.matchAll(/^\| (U\d+|J\d+) \|(.*)\|$/gm)].map((m) => [m[1], m[2].split("|").map((c) => c.trim())]),
  );
  const thisFile = read(fileURLToPath(import.meta.url));

  it("has a row for each rule, with the same rank, and names its describe block", () => {
    for (const r of UX_RULES) {
      const row = rows.get(r.id);
      expect(row, `UX_RUBRIC.md has no row for ${r.id}`).toBeDefined();
      expect(row![2], r.id).toBe(r.rank);
      expect(row![3], r.id).toBe(`\`uxLint.test.ts\` › ${r.id}`);
      expect(thisFile).toContain(`describe("${r.id}", `);
    }
  });

  it("names no rule that the lint does not have, and marks each judgement line advisory", () => {
    const ids = new Set(UX_RULES.map((r) => r.id));
    for (const [id, row] of rows) {
      if (id.startsWith("U")) expect(ids.has(id), id).toBe(true);
      else expect(row[3], id).toBe("advisory");
      expect(row[2], id).toMatch(/^P[0-3]$/);
    }
  });
});

describe("the UX ledger", () => {
  const ledger = read(path.join(REPO, "project-docs/ux_ledger.md"));
  const rows = [...ledger.matchAll(/^\| (\d{4}-\d{2}-\d{2}) \|([^|]+)\|([^|]+)\| `([^`]+)` \|$/gm)].map((m) => ({
    date: m[1],
    rules: m[3].split(",").map((s) => s.trim()),
    fixture: m[4],
  }));

  it("has the six seeded rows", () => {
    expect(rows.length).toBeGreaterThanOrEqual(6);
    // A row in a wrong format must not drop out of the checks below.
    expect(rows.length).toBe(ledger.split("\n").filter((l) => /^\| *\d{4}/.test(l)).length);
  });

  it("names a fixture that exists, and the lint reports each named rule on it", () => {
    for (const row of rows) {
      const file = path.join(CP, row.fixture);
      expect(fs.existsSync(file), `${row.fixture} does not exist`).toBe(true);
      const found = rulesOf(lintHtml(read(file)));
      for (const rule of row.rules) expect(found, `${row.fixture} must fail on ${rule}`).toContain(rule);
    }
  });
});
