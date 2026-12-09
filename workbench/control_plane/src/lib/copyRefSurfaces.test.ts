// Task 5785, R7 fence "copy-every-chip": each file chip that the owner named
// has a Copy, each composer has the Paste chip, and the send and draft save carry
// the reference in the one `artifacts` list (no second list).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const read = (p: string) => readFileSync(join(__dirname, "..", p), "utf8");

describe("Copy", () => {
  it("is on the email attachment chip with the email_attachment kind", () => {
    const src = read("app/email/components/AttachmentList.tsx");
    expect(src).toContain("<CopyRefButton");
    expect(src).toContain('kind: "email_attachment"');
  });
  it("is on the Artifacts file card with the workspace_file kind", () => {
    const src = read("app/artifacts/page.tsx");
    expect(src).toContain("<CopyRefButton");
    expect(src).toContain('kind: "workspace_file"');
  });
  it("names the file for a screen reader and the keyboard", () => {
    const src = read("components/CopyRefButton.tsx");
    expect(src).toContain("aria-label={`Copy ${label}`}");
    expect(src).toContain("e.ctrlKey || e.metaKey");
  });
});

describe("Paste", () => {
  it.each([
    "app/email/components/ComposePanel.tsx",
    "app/email/components/ConversationView.tsx",
    "app/email/components/EmailDetail.tsx",
  ])("%s shows the Paste chip and attaches through the artifacts list", (p) => {
    const src = read(p);
    expect(src).toContain("<PasteRefChip");
    expect(src).toContain("refToArtifact(r)");
  });
  it("the Paste chip is a real button with a clear control", () => {
    const src = read("components/PasteRefChip.tsx");
    expect(src).toContain("aria-label={`Paste ${label}`}");
    expect(src).toContain("Clear the copied file");
    expect(src).toContain("min-h-8");
  });
  it("the clipboard lives in the namespace of the member (chatKey)", () => {
    const src = read("lib/appClipboard.ts");
    expect(src).toContain('chatKey("clipboard")');
    expect(src).not.toMatch(/localStorage\.(get|set)Item\(["'`]/);
  });
});
