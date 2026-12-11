// The imported CRM reads clean, and colour follows the kind of a stage
// (`project-docs/specs/crm_complete.md` slices 1c and 3b). One block for each
// rule. The runner has no DOM, so a component draws to a string.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { FieldLayout } from "../lib/fieldLayout";
import {
  defaultColumns,
  isImportedSystemField,
  isTargetlessLookup,
  layoutGroups,
  OWNERS_KEY,
  ownerName,
  type FieldDef,
} from "../lib/fields";
import { clearAll, put } from "@/lib/dataCache";
import { nameFromEmail } from "../lib/format";
import { moduleFacts } from "../lib/modules";
import { nextActivityChip } from "../lib/nextActivity";
import { laneChoices, shownChoice } from "../lib/phoneLane";
import { createGroups } from "../lib/recordForm";
import { barClass, ownerLabel } from "../lib/reports";
import { ACTIONS, CONNECT_FROM_NATIVE, hubActions, removesRecords } from "../lib/setup";
import { accentForHue } from "@/lib/statusAccent";
import { stageAccent } from "../lib/board";
import { overviewEntries } from "./FieldsPanel";
import { SetupHubView } from "./SetupHub";

const CRM = fileURLToPath(new URL("..", import.meta.url));
const source = (path: string) => readFileSync(join(CRM, path), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

const def = (key: string, over: Partial<FieldDef> = {}): FieldDef => ({
  key,
  label: key,
  type: "text",
  options: null,
  position: 0,
  visible: true,
  source: "zoho",
  api_name: key,
  fill: 1,
  ...over,
});

/** What an import brings: the stamps of Zoho, and two fields a person fills. */
const FIELDS: FieldDef[] = [
  def("Created_By", { label: "Created By", type: "lookup", lookup_target: null }),
  def("Created_Time", { label: "Created Time", type: "datetime" }),
  def("Last_Activity_Time", { label: "Last Activity Time", type: "datetime" }),
  def("Full_Name", { label: "Full Name" }),
  def("Locked__s", { label: "Locked", type: "boolean" }),
  def("Visitor_Score", { label: "Visitor Score", type: "number" }),
  def("Industry_Segment", { label: "Industry Segment" }),
];
const STAMPS = ["Created_By", "Created_Time", "Last_Activity_Time", "Full_Name", "Locked__s"];
const layout = (fields: FieldDef[]): FieldLayout => ({
  entity: "leads",
  sections: [],
  fields,
  studio: true,
  studio_admin: true,
  empty_columns: null,
});

describe("1c · a field that an import brought and no person types", () => {
  it("is found by the rule, for each stamp of the import", () => {
    expect(FIELDS.filter((d) => isImportedSystemField(d)).map((d) => d.key)).toEqual(STAMPS);
  });

  it("reads the Zoho api name, never the label", () => {
    expect(isImportedSystemField(def("Created_Time", { label: "Made on" }))).toBe(true);
    expect(isImportedSystemField(def("made_by", { label: "Created By", api_name: null }))).toBe(false);
  });

  it("never reads our own key: a field that an admin adds stays typeable", () => {
    // The studio writes no api name, so "Record status" and "Full name" are the member's own.
    expect(isImportedSystemField(def("full_name", { api_name: null }))).toBe(false);
    expect(isImportedSystemField(def("record_status", { api_name: null }))).toBe(false);
    expect(isImportedSystemField(def("Created_Time", { api_name: null }))).toBe(false);
  });

  it("does not read `source`, which the switch to Native turns to metorite", () => {
    expect(isImportedSystemField(def("Created_By", { source: "native" }))).toBe(true);
  });

  it("hides a lookup with no target in the New form only", () => {
    const lookup = def("Parent_Account", { type: "lookup", lookup_target: null });
    expect(isTargetlessLookup(lookup)).toBe(true);
    expect(isTargetlessLookup(def("Referrer", { type: "lookup", lookup_target: "contacts" }))).toBe(false);
    expect(isImportedSystemField(lookup)).toBe(false);
    const keys = (fields: FieldDef[], on: "create" | "overview") =>
      on === "create"
        ? createGroups(layout(fields)).flatMap((g) => g.fields.map((d) => d.key))
        : overviewEntries("leads", { id: "1", custom: { Parent_Account: "x" } }, layout(fields))
            .filter((e) => e.kind === "custom")
            .map((e) => (e.kind === "custom" ? e.row.key : ""));
    expect(keys([lookup], "create")).toEqual([]);
    expect(keys([lookup], "overview")).toEqual(["Parent_Account"]);
  });

  it("never hides a system column, a required field or a plain field", () => {
    expect(isImportedSystemField(def("Created_By", { is_system: true }))).toBe(false);
    expect(isImportedSystemField(def("Full_Name", { required: true }))).toBe(false);
    expect(isImportedSystemField(def("Visitor_Score", { type: "number" }))).toBe(false);
    expect(isImportedSystemField(undefined)).toBe(false);
  });

  it("keeps the stamps out of the create form and keeps the rest", () => {
    const keys = createGroups(layout(FIELDS)).flatMap((g) => g.fields.map((d) => d.key));
    expect(keys).toEqual(["Visitor_Score", "Industry_Segment"]);
  });

  it("keeps every field on the Fields tab, which is the full list", () => {
    const keys = layoutGroups(layout(FIELDS)).flatMap((g) => g.fields.map((d) => d.key));
    expect(keys).toEqual(FIELDS.map((d) => d.key));
  });

  it("keeps the stamps out of Overview, and out of the default list columns", () => {
    const record = {
      id: "1",
      custom: Object.fromEntries(FIELDS.map((d) => [d.key, "x"])),
    };
    const shown = overviewEntries("leads", record, layout(FIELDS))
      .filter((e) => e.kind === "custom")
      .map((e) => (e.kind === "custom" ? e.row.key : ""));
    expect(shown).toEqual(["Visitor_Score", "Industry_Segment"]);
    expect(defaultColumns(FIELDS)).toEqual(["Visitor_Score", "Industry_Segment"]);
  });

  it("draws the stamps read only on the Fields tab, never as an input", () => {
    const panel = source("components/FieldsPanel.tsx");
    expect(panel).toContain("readOnly={isImportedSystemField(def)}");
    expect(panel).not.toContain("locked || isImportedSystemField");
    // Native shows no pencil and no Zoho tip for a stamp: it reads only.
    expect(panel).toMatch(/readOnly \? \(\s*<span/);
  });
});

describe("1c · one person has one name", () => {
  it("makes a name from an address", () => {
    expect(nameFromEmail("sneha.rao@fracktal.in")).toBe("Sneha Rao");
    expect(nameFromEmail("Sneha.Rao@fracktal.in")).toBe("Sneha Rao");
    expect(nameFromEmail("vj@x.in")).toBe("Vj");
    expect(nameFromEmail(null)).toBe("—");
  });

  it("uses the name of GET /crm/owners, as the owner filter does, and the address as a tooltip", () => {
    clearAll();
    put(OWNERS_KEY, [{ email: "sneha.rao@fracktal.in", name: "Sneha R.", member: true }]);
    try {
      expect(ownerName({ owner_email: "Sneha.Rao@fracktal.in" })).toBe("Sneha R.");
      expect(ownerLabel("sneha.rao@fracktal.in")).toBe("Sneha R.");
      expect(moduleFacts({ owner_email: "sneha.rao@fracktal.in" } as never)[0].value).toEqual({ kind: "text", text: "Sneha R." });
      expect(ownerName({ owner_email: "vj@x.in" })).toBe("Vj");
    } finally {
      clearAll();
    }
    expect(source("components/RecordList.tsx")).toContain("<span title={r.owner_email}>");
    expect(source("components/Reports.tsx")).toContain("title={row.owner_email");
    expect(source("lib/modules.ts")).toContain("ownerNameOf(record.owner_email)");
  });

  it("gives the same text for the list, the board, the record and the report", () => {
    const row = { owner_email: "sneha.rao@fracktal.in" };
    expect(ownerName(row)).toBe("Sneha Rao");
    expect(ownerLabel(row.owner_email)).toBe(ownerName(row));
    expect(ownerLabel(null)).toBe("Unassigned");
  });

  it("names an owner who is not a member, with the note, on every surface", () => {
    expect(ownerName({ owner_email: null, custom: { _owner_name: "Ravi Kumar" } })).toBe(
      "Ravi Kumar (Zoho only)",
    );
  });

  it("is the one function that the four surfaces call", () => {
    expect(source("components/KanbanBoard.tsx")).toContain("ownerName(");
    expect(source("components/RecordList.tsx")).toContain("ownerName(r)");
    expect(source("components/FieldsPanel.tsx")).toContain("ownerName(row)");
    expect(source("lib/reports.ts")).toContain("ownerNameOf(email)");
    for (const file of ["components/KanbanBoard.tsx", "components/RecordList.tsx"]) {
      expect(source(file)).not.toContain("shortEmail");
    }
  });
});

describe("1c · red means late and nothing else", () => {
  it("draws No next step muted", () => {
    expect(nextActivityChip(null, "open")?.tone).toBe("muted");
  });

  it("draws an overdue task red and nothing else red", () => {
    const now = new Date("2026-12-10T10:00:00Z");
    const late = nextActivityChip({ id: "a1", type: "task", at: "2026-12-01T00:00:00Z", subject: "x", all_day: true }, "open", now);
    expect(late?.tone).toBe("danger");
    const soon = nextActivityChip({ id: "a2", type: "task", at: "2026-12-20T00:00:00Z", subject: "x", all_day: true }, "open", now);
    expect(soon?.tone).not.toBe("danger");
  });
});

describe("1c · the buttons that empty the CRM look dangerous", () => {
  it("marks each action with a dialog", () => {
    expect(removesRecords(ACTIONS["start-over"])).toBe(true);
    expect(removesRecords(CONNECT_FROM_NATIVE)).toBe(true);
    expect(removesRecords(ACTIONS["switch-to-metorite"])).toBe(true);
    expect(removesRecords(ACTIONS["sync-now"])).toBe(false);
    // Connect Zoho on an empty CRM has no dialog and removes nothing.
    expect(removesRecords(ACTIONS["connect-zoho"])).toBe(false);
  });

  it("draws Connect Zoho and Start over in the danger style, in Native mode", () => {
    const html = renderToStaticMarkup(
      createElement(SetupHubView, {
        state: "native",
        mode: "native",
        connection: { status: "disconnected" } as never,
        sync: null,
        counts: null,
        busy: { syncing: false, connecting: false },
        onAction: () => undefined,
      }),
    );
    for (const label of ["Connect Zoho", "Start over"]) {
      const button = html.match(new RegExp(`<button[^>]*>(?:(?!</button>).)*${label}`))?.[0] ?? "";
      expect(button, label).toContain("text-destructive");
    }
    expect(hubActions("native", true).other.map((a) => a.id)).toEqual(["connect-zoho", "start-over"]);
  });
});

describe("1c · the Ask bar never covers a page end", () => {
  it("gives the room to the scroller of Reports", () => {
    expect(source("components/Reports.tsx")).toMatch(/className="pb-askbar [^"]*overflow-y-auto/);
  });

  it("gives the room to the foot of the form editor, where Discard sits", () => {
    expect(source("components/forms/FormEditor.tsx")).toMatch(/<footer className="pb-askbar /);
  });
});

describe("1c · the Dashboard tiles wrap on a phone", () => {
  const frame = readFileSync(
    join(fileURLToPath(new URL("../../../components/appHome/", import.meta.url)), "AppHomeFrame.tsx"),
    "utf8",
  );

  it("asks the frame for the wrapping form", () => {
    expect(source("components/CrmHome.tsx")).toMatch(/numbers: \{\s*(\/\/[^\n]*\n\s*)*wrap: true/);
  });

  it("draws two columns that wrap, and keeps the scrolling row for the other apps", () => {
    expect(frame).toContain('const NUMBERS_WRAP = "grid min-w-0 grid-cols-2 gap-3 @2xl:grid-cols-4"');
    expect(frame).toContain("wrap = false");
    expect(frame).not.toMatch(/NUMBERS_WRAP[^;]*overflow-x-auto/);
  });
});

describe("1c · the phone opens on the first open stage", () => {
  const lane = (id: string, type: "open" | "lost" | "won" | "ongoing", count = 1) => ({
    count,
    status: { id, name: id, type },
  });
  it("skips a lost stage that comes first", () => {
    const choices = laneChoices(
      [lane("Re-Evaluate", "lost"), lane("Qualification", "open"), lane("Won", "won")],
      [],
      "Won and lost",
    );
    expect(shownChoice(null, choices)).toBe("Qualification");
  });

  it("keeps the pick of the member", () => {
    const choices = laneChoices([lane("Re-Evaluate", "lost"), lane("Qualification", "open")], [], "x");
    expect(shownChoice("Re-Evaluate", choices)).toBe("Re-Evaluate");
  });

  it("falls back to the first lane when none is open", () => {
    const choices = laneChoices([lane("Lost", "lost")], [], "x");
    expect(shownChoice(null, choices)).toBe("Lost");
  });
});

describe("3b · colour follows the kind of a stage", () => {
  // The wire always sends a colour: `gray` by default (144_crm.sql), and the
  // hue of the words after a switch from Zoho (cutover.py).
  const stage = (color: string, type: "open" | "won" | "lost", name: string) => ({ color, type, name });

  it("draws Discovery Meeting Done as open, not green, whatever colour is stored", () => {
    expect(stageAccent(stage("green", "open", "Discovery Meeting Done"), "native")).toBe(accentForHue("gray"));
    expect(stageAccent(stage("gray", "open", "Discovery Meeting Done"), "native")).toBe(accentForHue("gray"));
  });

  it("lets the stored default gray of a won or a lost stage give way to the kind", () => {
    expect(stageAccent(stage("gray", "lost", "Re-Evaluate"), "native")).toBe(accentForHue("red"));
    expect(stageAccent(stage("gray", "won", "PO Received"), "native")).toBe(accentForHue("green"));
  });

  it("keeps a colour that a person chose, because it differs from the words", () => {
    expect(stageAccent(stage("violet", "open", "Discovery Meeting Done"), "native")).toBe(accentForHue("violet"));
    // The default gray is no pick, so a won "Payment Complete" nobody coloured is green.
    expect(stageAccent(stage("gray", "won", "Payment Complete"), "native")).toBe(accentForHue("green"));
    expect(stageAccent(stage("amber", "won", "PO Received"), "native")).toBe(accentForHue("amber"));
  });

  it("keeps a Mirror pick that equals the hue of the name", () => {
    const mirror = { color: "gray", ui_color: "amber", type: "open" as const, name: "Waiting on PO" };
    expect(stageAccent(mirror, "mirror")).toBe(accentForHue("amber"));
  });

  it("gives the Home bar, which holds no stored colour, the same answer as the board", () => {
    const home = stageAccent({ color: "", type: "open", name: "Discovery Meeting Done" }, "native");
    expect(home).toEqual(stageAccent(stage("green", "open", "Discovery Meeting Done"), "native"));
  });

  it("draws the bars of a report on a neutral ramp, never the accent", () => {
    const reports = source("components/Reports.tsx");
    expect(reports).not.toMatch(/h-full rounded-full bg-primary/);
    expect(reports.match(/barClass\(index\)/g)?.length).toBe(2);
    for (let i = 0; i < 6; i++) {
      expect(barClass(i)).toMatch(/^bg-muted-foreground\/\d+$/);
    }
    expect(barClass(0)).not.toBe(barClass(3));
  });
});
