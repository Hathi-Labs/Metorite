// The readable part of the approval card of a Studio change (task 6727, `external_agent_access.md` §19.5).
//
// The real requests come from the `data.ts` of the reference apps (`appRequestCases.ts`), so a change of the shape of a
// write reaches these tests. The attack cases hold the rule of D8: a member can see each value that they approve, and
// no text of the app or the agent passes for the words of the card.
//
// The datetimes read in the zone of the browser. `at` makes the expected text from the same clock, so each zone passes.
//
// Mutations, each one red here:
// - drop the `$` of `TECHNICAL`: "shows a value of one character more whole" fails;
// - do not count a technical value: "counts" fails in each real request;
// - take the label of `fieldSpec`: "makes a label from the key only" fails;
// - drop the quotes of `readsAsCard`: "puts a text that reads as the card in quotes" fails;
// - drop the numbers of `changeLabels`: "keeps two keys with one label apart" fails.
import { describe, expect, it } from "vitest";

import type { AppRequestCall } from "@/lib/appRequest";
import {
  changeLabels, isTechnical, readsAsCard, studioChange, technicalLine, type ChangeLine, type ChangeRow,
} from "@/lib/appRequestChange";
import {
  CLAIM, LINE_1, LINE_2, OPENING, PROOF_1, PROOF_2, PROOF_NEW, RECEIPT, SHIPMENT, changedCandidate, changedClaim, newClaim,
  secondDelivery, stockChange, studioRequest,
} from "@/lib/appRequestCases";
import { formatCardDate } from "@/lib/cardFields";

const UPPER = SHIPMENT.toUpperCase();

/** An instant as the card words it: the day and the clock of this browser. */
function at(iso: string): string {
  const d = new Date(iso);
  const two = (n: number) => String(n).padStart(2, "0");
  return formatCardDate(`${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`);
}

const isLine = (r: ChangeRow | ChangeLine): r is ChangeLine => "rows" in r;
/** One row as text: the label, then the words in angle brackets or the value. */
const flat = (r: ChangeRow): string => `${r.label}: ${r.words !== undefined ? `<${r.words}>` : r.list ? r.list.join(" | ") : r.value}`;
/** The readable part as text, one entry for each row, and each group with its rows. */
function read(call: AppRequestCall, files?: Parameters<typeof studioChange>[1]): unknown[] {
  return studioChange(call, files).rows.map((r) =>
    (isLine(r) ? [`${r.label} <${r.words}>`, ...(r.empty ? [`<${r.empty}>`] : []), ...r.rows.map(flat)] : flat(r)));
}
/** The call of an update of one record with this data. */
const update = (data: unknown): AppRequestCall => studioRequest("Visits", "object:visit.update", "Change a record of visit.", { id: SHIPMENT, data }).call;
const create = (data: unknown): AppRequestCall => studioRequest("Visits", "object:visit.create", "Add a record to visit.", { data }).call;
/** The address (the path, and the object with its verb) and the id of the record. */
const FRAME = 3;

describe("the real requests read in words", () => {
  it("a second delivery in Shipments: no id, no slot, and the counts", () => {
    const { call, card } = secondDelivery();
    const now = at("2026-12-24T10:15:42Z");
    expect(read(call, card.files)).toEqual([
      "Stage: delivered", "Receiver: Farah Shaikh", `Delivered at: ${now}`, "Event count: 3", `Last event at: ${now}`,
      "Files: <Empty list>",
      ["Events, line 1 <Adds a line>", "Kind: delivered", "Stage: delivered", `Happened at: ${now}`, "Author: Asha Kulkarni",
        "Author email: asha@example.in", `Saved at: ${now}`, "Position: 3", "Place: Nagpur", "Note: Left with the guard at gate 2.",
        "Receiver: Farah Shaikh"],
    ]);
    const change = studioChange(call, card.files);
    // The address, the record, `earlier_proof` (two ids in one text) and the slot of the line.
    expect(change.technical).toBe(FRAME + 2);
    expect(change.files.map((f) => [f.label, f.items?.length])).toEqual([["Proof", 3]]);
    const shown = JSON.stringify([change.rows, change.files]);
    for (const id of [SHIPMENT, PROOF_1, PROOF_2, PROOF_NEW, "studio/apps"]) expect(shown).not.toContain(id);
    // The fold holds the whole call, less the value of the file field, as each card shows it.
    const exact = change.exact.map((r) => r.value).join("\n");
    for (const text of [`${SHIPMENT}:3`, `${PROOF_1},${PROOF_2}`, "earlier_proof", "2026-12-24T10:15:42Z", "/studio/apps/", "object:shipment.update"]) {
      expect(exact).toContain(text);
    }
    expect(exact).not.toContain(PROOF_NEW);
  });

  it("a stock change in Spares", () => {
    const { call, card } = stockChange();
    const now = at("2026-12-24T10:15:42Z");
    expect(read(call, card.files)).toEqual([
      "On hand: 8", "Move count: 7", `Last move at: ${now}`,
      ["Moves, line 1 <Adds a line>", "Kind: out", "Quantity: 4", "Stock after: 8", "Author: Asha Kulkarni", "Author email: asha@example.in",
        `Moved at: ${now}`, "Position: 7", "Reason: Pump 3, job 118"],
      "Files: <Empty list>",
    ]);
    expect(studioChange(call).technical).toBe(FRAME + 1);
  });

  it("a new claim with three lines: each amount in its currency, and the file by its name", () => {
    const { call, card } = newClaim();
    const rows = read(call, card.files);
    expect(rows.slice(0, 9)).toEqual([
      "Number: EXP-0007", "Title: Site visit to Nagpur", "Claimant: Asha Kulkarni", "Claimant email: asha@example.in", "Team: Service",
      "Total: ₹5,652.50", "Line count: 3", "Status: submitted", "Submitted on: 24 Dec 2026",
    ]);
    expect(rows.slice(9)).toEqual([
      ["Lines, line 1 <Adds a line>", "Spent on: 21 Dec 2026", "Category: travel", "Amount: ₹1,840.00", "Reason: Train to Nagpur", "Position: 1"],
      ["Lines, line 2 <Adds a line>", "Spent on: 21 Dec 2026", "Category: stay", "Amount: ₹3,200.00", "Reason: One night, two people", "Position: 2"],
      ["Lines, line 3 <Adds a line>", "Spent on: 22 Dec 2026", "Category: meals", "Amount: ₹612.50", "Reason: Lunch with the customer", "Position: 3"],
    ]);
    // A create names no record, so only the address is technical.
    expect(studioChange(call, card.files).technical).toBe(2);
  });

  it("an edit of a claim: a cleared field, a changed line, a new line, and a line that the app marks as removed", () => {
    const { call, card } = changedClaim();
    const rows = read(call, card.files);
    expect(rows).toContain("Team: <Cleared>");
    expect(rows.slice(-3)).toEqual([
      ["Lines, line 1 <Changes a line>", "Spent on: 21 Dec 2026", "Category: travel", "Amount: ₹1,480.00", "Reason: Train to Nagpur", "Position: 1"],
      ["Lines, line 2 <Adds a line>", "Spent on: 22 Dec 2026", "Category: meals", "Amount: ₹450.00", "Reason: Lunch", "Position: 2"],
      ["Lines, line 3 <Changes a line>", "Removed: Yes"],
    ]);
    const change = studioChange(call, card.files);
    expect(change.technical).toBe(FRAME + 2);
    for (const id of [CLAIM, LINE_1, LINE_2, RECEIPT]) expect(JSON.stringify(change.rows)).not.toContain(id);
    expect(change.exact.map((r) => r.value).join("\n")).toContain(LINE_2);
  });

  it("a candidate with a relation: the card says that the record links, and counts the id", () => {
    const change = studioChange(changedCandidate().call);
    expect(change.rows).toContainEqual(expect.objectContaining({ label: "Opening", words: "Linked to 1 record" }));
    expect(change.rows).toContainEqual(expect.objectContaining({ label: "Phone", words: "Cleared" }));
    expect(change.technical).toBe(FRAME + 1);
    expect(JSON.stringify(change.rows)).not.toContain(OPENING);
  });
});

describe("the values", () => {
  it("reads each simple value in words, and a text whole", () => {
    const long = "word ".repeat(1000).trim();
    expect(read(update({ gone: null, on: true, off: false, n: -12.5, day: "2026-02-28", no_day: "2026-02-31", text: "a\nb", long })))
      .toEqual(["Gone: <Cleared>", "On: Yes", "Off: No", "N: -12.5", "Day: 28 Feb 2026", "No day: 2026-02-31", "Text: a\nb", `Long: ${long}`]);
  });

  it("says that a new record leaves a field empty, because nothing was there to clear", () => {
    expect(read(create({ note: null }))).toEqual(["Note: <Left empty>"]);
    expect(read(update({ items: [{ data: { note: null } }, { id: LINE_1, data: { note: null } }] }))).toEqual([
      ["Items, line 1 <Adds a line>", "Note: <Left empty>"], ["Items, line 2 <Changes a line>", "Note: <Cleared>"]]);
  });

  it("reads a time with an offset on the clock of the browser", () => {
    expect(read(update({ when: "2026-12-24T23:30:00+05:30" }))).toEqual([`When: ${at("2026-12-24T18:00:00Z")}`]);
  });

  it("reads an amount, a point, a quantity and a list, and shows a shape with one key more as its exact text", () => {
    expect(read(update({
      cost: { minor: 18500, currency: "INR" }, yen: { minor: 500, currency: "JPY" }, site: { lat: 12.97, lng: 77.59 },
      load: { value: "12.5", unit: "kg" }, tags: ["Urgent, now", "Paid"],
    }))).toEqual(["Cost: ₹185.00", expect.stringMatching(/^Yen: \D*¥500$/), "Site: 12.97, 77.59", "Load: 12.5 kg", "Tags: Urgent, now | Paid"]);
    const more = { minor: 18500, currency: "INR", note: "or 9 lakh" };
    const code = { system: "ICD-10", code: "A00" };
    expect(read(update({ cost: more, code }))).toEqual([`Cost: ${JSON.stringify(more, null, 2)}`, `Code: ${JSON.stringify(code, null, 2)}`]);
  });

  it("says that a text holds no ink, and never shows nothing", () => {
    expect(read(update({ a: "", b: "  \n", c: "\u200b\u2066" }))).toEqual(["A: <Blank text>", "B: <Blank text>", "C: <Blank text>"]);
  });
});

describe("what is technical", () => {
  const TWO = [PROOF_1, PROOF_2];
  it.each([
    ["one id", SHIPMENT], ["an id in upper case", UPPER], ["an id with a place", `${SHIPMENT}:3`], ["ids with a comma", TWO.join(",")],
    ["a list of ids", TWO],
  ])("%s leaves the list and is counted", (_name, value) => {
    expect(isTechnical(value)).toBe(true);
    const change = studioChange(update({ ref: value, note: "x" }));
    expect(change.rows.map((r) => r.label)).toEqual(["Note"]);
    expect(change.technical).toBe(FRAME + 1);
    expect(change.exact.map((r) => r.value).join("\n")).toContain(Array.isArray(value) ? value[0] : value);
  });

  it.each([
    ["a space at the end", `${SHIPMENT} `], ["a new line at the end", `${SHIPMENT}\n`], ["a word after the id", `${SHIPMENT} pay 9 lakh`],
    ["a place of seven digits", `${SHIPMENT}:9000000`], ["a place with a letter", `${SHIPMENT}:3a`], ["other digits", `${SHIPMENT}:٣`],
    ["a letter that is not hex", `g${SHIPMENT.slice(1)}`], ["one digit less", SHIPMENT.slice(1)], ["no dashes", SHIPMENT.replaceAll("-", "")],
    ["a comma at the end", `${SHIPMENT},`], ["braces", `{${SHIPMENT}}`],
  ])("shows a value of one character more whole: %s", (_name, value) => {
    expect(isTechnical(value)).toBe(false);
    expect(read(update({ ref: value }))).toEqual([`Ref: ${value}`]);
    expect(studioChange(update({ ref: value })).technical).toBe(FRAME);
  });

  it("shows an id with a control character, whole and less the control", () => {
    expect(read(update({ ref: `${SHIPMENT}\u202e` }))).toEqual([`Ref: ${SHIPMENT}`]);
  });

  it("shows a list with one id and one text whole", () => {
    expect(read(update({ refs: [PROOF_1, "pay Ravi"] }))).toEqual([`Refs: ${PROOF_1} | pay Ravi`]);
    expect(studioChange(update({ refs: [PROOF_1, "pay Ravi"] })).technical).toBe(FRAME);
  });

  it("counts the records of a list of links, and shows a link with more than an id whole", () => {
    expect(read(update({ people: [{ id: PROOF_1 }, { id: PROOF_1.toUpperCase() }, { id: PROOF_2 }] }))).toEqual(["People: <Linked to 2 records>"]);
    const odd = { id: PROOF_1, role: "owner" };
    expect(read(update({ people: [odd], who: { id: "pay Ravi" } }))).toEqual([
      `People: ${JSON.stringify([odd], null, 2)}`, `Who: ${JSON.stringify({ id: "pay Ravi" }, null, 2)}`]);
  });

  it("shows a record id, a path or a query that is not technical", () => {
    const call: AppRequestCall = { method: "DELETE", path: `/crm/deals/${SHIPMENT}`, query: [["uses", "object:visit.update; all"], ["notify", "all"]],
      body: { id: "all of them", data: {} } };
    expect(read(call)).toEqual([`Target: DELETE /crm/deals/${SHIPMENT}`, "Uses: object:visit.update; all", "Notify: all", "Record id: all of them"]);
    expect(studioChange(call).technical).toBe(0);
    // The method is a part of the door too.
    expect(read({ ...update({}), method: "DELETE" })[0]).toMatch(/^Target: DELETE \/studio\/apps\//);
  });

  it("says that a change holds technical values only, and never shows an empty list", () => {
    expect(studioChange(update({ ref: SHIPMENT }))).toMatchObject({ rows: [], technical: FRAME + 1, empty: "Technical values only" });
    expect(studioChange({ method: "POST", path: update({}).path, body: { id: SHIPMENT } })).toMatchObject({ rows: [], technical: 2, empty: "Technical values only" });
    expect(studioChange({})).toMatchObject({ rows: [], technical: 0, empty: "No values" });
    expect([0, 1, 5].map(technicalLine)).toEqual(["No value is left out.",
      "1 technical value is left out, such as an id.", "5 technical values are left out, such as an id."]);
  });
});

describe("the labels are text of the app", () => {
  it("makes a label from the key only", () => {
    // `fieldSpec` words `answer` as "Your answer" and `due_at` as "Due". Those are words of the task cards.
    expect(changeLabels(["delivered_at", "answer", "due_at", "line2"])).toEqual(["Delivered at", "Answer", "Due at", "Line2"]);
  });

  it("keeps the key of a field that reads as a word of the card", () => {
    expect(changeLabels(["target", "version", "record_id", "line_id", "approve", "technical_values", "cleared"])).toEqual([
      'Field "target"', 'Field "version"', 'Field "record_id"', 'Field "line_id"', 'Field "approve"', 'Field "technical_values"', 'Field "cleared"']);
    expect(changeLabels(["Events, line 1", "3 technical values", "Adds a line"])).toEqual([
      'Field "Events, line 1"', 'Field "3 technical values"', 'Field "Adds a line"']);
  });

  it("keeps two keys with one label apart", () => {
    expect(changeLabels(["due_date", "due date"])).toEqual(["Due date", 'Field "due date"']);
    expect(changeLabels(["due_date", "due__date"])).toEqual(['Field "due_date"', 'Field "due__date"']);
    expect(changeLabels(["due date", "due\u200bdate", "due\u202edate", "due\u2066date"])).toEqual([
      'Field "due date"', 'Field "due\\u200bdate"', 'Field "duedate" (3)', 'Field "duedate" (4)']);
    // The file rows keep their label, so a field with the same label keeps its key.
    expect(changeLabels(["proof"], ["Proof"])).toEqual(['Field "proof"']);
  });

  it("shows an empty key, a long key and a key of Object.prototype", () => {
    const long = "k".repeat(3000);
    expect(changeLabels(["", " ", long, "__proto__", "constructor"])).toEqual(['Field ""', 'Field " "', `Field "${long}"`, 'Field "__proto__"', "Constructor"]);
    const data = JSON.parse('{"__proto__":"p1","constructor":"c1","":"e1"}') as Record<string, unknown>;
    expect(read(update(data))).toEqual(['Field "__proto__": p1', "Constructor: c1", 'Field "": e1']);
  });
});

describe("a value that imitates the card", () => {
  it.each(["Cleared", "cleared.", "\u200bCLEARED", "“Cleared”", "3 technical values", "1 technical value is left out, such as an id.", "No value is left out.",
    "Linked to 1 record", "Adds a line", "Empty list", "Removes a file"])("puts a text that reads as the card in quotes: %s", (text) => {
    expect(readsAsCard(text)).toBe(true);
    expect(read(update({ note: text }))).toEqual([`Note: "${text}"`]);
    expect(read(update({ notes: [text, "x"] }))).toEqual([`Notes: "${text}" | x`]);
  });

  it("leaves each other text alone", () => {
    for (const text of ["Cleared by customs", "Yes", "Delivered", "Line 2"]) expect(read(update({ note: text }))).toEqual([`Note: ${text}`]);
  });
});

describe("the lines", () => {
  const line = (n: number) => ({ data: { place: `P${n}` } });
  it("shows 49 lines, one group each, and a longer list as its exact text", () => {
    const lines = Array.from({ length: 49 }, (_, i) => line(i + 1));
    const rows = read(update({ events: lines }));
    expect(rows).toHaveLength(49);
    expect(rows[48]).toEqual(["Events, line 49 <Adds a line>", "Place: P49"]);
    expect(read(update({ events: [...lines, line(50)] }))).toEqual([`Events: ${JSON.stringify([...lines, line(50)], null, 2)}`]);
    const words = Array.from({ length: 51 }, (_, i) => `w${i}`);
    expect(read(update({ words }))).toEqual([`Words: ${JSON.stringify(words, null, 2)}`]);
  });

  it.each([
    ["a line with one key more", [{ data: { a: 1 }, note: "x" }]], ["a line with no data", [{ id: LINE_1, data: null }]],
    ["one line and one text", [line(1), "pay Ravi"]], ["a line id that is text", [{ id: "all", data: { a: 1 } }]],
    ["a list in a list", [["a"], ["b"]]],
  ])("shows %s as its exact text", (_name, value) => {
    expect(read(update({ events: value }))).toEqual([`Events: ${JSON.stringify(value, null, 2)}`]);
  });

  it("shows a changed line of a NEW record as its exact text, because the door refuses it", () => {
    const value = [{ id: LINE_1, data: { a: 1 } }];
    expect(read(create({ events: value }))).toEqual([`Events: ${JSON.stringify(value, null, 2)}`]);
  });

  it("shows a list of lines inside a line as its exact text, and an id in it stays in sight", () => {
    const deep = [{ data: { who: PROOF_1, what: "pay Ravi" } }];
    expect(read(update({ events: [{ data: { more: deep } }] }))).toEqual([["Events, line 1 <Adds a line>", `More: ${JSON.stringify(deep, null, 2)}`]]);
  });

  it("says when a line holds technical values only, and when it holds none", () => {
    expect(read(update({ events: [{ data: { slot: `${SHIPMENT}:1` } }, { id: LINE_1, data: {} }] }))).toEqual([
      ["Events, line 1 <Adds a line>", "<Technical values only>"], ["Events, line 2 <Changes a line>", "<No values>"]]);
  });

  it("leaves the files of a line to their own row, and says no more about that line", () => {
    const { call } = studioRequest("Claims", "object:claim.update", "", { id: CLAIM, data: { items: [{ id: LINE_1, data: { photo: { id: RECEIPT } } }] } });
    const files = [{ field: "photo", change: "add" as const, name: "taxi.pdf", list: "items", line: 1 }];
    const change = studioChange(call, files);
    expect(read(call, files)).toEqual([["Items, line 1 <Changes a line>"]]);
    expect(change.files.map((f) => f.label)).toEqual(["Items, line 1: Photo"]);
    expect(JSON.stringify(change)).not.toContain(RECEIPT);
  });
});

describe("a call of a shape that the door does not make", () => {
  it("shows each part of the body", () => {
    expect(read({ body: "pay Ravi" })).toEqual(["Body: pay Ravi"]);
    expect(read({ body: ["a"] })).toEqual(['Body: [\n  "a"\n]']);
    // A render names its field beside the id (`invoke._open_render_card`).
    expect(read({ body: { id: SHIPMENT, field: "invoice_pdf" } })).toEqual(["Field: invoice_pdf"]);
    expect(read({ body: { id: SHIPMENT, data: "pay Ravi", all: true } })).toEqual(["All: Yes", "Data: pay Ravi"]);
  });
});
