/**
 * The path rule of a file call (STU-FILE Q6, the P1 finding of the review, tasks 5774 and 5775).
 *
 * Mutations, each run once (2026-12-09): let `namePart` take any string and "refuses each part" turns red.
 * Drop the `encodeURIComponent` of the name in `uploadPath` and "encodes the name" turns red.
 */
import { describe, expect, it } from "vitest";

import {
  FileRefError, dispositionName, fileRef, holdsBytes, namePart, pickRequest, servePath, uploadPath, uuidPart,
} from "./fileRef";

const PKG = "123e4567-e89b-12d3-a456-426614174000";
const FID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
const RID = "7d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1a";
const HOSTILE = ["..", "%2e%2e", "a/b", "a\b", "x/../../../../email/messages", "", "A", "1a", "a".repeat(49), "a b", "a.b"];

describe("fileRef: each part passes its grammar before a URL exists", () => {
  it("refuses each part with .., %2e%2e, / or \, and each other part outside NAME_PATTERN", () => {
    for (const part of HOSTILE) {
      expect(() => namePart(part)).toThrow(FileRefError);
      expect(() => uploadPath(PKG, part, "receipt", "a.png")).toThrow(FileRefError);
      expect(() => uploadPath(PKG, "expense", part, "a.png")).toThrow(FileRefError);
      expect(() => servePath(PKG, { object: part, record: RID, field: "receipt", id: FID })).toThrow(FileRefError);
    }
    expect(namePart("expense_claim")).toBe("expense_claim");
  });

  it("takes a record id and a file id only as a canonical lower-case UUID", () => {
    for (const id of [`${FID}/..`, "../" + FID, FID.toUpperCase(), FID.replace(/-/g, ""), "%2e%2e", "", null, 7]) {
      expect(() => uuidPart(id)).toThrow(FileRefError);
      expect(() => fileRef({ object: "expense", record: id, field: "receipt", id: FID })).toThrow(FileRefError);
      expect(() => fileRef({ object: "expense", record: RID, field: "receipt", id })).toThrow(FileRefError);
    }
  });

  it("keeps only the four keys of a ref", () => {
    expect(fileRef({ object: "expense", record: RID, field: "receipt", id: FID, extra: "/x" })).toEqual(
      { object: "expense", record: RID, field: "receipt", id: FID });
  });

  it("builds the serve path and the upload path, and encodes the name", () => {
    expect(servePath(PKG, { object: "expense", record: RID, field: "receipt", id: FID }))
      .toBe(`/api/studio/packages/${PKG}/objects/expense/records/${RID}/files/${FID}`);
    expect(uploadPath(PKG, "expense", "receipt", "../a b#?&.png"))
      .toBe(`/api/studio/packages/${PKG}/objects/expense/files?field=receipt&name=..%2Fa%20b%23%3F%26.png`);
    expect(() => uploadPath("../x", "expense", "receipt", "a.png")).toThrow(FileRefError);
  });

  it("reads a pick: the object, the field and an optional accept of types", () => {
    expect(pickRequest({ object: "expense", field: "receipt" })).toEqual({ object: "expense", field: "receipt" });
    expect(pickRequest({ object: "expense", field: "receipt", accept: "image/*, .pdf,application/pdf" }))
      .toEqual({ object: "expense", field: "receipt", accept: "image/*, .pdf,application/pdf" });
    for (const accept of ["javascript:x", "image/*;x", "<a>", 7, "a".repeat(201)]) {
      expect(() => pickRequest({ object: "expense", field: "receipt", accept })).toThrow(FileRefError);
    }
    expect(() => pickRequest({ object: "..", field: "receipt" })).toThrow(FileRefError);
    expect(() => pickRequest(null)).toThrow(FileRefError);
  });

  it("reads the name of a Content-Disposition, the UTF-8 name first", () => {
    expect(dispositionName("attachment; filename=\"r_ceipt.png\"; filename*=UTF-8''r%C3%A9ceipt.png")).toBe("réceipt.png");
    expect(dispositionName("inline; filename=\"a.pdf\"")).toBe("a.pdf");
    expect(dispositionName(null)).toBeNull();
  });

  it("finds bytes at any depth", () => {
    expect(holdsBytes([{ a: [{ b: new Blob([]) }] }])).toBe(true);
    expect(holdsBytes({ a: new DataView(new ArrayBuffer(1)) })).toBe(true);
    expect(holdsBytes({ a: { id: FID } })).toBe(false);
  });
});
