import { describe, expect, it } from "vitest";

import { previewUrl } from "./sheetTable";
import { slidesCutNote, type SlidesAnswer } from "./slidesPreview";

const answer = (over: Partial<SlidesAnswer>): SlidesAnswer => ({
  slides: [{ number: 1, title: "T", paragraphs: [], notes: [] }], total: 1, stopped: false, ...over,
});

describe("slidesPreview (FV-2)", () => {
  it("adds format=slides to a file route", () => {
    expect(previewUrl("/api/x/file?path=a.pptx", "slides")).toBe("/api/x/file?path=a.pptx&format=slides");
    expect(previewUrl("/api/email/attachments/1/download", "slides")).toBe(
      "/api/email/attachments/1/download?format=slides",
    );
  });

  it("says nothing when every slide shows", () => {
    expect(slidesCutNote(answer({}))).toBeNull();
  });

  it("says how many slides show when slides were cut", () => {
    expect(slidesCutNote(answer({ total: 450 }))).toBe(
      "Showing the first 1 of 450 slides. Download the file to see all of it.",
    );
  });

  it("says so when a reader cap ended the read", () => {
    expect(slidesCutNote(answer({ stopped: true }))).toContain("larger than the reader takes");
  });
});
