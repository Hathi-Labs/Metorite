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
// - leave a row with a technical value out: "keeps the row of each field" fails;
// - take the label of `fieldSpec`: "makes a label from the key only" fails;
// - drop the quotes of `readsAsCard`: "puts a text that reads as the card in quotes" fails;
// - drop the numbers of `changeLabels`: "keeps two keys with one label apart" fails;
// - drop `checkValue` of `unitText`: "shows a value that does not fit its type as the call holds it" fails;
// - drop `quoted` of a name: "puts a name that reads as the card in quotes" fails.
import { describe, expect, it } from "vitest";

import { FILE_CHANGE_WORDS, type AppRequestCall, type AppRequestFields, type FileRow } from "@/lib/appRequest";
import {
  belowLine, changeLabels, exactText, isTechnical, readsAsCard, studioChange, type ChangeLine, type ChangeRow,
} from "@/lib/appRequestChange";
import {
  CLAIM, LINE_1, LINE_2, OPENING, PROOF_1, PROOF_2, PROOF_NEW, RECEIPT, SHIPMENT, STAMP, changedCandidate, changedClaim, newClaim,
  secondDelivery, stockChange, studioRequest,
} from "@/lib/appRequestCases";
import { formatCardDate } from "@/lib/cardFields";

const UPPER = SHIPMENT.toUpperCase();

/** An instant as the card words it: the day and the clock of this browser, with the seconds when they are not zero. */
function at(iso: string): string {
  const d = new Date(iso);
  const two = (n: number) => String(n).padStart(2, "0");
  const day = formatCardDate(`${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`);
  return d.getSeconds() ? `${day}:${two(d.getSeconds())}` : day;
}

type Row = ChangeRow | FileRow;
const isLine = (r: Row | ChangeLine): r is ChangeLine => "rows" in r;
const isFile = (r: Row): r is FileRow => "items" in r;
/** One row as text: the label, then the words in angle brackets or the value. A file row has its bullets in brackets. */
const flat = (r: Row): string => {
  if (isFile(r)) return `${r.label}: [${r.value.replaceAll("\n", " | ")}]`;
  return `${r.label}: ${r.words !== undefined ? `<${r.words}>` : r.list ? r.list.join(" | ") : r.value}`;
};
/** The readable part as text, one entry for each row, and each group with its rows. */
function read(call: AppRequestCall, files?: Parameters<typeof studioChange>[1]): unknown[] {
  return studioChange(call, files).rows.map((r) =>
    (isLine(r) ? [`${r.label} <${r.words}>`, ...(r.empty ? [`<${r.empty}>`] : []), ...r.rows.map(flat)] : flat(r)));
}
/** The words of a file that the record already holds. */
const KEPT_WORD = FILE_CHANGE_WORDS.keep;
/** The call of an update of one record with this data. */
const update = (data: unknown): AppRequestCall => studioRequest("Visits", "object:visit.update", "Change a record of visit.", { id: SHIPMENT, data }).call;
const create = (data: unknown): AppRequestCall => studioRequest("Visits", "object:visit.create", "Add a record to visit.", { data }).call;
/** The label of each field of the readable part, with the fields of the lines and the files. */
const labelsOf = (call: AppRequestCall, files?: Parameters<typeof studioChange>[1]) => {
  return studioChange(call, files).rows.flatMap((r) => (isLine(r) ? r.rows : [r])).map((r) => r.label);
};

describe("the real requests read in words", () => {
  it("a second delivery in Shipments: each field has its row, and no id is in sight", () => {
    const { call, card } = secondDelivery();
    const now = at("2026-12-24T10:15:42Z");
    expect(read(call, card.files)).toEqual([
      "Stage: delivered", "Receiver: Farah Shaikh", `Delivered at: ${now}`, "Earlier proof: <2 ids>", "Event count: 3", `Last event at: ${now}`,
      "Files: <None>", `Proof: [${KEPT_WORD} | ${KEPT_WORD} | gate-2.jpg]`,
      ["Events, line 1 <Adds a line>", "Kind: delivered", "Stage: delivered", `Happened at: ${now}`, "Author: Asha Kulkarni",
        "Author email: asha@example.in", `Saved at: ${now}`, "Position: 3", "Place: Nagpur", "Note: Left with the guard at gate 2.",
        "Receiver: Farah Shaikh", "Slot: <1 id>"],
    ]);
    const change = studioChange(call, card.files);
    expect(change.below).toBe("The target, the record id, the version, each id in the list and each exact time are below.");
    const shown = JSON.stringify(change.rows);
    for (const id of [SHIPMENT, PROOF_1, PROOF_2, PROOF_NEW, "studio/apps"]) expect(shown).not.toContain(id);
    // The fold holds the whole call with the stamp of the record, less the value of the file field.
    const exact = change.exact.map((r) => r.value).join("\n");
    for (const text of [`${SHIPMENT}:3`, `${PROOF_1},${PROOF_2}`, "earlier_proof", "2026-12-24T10:15:42Z", "/studio/apps/", "object:shipment.update", STAMP]) {
      expect(exact).toContain(text);
    }
    expect(exact).not.toContain(PROOF_NEW);
  });

  it("a stock change in Spares", () => {
    const { call, card } = stockChange();
    const now = at("2026-12-24T10:15:42Z");
    expect(read(call, card.files)).toEqual([
      "On hand: 8", "Move count: 7", `Last move at: ${now}`, "Files: <None>",
      ["Moves, line 1 <Adds a line>", "Kind: out", "Quantity: 4", "Stock after: 8", "Author: Asha Kulkarni", "Author email: asha@example.in",
        `Moved at: ${now}`, "Position: 7", "Reason: Pump 3, job 118", "Slot: <1 id>"],
    ]);
    expect(studioChange(call).below).toBe("The target, the record id, each id in the list and each exact time are below.");
  });

  it("a new claim with three lines: each amount in its currency, and the file by its name", () => {
    const { call, card } = newClaim();
    const rows = read(call, card.files);
    expect(rows.slice(0, 9)).toEqual([
      "Number: EXP-0007", "Title: Site visit to Nagpur", "Claimant: Asha Kulkarni", "Claimant email: asha@example.in", "Team: Service",
      "Total: ₹5,652.50", "Line count: 3", "Status: submitted", "Submitted on: 24 Dec 2026",
    ]);
    expect(rows.slice(9)).toEqual([
      "Receipts: [hotel bill.pdf]",
      ["Lines, line 1 <Adds a line>", "Spent on: 21 Dec 2026", "Category: travel", "Amount: ₹1,840.00", "Reason: Train to Nagpur", "Position: 1"],
      ["Lines, line 2 <Adds a line>", "Spent on: 21 Dec 2026", "Category: stay", "Amount: ₹3,200.00", "Reason: One night, two people", "Position: 2"],
      ["Lines, line 3 <Adds a line>", "Spent on: 22 Dec 2026", "Category: meals", "Amount: ₹612.50", "Reason: Lunch with the customer", "Position: 3"],
    ]);
    // A create names no record and has no stamp, so only the target is out.
    expect(studioChange(call, card.files).below).toBe("The target is below.");
  });

  it("an edit of a claim: a cleared field, a changed line, a new line, and a line that the app marks as removed", () => {
    const { call, card } = changedClaim();
    const rows = read(call, card.files);
    expect(rows).toContain("Team: <Cleared>");
    expect(rows.slice(-4)).toEqual([
      `Receipts: [${KEPT_WORD}]`,
      ["Lines, line 1 <Changes a line>", "Spent on: 21 Dec 2026", "Category: travel", "Amount: ₹1,480.00", "Reason: Train to Nagpur", "Position: 1"],
      ["Lines, line 2 <Adds a line>", "Spent on: 22 Dec 2026", "Category: meals", "Amount: ₹450.00", "Reason: Lunch", "Position: 2"],
      ["Lines, line 3 <Changes a line>", "Removed: Yes"],
    ]);
    const change = studioChange(call, card.files);
    expect(change.below).toBe("The target, the record id, the version and each line id are below.");
    for (const id of [CLAIM, LINE_1, LINE_2, RECEIPT]) expect(JSON.stringify(change.rows)).not.toContain(id);
    expect(change.exact.map((r) => r.value).join("\n")).toContain(LINE_2);
  });

  it("a candidate with a relation: the card says that the record links, and shows no id", () => {
    const change = studioChange(changedCandidate().call);
    expect(change.rows).toContainEqual(expect.objectContaining({ label: "Opening", words: "Linked to 1 record" }));
    expect(change.rows).toContainEqual(expect.objectContaining({ label: "Phone", words: "Cleared" }));
    expect(change.below).toBe("The target, the record id and each id in the list are below.");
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

  // Mutation: read the clock of the browser in `timeWords`. The Studio card and the CRM card then show two clocks (task 6940).
  it("reads a time in the zone of the member, and names the zone when the browser shows another clock", () => {
    const when = "2026-12-24T20:15:42Z";
    const shown = (zone: string) => studioChange(update({ when, list: [when, "x"], items: [{ data: { when } }] }), null, null, zone).rows;
    for (const [zone, clock] of [["Asia/Kolkata", "25 Dec 2026, 01:45:42"], ["America/New_York", "24 Dec 2026, 15:15:42"]] as const) {
      const [one, list, line] = shown(zone) as [ChangeRow, ChangeRow, ChangeLine];
      const all = [one.value, list.list?.[0], (line.rows[0] as ChangeRow).value];
      const here = -new Date(when).getTimezoneOffset() === (zone === "Asia/Kolkata" ? 330 : -300);
      for (const text of all) expect(text).toMatch(here ? new RegExp(`^${clock}$`) : new RegExp(`^${clock}, .*Standard Time$`));
    }
  });

  it("shows the seconds of a time when they are not zero, and says that the exact time is below", () => {
    const said = "The target, the record id and each exact time are below.";
    const [a, b] = ["2026-12-24T10:15:42Z", "2026-12-24T10:15:07.250Z"];
    expect(at(a)).toMatch(/:\d\d:42$/);
    // Each place of a time: a field, a list and a line. Two instants can still read the same, so the sentence covers them.
    for (const data of [{ when: b }, { when: [a, "later"] }, { events: [{ data: { when: a } }] }]) expect(studioChange(update(data)).below).toBe(said);
    expect(read(update({ when: "2026-12-24T10:15:00Z", at: b }))).toEqual([`When: ${at("2026-12-24T10:15:00Z")}`, `At: ${at(b)}`]);
    expect(studioChange(update({ day: "2026-12-24" })).below).toBe("The target and the record id are below.");
  });

  it("shows a date or a time of a year under 1000 as its exact text", () => {
    const old = { day: "0026-12-24", when: "0026-12-24T10:15:42Z", first: "0999-12-31T12:00:00+05:30" };
    expect(read(update(old))).toEqual([`Day: ${old.day}`, `When: ${old.when}`, `First: ${old.first}`]);
    expect(studioChange(update(old)).below).toBe("The target and the record id are below.");
  });

  it("puts a text with white space at its start or its end in quotes", () => {
    expect(read(update({ a: " x", b: "x\n", c: "\u00a0x", d: "x y", list: ["x ", "y"] }))).toEqual(['A: " x"', 'B: "x\n"', 'C: "\u00a0x"', "D: x y", 'List: "x " | y']);
  });

  it("tests the words of a quantity too, and shows a unit with a hidden character as its exact text", () => {
    expect(read(update({ a: { value: "1", unit: "id" }, b: { value: "2", unit: "kg" } }))).toEqual(['A: "1 id"', "B: 2 kg"]);
    for (const unit of ["kg\nApproved", " kg", "k\u200bg", "kg\t"]) {
      const value = { value: "2", unit };
      expect(read(update({ load: value }))).toEqual([`Load: ${JSON.stringify(value, null, 2)}`]);
    }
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
  const ADDRESS = "The target and the record id are below.";
  it.each([
    ["one id", SHIPMENT, "1 id"], ["an id in upper case", UPPER, "1 id"], ["an id with a place", `${SHIPMENT}:3`, "1 id"],
    ["two ids with a comma", TWO.join(","), "2 ids"], ["a list of two ids", TWO, "2 ids"], ["a list of one id", [SHIPMENT], "1 id"],
  ])("keeps the row of each field that holds %s, and shows no id", (_name, value, words) => {
    expect(isTechnical(value)).toBe(true);
    // A caller can point a text field at another record, so the member must see that the field changes.
    const call = update({ approved_by: value, note: "x", events: [{ data: { owner_id: value } }] });
    expect(read(call)).toEqual([`Approved by: <${words}>`, "Note: x", ["Events, line 1 <Adds a line>", `Owner id: <${words}>`]]);
    const change = studioChange(call);
    expect(change.below).toBe("The target, the record id and each id in the list are below.");
    expect(change.exact.map((r) => r.value).join("\n")).toContain(Array.isArray(value) ? value[0] : value);
  });

  it("gives each field of the change a row, for each kind of value", () => {
    const data = { a: SHIPMENT, b: TWO, c: { id: PROOF_1 }, d: [{ id: PROOF_1 }], e: null, f: [], g: "", h: {}, i: [[]], j: 0, k: false, l: `${SHIPMENT}:1` };
    expect(labelsOf(update({ ...data, lines: [{ data }, { id: LINE_1, data }] }))).toEqual(
      [0, 1, 2].flatMap(() => Object.keys(data).map((k) => k.toUpperCase())));
    expect(labelsOf(create(data))).toHaveLength(Object.keys(data).length);
  });

  it.each([
    ["a space at the end", `${SHIPMENT} `], ["a new line at the end", `${SHIPMENT}\n`], ["a word after the id", `${SHIPMENT} pay 9 lakh`],
    ["a place of seven digits", `${SHIPMENT}:9000000`], ["a place with a letter", `${SHIPMENT}:3a`], ["other digits", `${SHIPMENT}:٣`],
    ["a letter that is not hex", `g${SHIPMENT.slice(1)}`], ["one digit less", SHIPMENT.slice(1)], ["no dashes", SHIPMENT.replaceAll("-", "")],
    ["a comma at the end", `${SHIPMENT},`], ["braces", `{${SHIPMENT}}`],
  ])("shows a value of one character more whole: %s", (_name, value) => {
    expect(isTechnical(value)).toBe(false);
    expect(read(update({ ref: value }))).toEqual([`Ref: ${value === value.trim() ? value : `"${value}"`}`]);
    expect(studioChange(update({ ref: value })).below).toBe(ADDRESS);
  });

  it("shows an id with a control character, whole and less the control", () => {
    expect(read(update({ ref: `${SHIPMENT}\u202e` }))).toEqual([`Ref: ${SHIPMENT}`]);
  });

  it("shows a list with one id and one text whole", () => {
    expect(read(update({ refs: [PROOF_1, "pay Ravi"] }))).toEqual([`Refs: ${PROOF_1} | pay Ravi`]);
    expect(studioChange(update({ refs: [PROOF_1, "pay Ravi"] })).below).toBe(ADDRESS);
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
    expect(studioChange(call).below).toBe("The exact text of each value is below.");
    // The method is a part of the door too.
    expect(read({ ...update({}), method: "DELETE" })[0]).toMatch(/^Target: DELETE \/studio\/apps\//);
    // An odd path keeps the whole target in the list, with its query.
    const odd = { ...update({}), path: "/studio/apps/all/actions/x" };
    expect(read(odd)).toEqual(["Target: POST /studio/apps/all/actions/x", "Uses: object:visit.update"]);
    expect(studioChange(odd).below).toBe("The record id is below.");
    // A query that is not the one of the door shows, and the path is still out.
    const query = { ...update({}), query: [["uses", "object:visit.update"], ["notify", "all"]] as [string, string][] };
    expect(read(query)).toEqual(["Notify: all"]);
    expect(studioChange(query).below).toBe(ADDRESS);
  });

  it("says that a change names no field, and never shows an empty list", () => {
    expect(studioChange(update({}))).toMatchObject({ rows: [], empty: "No fields", below: ADDRESS });
    expect(studioChange({ method: "POST", path: update({}).path, body: { id: SHIPMENT } })).toMatchObject({ rows: [], empty: "No fields", below: ADDRESS });
    expect(studioChange({})).toMatchObject({ rows: [], empty: "No fields", below: "The exact text of each value is below." });
  });

  it("says in one sentence what is below, for each set of parts", () => {
    expect(belowLine([])).toBe("The exact text of each value is below.");
    expect(belowLine(["the target"])).toBe("The target is below.");
    expect(belowLine(["each id in the list"])).toBe("Each id in the list is below.");
    expect(belowLine(["the target", "the record id", "the version", "each line id", "each id in the list", "each exact time"]))
      .toBe("The target, the record id, the version, each line id, each id in the list and each exact time are below.");
  });

  it("shows the stamp of the record in the fold, and says so", () => {
    const change = studioChange({ ...update({ note: "x" }), if_match: STAMP });
    expect(change.exact).toContainEqual({ key: "if_match", label: "Version", value: STAMP });
    expect(change.below).toBe("The target, the record id and the version are below.");
    expect(change.rows.map((r) => r.label)).toEqual(["Note"]);
  });
});

describe("the labels are text of the app", () => {
  it("makes a label from the key only", () => {
    // `fieldSpec` words `answer` as "Your answer" and `due_at` as "Due". Those are words of the task cards.
    expect(changeLabels(["delivered_at", "answer", "due_at", "line2"])).toEqual(["Delivered at", "Answer", "Due at", "Line2"]);
  });

  it("keeps the key of a field that reads as a word of the card", () => {
    expect(changeLabels(["target", "version", "record_id", "line_id", "approve", "cleared"])).toEqual([
      'Field "target"', 'Field "version"', 'Field "record_id"', 'Field "line_id"', 'Field "approve"', 'Field "cleared"']);
    expect(changeLabels(["Events, line 1", "2 ids", "Adds a line"])).toEqual([
      'Field "Events, line 1"', 'Field "2 ids"', 'Field "Adds a line"']);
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
  it.each(["Cleared", "cleared.", "\u200bCLEARED", "“Cleared”", "1 id", "2 ids", "2\u00a0IDS", "2 id\u200bs", "２ ids", "(1 id)", "3 technical values",
    "The target is below.", "Each exact time is below.", "Cle\ufe0fared", "Cle\u034fared", `Cleared${"\u200b".repeat(300)}`, `Cleared${" \u3164".repeat(300)}.`,
    "Linked\u3164to 1 record", "The target, the record id and each id in the list are below.", "Linked to 1 record", "Adds a line", "None", "No fields",
    "Removes a file"])("puts a text that reads as the card in quotes: %s", (text) => {
    expect(readsAsCard(text)).toBe(true);
    expect(read(update({ note: text }))).toEqual([`Note: "${text}"`]);
    expect(read(update({ notes: [text, "x"] }))).toEqual([`Notes: "${text}" | x`]);
  });

  it("leaves each other text alone", () => {
    for (const text of ["Cleared by customs", "Yes", "Delivered", "Line 2", "2 ideas", "1 id card for Ravi", "The target price", "None of these"]) expect(read(update({ note: text }))).toEqual([`Note: ${text}`]);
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

  it("says when a line names no field", () => {
    expect(read(update({ events: [{ data: { slot: `${SHIPMENT}:1` } }, { id: LINE_1, data: {} }] }))).toEqual([
      ["Events, line 1 <Adds a line>", "Slot: <1 id>"], ["Events, line 2 <Changes a line>", "<No fields>"]]);
  });

  // The files of a record after the lines read as a part of the last line (the check of 2026-12-24).
  it("puts each field and each file of the record before the first line, for each order of the keys", () => {
    const events = [{ data: { place: "Pune" } }];
    const files = [{ field: "proof", change: "add" as const, name: "a.pdf" }, { field: "photos", change: "keep" as const }];
    for (const data of [{ events, note: "x", proof: [], photos: [], day: null }, { proof: [], note: "x", events, day: null, photos: [] }]) {
      expect(read(update(data), files)).toEqual(["Note: x", "Day: <Cleared>", "Proof: [a.pdf]", `Photos: [${KEPT_WORD}]`,
        ["Events, line 1 <Adds a line>", "Place: Pune"]]);
    }
  });

  it("puts the files of a line inside the group of that line, with the short label", () => {
    const items = [{ id: LINE_1, data: { photo: [{ id: RECEIPT }] } }, { data: { photo: [], photo_: "x", note: "y" } }];
    const files = [
      { field: "photo", change: "add" as const, name: "taxi.pdf", list: "items", line: 1 },
      { field: "photo", change: "add" as const, name: "bus.pdf", list: "items", line: 2 },
      { field: "scan", change: "keep" as const },
    ];
    expect(read(update({ items, scan: [] }), files)).toEqual([
      `Scan: [${KEPT_WORD}]`,
      ["Items, line 1 <Changes a line>", "Photo: [taxi.pdf]"],
      // The label of a field never equals the label of a file row of its line.
      ["Items, line 2 <Adds a line>", 'Field "photo_": x', "Note: y", "Photo: [bus.pdf]"],
    ]);
    const change = studioChange(update({ items, scan: [] }), files);
    expect(change.hasFiles).toBe(true);
    expect(JSON.stringify(change)).not.toContain(RECEIPT);
    // Two rows of the card never share a key.
    const keys = change.rows.flatMap((r) => (isLine(r) ? r.rows : [r])).map((r) => r.key);
    expect(keys).toContain("file:items:1:photo");
    expect(new Set(keys).size).toBe(keys.length);
  });

  it("shows the files of a line that has no group, after the rest and with the full label", () => {
    const photo = (line: number) => ({ field: "photo", change: "add" as const, name: `p${line}.pdf`, list: "items", line });
    // 50 lines show as their exact text. A place that the list does not hold has no group either.
    const long = Array.from({ length: 50 }, () => ({ data: { photo: [{ id: RECEIPT }] } }));
    const rows = read(update({ items: long, note: "x" }), [photo(1), photo(50)]);
    expect(rows).toHaveLength(4);
    expect(rows[1]).toBe("Note: x");
    expect(rows.slice(2)).toEqual(["Items, line 1: Photo: [p1.pdf]", "Items, line 50: Photo: [p50.pdf]"]);
    expect(read(update({ items: [line(1)] }), [photo(1), photo(2)])).toEqual([
      ["Items, line 1 <Adds a line>", "Place: P1", "Photo: [p1.pdf]"], "Items, line 2: Photo: [p2.pdf]"]);
    expect(read(update({ note: "x" }), [photo(1)])).toEqual(["Note: x", "Items, line 1: Photo: [p1.pdf]"]);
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

// The gateway takes a call of at most 32 KiB (`app_requests.MAX_CALL_BYTES`), and the door does not check the shape of a
// value before the card opens. Each body here is of about that size. One render of the card reads it once.
describe("a large body never holds the page", () => {
  const FULL = 32 * 1024 - 400;
  const many = (one: (i: number) => string): string[] => {
    const out: string[] = [];
    for (let size = 0, i = 0; size < FULL; i++) {
      out.push(one(i));
      size += new TextEncoder().encode(out[i]).length + 1;
    }
    return out;
  };
  const object = (one: (i: number) => string): unknown => JSON.parse(`{${many(one).join(",")}}`);
  const list = (one: (i: number) => string): unknown => JSON.parse(`[${many(one).join(",")}]`);
  const deep = (levels: number): unknown => JSON.parse("[".repeat(levels) + "]".repeat(levels));
  const at36 = (i: number) => i.toString(36);
  it.each<[string, () => unknown]>([
    ["a text of marks between two letters", () => ({ note: `a${"\u2057".repeat(10_700)}a` })],
    ["a text of dots", () => ({ note: `a${".".repeat(32_000)}a` })],
    ["a text of hidden characters", () => ({ note: `a${"\u200b".repeat(10_700)}a` })],
    ["a text of ids and one comma more", () => ({ note: `${SHIPMENT},`.repeat(850) })],
    ["a unit of marks", () => ({ load: { value: "1", unit: "\u2057".repeat(10_600) } })],
    ["thousands of keys", () => object((i) => `"k${at36(i)}":0`)],
    ["thousands of keys that keep their text", () => object((i) => `"${at36(i)} ":0`)],
    ["keys of one label", () => object((i) => `"${"\u202e".repeat(1 + (i % 60))}${"\u200f".repeat(Math.floor(i / 60))}":0`)],
    ["hundreds of amounts", () => object((i) => `"k${at36(i)}":{"minor":1${i},"currency":"INR"}`)],
    ["a long list of texts", () => ({ list: list((i) => `"${at36(i)}"`) })],
    ["a long list of times", () => ({ list: list(() => '"2026-12-24T10:15:42Z"') })],
    ["a long list of links", () => ({ list: list(() => `{"id":"${SHIPMENT}"}`) })],
    ["49 lines with many fields", () => ({ events: Array.from({ length: 49 }, () => ({ id: LINE_1, data: Object.fromEntries(Array.from({ length: 70 }, (_, i) => [`k${at36(i)}`, 0])) })) })],
    ["values of 900 levels", () => ({ list: Array.from({ length: 17 }, () => deep(900)) })],
    ["one value of 9,000 levels", () => ({ list: deep(9_000) })],
  ])("%s", (_name, data) => {
    const call = update(data());
    const start = performance.now();
    const change = studioChange(call);
    // A good run takes under 0.3 s. The limit leaves room for a slow CI box. The first case took 25 s.
    expect(performance.now() - start).toBeLessThan(2_000);
    // The text for the page stays near the size of the body too.
    const size = [...change.rows.flatMap((r) => (isLine(r) ? r.rows : [r])), ...change.exact].reduce((n, r) => n + (r.value?.length ?? 0), 0);
    expect(size).toBeLessThan(1_000_000);
  });

  it("shows a value of more than 20 levels as its exact text on one line", () => {
    const nest = (levels: number): unknown => (levels === 0 ? { "a\"b": [1, "x", null, true, {}, []], c: "d" } : [nest(levels - 1)]);
    expect(exactText(nest(5))).toBe(JSON.stringify(nest(5), null, 2));
    expect(exactText(nest(30))).toBe(JSON.stringify(nest(30)));
    expect(exactText("x\u202ey")).toBe("xy");
    const change = studioChange(update({ more: nest(30) }));
    expect(change.exact.at(-1)?.value).toBe(JSON.stringify({ more: nest(30) }));
  });
});

// Task 6775. The store keeps a percent in basis points and a duration in seconds. The types come from `card.fields`.
describe("what the server says of the fields", () => {
  const readWith = (call: AppRequestCall, fields: unknown) => studioChange(call, null, fields as AppRequestFields).rows.map((r) =>
    (isLine(r) ? [`${r.label} <${r.words}>`, ...r.rows.map(flat)] : flat(r)));
  const rating = { type: "rating", min: 0, max: 10 };

  it("shows a percent, a duration and a rating in their unit, and the stored number in the fold", () => {
    const call = update({ discount: 10, vat: 1800, effort: 5400, score: 7, stars: 4, count: 10 });
    const fields = { types: [
      { field: "discount", type: "percent" }, { field: "vat", type: "percent" }, { field: "effort", type: "duration" },
      { field: "score", ...rating }, { field: "stars", type: "rating", min: 1, max: 5 }, { field: "count", type: "number" }] };
    expect(readWith(call, fields)).toEqual(["Discount: 0.1%", "Vat: 18%", "Effort: 1h 30m", "Score: 7 / 10", "Stars: 4 / 5", "Count: 10"]);
    expect(studioChange(call, null, fields).exact.at(-1)?.value).toContain('"discount": 10,');
  });

  it("reads a card with no types as before", () => {
    const call = update({ discount: 10 });
    for (const fields of [undefined, null, {}, { types: "x" }, { types: [null, 1, { field: "discount" }] }]) expect(readWith(call, fields)).toEqual(["Discount: 10"]);
  });

  it("shows a value that does not fit its type as the call holds it", () => {
    const fields = { types: [{ field: "a", type: "percent" }, { field: "b", type: "duration" }, { field: "c", ...rating }, { field: "d", type: "rating" }, { field: "e", type: "percent" }] };
    expect(readWith(update({ a: "10", b: -5, c: 11, d: 4, e: 1.5 }), fields)).toEqual(["A: 10", "B: -5", "C: 11", "D: 4", "E: 1.5"]);
    expect(readWith(update({ a: null }), fields)).toEqual(["A: <Cleared>"]);
  });

  it("keeps the type of a field of a line apart from the field of the record", () => {
    const call = update({ tax: 500, items: [{ data: { tax: 500 } }, { id: LINE_1, data: { tax: 1250 } }] });
    expect(readWith(call, { types: [{ field: "tax", type: "percent", list: "items" }] })).toEqual([
      "Tax: 500", ["Items, line 1 <Adds a line>", "Tax: 5%"], ["Items, line 2 <Changes a line>", "Tax: 12.5%"]]);
  });

  it("gives a field of a line no type of the record", () => {
    const call = update({ tax: 500, items: [{ data: { tax: 500 } }] });
    expect(readWith(call, { types: [{ field: "tax", type: "percent" }] })).toEqual(["Tax: 5%", ["Items, line 1 <Adds a line>", "Tax: 500"]]);
  });

  it("names the linked records, and the fold keeps the ids", () => {
    const call = update({ opening: { id: OPENING }, others: [{ id: LINE_1 }, { id: LINE_2 }], items: [{ data: { maker: { id: CLAIM } } }] });
    const fields = { types: [], names: [
      { field: "opening", names: ["Fitter, Pune"] }, { field: "others", names: ["Lotus", null] },
      { field: "maker", list: "items", line: 1, names: ["Sai Bearings"] }] };
    expect(readWith(call, fields)).toEqual(["Opening: Fitter, Pune", "Others: Lotus | Linked record", ["Items, line 1 <Adds a line>", "Maker: Sai Bearings"]]);
    const change = studioChange(call, null, fields);
    expect(change.below).toBe("The target, the record id and each id in the list are below.");
    expect(JSON.stringify(change.exact)).toContain(OPENING);
  });

  it("puts a name that reads as the card in quotes, and names nothing when the count differs", () => {
    const call = update({ a: { id: OPENING }, b: { id: OPENING }, c: { id: OPENING } });
    expect(readWith(call, { types: [], names: [{ field: "a", names: ["No change"] }, { field: "b", names: ["Linked record"] }, { field: "c", names: ["One", "Two"] }] }))
      .toEqual(['A: "No change"', 'B: "Linked record"', "C: <Linked to 1 record>"]);
  });

  it("says that a blank changes nothing only where the server says so", () => {
    const call = update({ email: "", note: "", sent: "x@example.in", items: [{ id: LINE_1, data: { email: " " } }, { id: LINE_2, data: { email: "" } }] });
    const fields = { types: [], blanks: [{ field: "email" }, { field: "sent" }, { field: "email", list: "items", line: 1 }] };
    expect(readWith(call, fields)).toEqual(["Email: <No change>", "Note: <Blank text>", "Sent: x@example.in",
      ["Items, line 1 <Changes a line>", "Email: <No change>"], ["Items, line 2 <Changes a line>", "Email: <Blank text>"]]);
  });
});
