import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { formsGate, formsOn, showFormsRow, studioOn } from "./formsFlag";
import { rowActions, rowOpensOnClick, statusAccentOf, STATUS_WORDS, submissionsText, targetText, updatedText } from "./listModel";
import { mayLeaveForms, setFormsDirty } from "./leaveGuard";
import { canSave, saveNote } from "./editorState";
import { TARGETS } from "./__fixtures__/formsStub";
import { CRM_FORMS_VIEW, CRM_RAIL, viewLabel } from "../views";
import {
  closeForm,
  DEFAULT_VIEW,
  isTab,
  NON_ENTITY_TABS,
  openForm,
  parseFormTab,
  parseView,
  selectFormTab,
  selectTab,
  serializeView,
  viewHref,
} from "../urlState";

const HERE = dirname(fileURLToPath(import.meta.url));
const COMPONENTS = join(HERE, "..", "..", "components", "forms");

describe("the flag seam", () => {
  it("reads only an explicit true", () => {
    expect(formsOn({ mode: "native", forms: true })).toBe(true);
    expect(formsOn({ mode: "native", forms: false })).toBe(false);
    expect(formsOn({ mode: "native" })).toBe(false);
    expect(formsOn(null)).toBe(false);
    expect(formsOn({ mode: "native", forms: "yes" } as never)).toBe(false);
  });
  it("opens only for a Native org with the flag on", () => {
    expect(formsGate("native", true)).toBe("on");
    expect(formsGate("native", false)).toBe("off");
    expect(formsGate("native", true, true)).toBe("unknown");
    expect(formsGate("mirror", true)).toBe("mirror");
    expect(formsGate(null, true)).toBe("unknown");
  });
  it("shows the rail row only when native and the flag is on", () => {
    expect(showFormsRow("native", true)).toBe(true);
    expect(showFormsRow("native", false)).toBe(false);
    expect(showFormsRow("mirror", true)).toBe(false);
    expect(showFormsRow(null, true)).toBe(false);
  });
});

describe("the rail row", () => {
  it("is one row, Forms, with an icon, outside the fixed views", () => {
    expect(CRM_FORMS_VIEW).toEqual({ id: "forms", label: "Forms", icon: "ClipboardList" });
    expect(CRM_RAIL.some((v) => v.id === "forms")).toBe(false);
    expect(viewLabel("forms")).toBe("Forms");
  });
  it("is drawn by the rail through the forms prop only", () => {
    const rail = readFileSync(join(HERE, "..", "..", "components", "CrmRail.tsx"), "utf8");
    expect(rail).toContain("forms ? row(CRM_FORMS_VIEW) : null");
    const page = readFileSync(join(HERE, "..", "..", "page.tsx"), "utf8");
    expect(page.match(/forms=\{formsRow\}/g)).toHaveLength(2);
    expect(page).toContain("showFormsRow(ctx.mode, formsFlag)");
  });
});

describe("the URL of the forms tab", () => {
  it("is a non-entity tab", () => {
    expect(NON_ENTITY_TABS).toContain("forms");
    expect(isTab("forms")).toBe(true);
  });
  it("round trips the list, an editor, the embed tab and a new form", () => {
    for (const qs of ["tab=forms", "tab=forms&form=f1", "tab=forms&form=f1&ftab=embed", "tab=forms&form=new"]) {
      const v = parseView(qs);
      expect(v.tab).toBe("forms");
      expect(serializeView(v)).toBe(qs);
    }
    expect(parseView("tab=forms&form=f1&ftab=embed")).toMatchObject({ form: "f1", formTab: "embed" });
  });
  it("falls back to Edit for an unknown ftab, and drops ftab with no form", () => {
    expect(parseFormTab("nope")).toBe("edit");
    expect(parseFormTab(null)).toBe("edit");
    expect(parseView("tab=forms&form=f1&ftab=zzz").formTab).toBe("edit");
    expect(parseView("tab=forms&ftab=embed").formTab).toBe("edit");
    expect(serializeView(parseView("tab=forms&form=f1&ftab=zzz"))).toBe("tab=forms&form=f1");
  });
  it("keeps form out of every other tab", () => {
    expect(parseView("tab=leads&form=f1").form).toBeNull();
    expect(serializeView({ ...DEFAULT_VIEW, tab: "reports", form: "f1" })).toBe("tab=reports");
  });
  it("opens, switches and closes a form", () => {
    const open = openForm(DEFAULT_VIEW, "f1");
    expect(viewHref(open)).toBe("/crm?tab=forms&form=f1");
    expect(viewHref(selectFormTab(open, "embed"))).toBe("/crm?tab=forms&form=f1&ftab=embed");
    expect(viewHref(closeForm(selectFormTab(open, "embed")))).toBe("/crm?tab=forms");
    expect(selectTab(open, "leads").form).toBeNull();
  });
});

describe("the list model", () => {
  it("words each status and draws it from the one vocabulary", () => {
    expect(STATUS_WORDS).toEqual({ draft: "Draft", live: "Live", paused: "Paused", closed: "Closed" });
    const dots = (["draft", "live", "paused", "closed"] as const).map((x) => statusAccentOf(x).dot);
    expect(new Set(dots).size).toBe(4);
  });
  it("says where submissions go", () => {
    expect(targetText({ target: "lead" })).toBe("Leads");
    expect(targetText({ target: "deal" })).toBe("Deals");
    expect(targetText({ target: "ticket" }, [{ target_id: "ticket", label: "Ticket", fields: [] }])).toBe("Ticket");
    expect(TARGETS.map((t) => t.target_id)).toEqual(["lead", "deal"]);
  });
  it("offers only the moves that a status allows", () => {
    const ids = (x: Parameters<typeof rowActions>[0]) => rowActions(x).map((a) => a.id);
    expect(ids("draft")).toEqual(["edit", "publish", "delete"]);
    expect(ids("live")).toEqual(["edit", "embed", "pause", "close"]);
    expect(ids("paused")).toEqual(["edit", "embed", "publish", "close"]);
    // A closed form cannot open again, and no form goes back to draft.
    expect(ids("closed")).toEqual(["edit", "delete"]);
  });
  it("formats the count and the date", () => {
    expect(submissionsText(1234)).toBe("1,234");
    expect(updatedText("2026-11-28T09:30:00Z")).toBe("Nov 28, 2026");
    expect(updatedText("junk")).toBe("");
  });
});

describe("the leave guard", () => {
  it("asks only while the editor is dirty", () => {
    setFormsDirty(false);
    expect(mayLeaveForms(() => false)).toBe(true);
    setFormsDirty(true);
    expect(mayLeaveForms(() => false)).toBe(false);
    expect(mayLeaveForms(() => true)).toBe(true);
    setFormsDirty(false);
  });
});

describe("the contract stub", () => {
  it("is imported by no file of the app", () => {
    const files = [
      ...readdirSync(HERE).filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f)),
      ...readdirSync(COMPONENTS).filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f)).map((f) => join("..", "..", "components", "forms", f)),
    ];
    const bad = files.filter((f) => /from "[^"]*__fixtures__/.test(readFileSync(join(HERE, f), "utf8")));
    expect(bad).toEqual([]);
  });
});

describe("the brand word", () => {
  it("is never written in a forms source file", () => {
    const files = [
      ...readdirSync(HERE).filter((f) => /\.tsx?$/.test(f) && !f.endsWith(".test.ts") && f !== "types.ts"),
      ...readdirSync(COMPONENTS)
        .filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f))
        .map((f) => join("..", "..", "components", "forms", f)),
    ];
    expect(files.length).toBeGreaterThan(10);
    const bad = files.filter((f) => /metorite/i.test(readFileSync(join(HERE, f), "utf8")));
    expect(bad).toEqual([]);
  });
});

describe("history and the page leave guard", () => {
  it("pushes no history state in any forms file", () => {
    const files = [
      ...readdirSync(HERE).filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f)),
      ...readdirSync(COMPONENTS).filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f)).map((f) => join("..", "..", "components", "forms", f)),
    ];
    const bad = files.filter((f) => /pushState|popstate|history\./.test(readFileSync(join(HERE, f), "utf8").replace(/\/\/.*$/gm, "")));
    expect(bad).toEqual([]);
  });
  it("SOURCE CHECK only: the page asks through ConfirmDialog and not window.confirm", () => {
    const page = readFileSync(join(HERE, "..", "..", "page.tsx"), "utf8");
    expect(page).not.toContain("window.confirm");
    expect(page).toContain("setLeaveTab(tab)");
  });
});

describe("the footer note and the Save state (P2-4)", () => {
  it("says not saved yet for a new form and keeps Save on", () => {
    expect(saveNote(false, false)).toBe("not_saved");
    expect(saveNote(false, true)).toBe("not_saved");
    expect(canSave(false, false)).toBe(true);
  });
  it("says dirty or clean for a saved form, and Save follows", () => {
    expect(saveNote(true, true)).toBe("dirty");
    expect(saveNote(true, false)).toBe("clean");
    expect(canSave(true, true)).toBe(true);
    expect(canSave(true, false)).toBe(false);
  });
});

describe("a new form has no Embed tab in the URL (P3a)", () => {
  it("falls back to Edit and writes no ftab", () => {
    const v = parseView("tab=forms&form=new&ftab=embed");
    expect(v.formTab).toBe("edit");
    expect(serializeView(v)).toBe("tab=forms&form=new");
    expect(serializeView({ ...v, formTab: "embed" })).toBe("tab=forms&form=new");
  });
});

describe("a click on a row (P3d)", () => {
  const el = (hit: boolean) => ({ closest: () => (hit ? {} : null) });
  it("opens the form unless it lands on a link, button or menu", () => {
    expect(rowOpensOnClick(el(false))).toBe(true);
    expect(rowOpensOnClick(el(true))).toBe(false);
  });
});

describe("the four steps in the URL, and the studio flag (WF-3a, task 6089)", () => {
  it("round trips the Answers step, and keeps the three old keys", () => {
    for (const qs of ["tab=forms&form=f1&ftab=answers", "tab=forms&form=f1&ftab=embed", "tab=forms&form=f1&ftab=results", "tab=forms&form=new&ftab=answers"]) {
      expect(serializeView(parseView(qs))).toBe(qs);
    }
    expect(parseView("tab=forms&form=f1&ftab=answers").formTab).toBe("answers");
    expect(viewHref(selectFormTab(openForm(DEFAULT_VIEW, "f1"), "answers"))).toBe("/crm?tab=forms&form=f1&ftab=answers");
  });
  it("gives a new form only Design and Answers", () => {
    expect(parseView("tab=forms&form=new&ftab=results").formTab).toBe("edit");
    expect(serializeView({ ...parseView("tab=forms&form=new"), formTab: "results" })).toBe("tab=forms&form=new");
  });
  it("reads form_studio as true only when it is true, and only inside a Native CRM with forms", () => {
    expect(studioOn({ mode: "native", form_studio: true } as never)).toBe(true);
    expect(studioOn({ mode: "native", form_studio: "yes" } as never)).toBe(false);
    expect(studioOn({ mode: "native" })).toBe(false);
    expect(studioOn(null)).toBe(false);
    const hook = readFileSync(join(HERE, "formsFlag.ts"), "utf8");
    expect(hook).toContain("studio: flagOn && studioOn(body)");
  });
  it("adds Duplicate to the menu of a row with the flag, and not without it", () => {
    expect(rowActions("draft").map((a) => a.id)).toEqual(["edit", "publish", "delete"]);
    expect(rowActions("draft", true).map((a) => a.id)).toEqual(["edit", "duplicate", "publish", "delete"]);
    expect(rowActions("live", true).map((a) => a.label)).toEqual(["Edit", "Duplicate", "Share", "Pause", "Close"]);
  });
});
