/**
 * STU-AF5 fence: the record page draws with the shared parts. It imports no CRM component, builds no
 * control by hand, reuses `Tabs`, the Detail block, the Form block and the table block, and writes
 * through the one door.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const read = (p: string) => readFileSync(resolve(__dirname, p), "utf-8").replace(/\r\n/g, "\n");
const record = read("./StudioRecord.tsx");
const page = read("./StudioPage.tsx");
const frame = read("../../app/studio/package-preview/AppFrame.tsx");
const model = read("../../lib/studio/recordPageModel.ts");

describe("StudioRecord", () => {
  it("imports no CRM code", () => {
    for (const src of [record, page, frame, model]) {
      expect(src).not.toMatch(/from "@\/app\/crm/);
      expect(src).not.toMatch(/from "\.\.\/(\.\.\/)*app\/crm/);
    }
  });

  it("reuses Tabs, the Detail block, the Form block and the table block", () => {
    expect(record).toContain('from "@/components/Tabs"');
    expect(record).toContain('from "@/components/studio/StudioDetail"');
    expect(record).toContain('from "@/components/studio/StudioFormDialog"');
    expect(record).toContain("tableBlock");
    expect(record).toContain("GenerativeUINode");
  });

  it("builds no control by hand", () => {
    for (const src of [record, page]) {
      expect(src).not.toMatch(/<(button|select|input|textarea|dialog)[\s>]/);
    }
    expect(page).toContain('from "@/components/ui/Modal"');
    expect(page).toContain('from "@/components/ui/Button"');
  });

  it("writes through the door only, with the link filled by linkedDoor", () => {
    expect(record).toContain("linkedDoor(door");
    expect(record).not.toMatch(/fetch\(|XMLHttpRequest/);
    expect(model).not.toMatch(/fetch\(/);
  });

  it("gives a member who may not create no New button, and a disabled New and its reason when the create is not declared", () => {
    expect(record).toContain('newButtonState(mayWrite({ owner, can }, list.object, "create") && maySet({ owner, can }, list.object, list.field), canCreate)');
    expect(record).toContain('{newState !== "hidden" ? (');
    expect(record).toContain("does not declare a create action");
  });

  it("opens the panel from a record link with no page load, and keeps the full page one column", () => {
    // The frame reads a link through `takeFrameLink` (STU-LY-6), which opens a record by `parseRecordLink`.
    expect(frame).toContain('takeFrameLink(e, a?.getAttribute("href")');
    expect(read("../../lib/studio/queueModel.ts")).toContain("parseRecordLink(href)");
    expect(frame).toContain("onClickCapture");
    expect(page).toContain("max-w-3xl");
    expect(page).toContain('data-record-page="full"');
  });

  it("shows a file by its name or as a count, never as an id, in Files and in Details", () => {
    expect(record).toContain("<StudioRecordFiles");
    expect(record).not.toMatch(/font-mono|break-all/);
    expect(read("./StudioDetail.tsx")).toContain("displayValue(field, value, names)");
    // SHARE-1f-2: a file that the role hides is "Hidden", and never "No file yet".
    expect(record).toContain('withheldWord(f, raw) ?? "No file yet"');
  });

  it("draws the Lines tab with the sheet of each lines field (STU-D17a)", () => {
    expect(record).toContain('active === "lines"');
    expect(record).toContain("linesFields(object.name, objects)");
    expect(record).toContain('from "@/components/studio/StudioSheet"');
    expect(model).toContain('"details" | "lines" | "related" | "files"');
  });

  it("adds no flag: it hangs on the frame flag only", () => {
    for (const src of [record, page, frame, model]) {
      const flags = (src.match(/NEXT_PUBLIC_STUDIO_[A-Z_]+/g) ?? []).filter((f) => f !== "NEXT_PUBLIC_STUDIO_APP_FRAME");
      expect(flags).toEqual([]);
    }
  });
});

describe("the record header (STU-LY-3)", () => {
  const src = readFileSync(resolve(__dirname, "StudioRecord.tsx"), "utf-8");
  it("draws the key facts above the tabs, and says one sentence for a missing record", () => {
    expect(src).toContain("data-record-facts");
    expect(src.indexOf("data-record-facts")).toBeLessThan(src.indexOf("<Tabs"));
    expect(src).toMatch(/<StudioBlockState[^>]*missing/);
    expect(src).toContain("fileCount(");
    // The Details tab already lists every field, so the facts do not repeat it there.
    expect(src).toMatch(/facts\.length > 0 && active !== "details"/);
  });
});
