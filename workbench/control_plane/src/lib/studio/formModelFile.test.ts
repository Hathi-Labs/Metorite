/**
 * Fence STU-4843 (D13d point 7): the Form leaves out an unchanged `file` value.
 * A render of a record deletes the old file row, so the stored id can be stale.
 */
import { describe, expect, it } from "vitest";
import type { FieldSpec } from "./fieldCheck";
import { checkForm, initialDrafts } from "./formModel";

const FILE: FieldSpec = { key: "doc", label: "Document", type: "file" } as FieldSpec;
const NAME: FieldSpec = { key: "name", label: "Name", type: "text" } as FieldSpec;
const FIELDS = [NAME, FILE];
const ROW = { name: "Alpha", doc: { id: "11111111-1111-4111-8111-111111111111" } };

const value = (o: ReturnType<typeof checkForm>) => {
  if (!o.ok) throw new Error("form refused " + JSON.stringify(o.errors));
  return o.value;
};

describe("fence: the Form leaves out an unchanged file (STU-4843)", () => {
  it("fence unchanged-file-omitted: an unchanged file is not in the record", () => {
    const v = value(checkForm(FIELDS, initialDrafts(FIELDS, ROW), ROW));
    expect("doc" in v).toBe(false);
  });
  it("fence changed-file-sent: a changed file goes through", () => {
    const drafts = { ...initialDrafts(FIELDS, ROW), doc: "22222222-2222-4222-8222-222222222222" };
    const v = value(checkForm(FIELDS, drafts, ROW));
    expect(v.doc).toEqual({ id: "22222222-2222-4222-8222-222222222222" });
  });
  it("fence cleared-file-sent: a cleared file is sent as null", () => {
    const drafts = { ...initialDrafts(FIELDS, ROW), doc: "" };
    const v = value(checkForm(FIELDS, drafts, ROW));
    expect(v.doc).toBeNull();
  });
  it("fence no-initial-keeps-file: a new record keeps the file value", () => {
    const drafts = initialDrafts(FIELDS, ROW);
    const v = value(checkForm(FIELDS, drafts));
    expect(v.doc).toEqual({ id: "11111111-1111-4111-8111-111111111111" });
  });
  it("fence other-types-unchanged: an unchanged text field still keeps its stored value", () => {
    const v = value(checkForm(FIELDS, initialDrafts(FIELDS, ROW), ROW));
    expect(v.name).toBe("Alpha");
  });
});
