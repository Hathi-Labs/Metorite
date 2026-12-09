/**
 * FV-6: the chat's file chip and the Artifacts card open ONE viewer, and an
 * Excel or PowerPoint file, made by the member or by the assistant, is a
 * sheet or a deck there.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { classifyArtifact } from "@/lib/artifactKind";

const source = (rel: string) => readFileSync(join(__dirname, rel), "utf-8");

describe("the chat file chip", () => {
  const chips = source("./ChatAttachmentChips.tsx");
  it("opens ArtifactViewerModal for a file that is not an image", () => {
    expect(chips).toContain('import ArtifactViewerModal from "@/components/ArtifactViewerModal"');
    expect(chips).toContain("<ArtifactViewerModal");
    expect(chips).toMatch(/aria-label=\{`Open \$\{f\.name`\}|aria-label=\{`Open \$\{f\.name\}`\}/);
  });
  it("opens it read-only, so a chip never deletes an upload", () => {
    expect(chips).toMatch(/<ArtifactViewerModal[^>]*\n?\s*origin="workspace"[\s\S]*?readOnly/);
  });
  it("mounts the viewer in a portal, outside the editable bubble", () => {
    expect(chips).toContain("createPortal(");
    expect(chips).toContain("document.body");
  });
  it("matches the Artifacts card, which opens the same modal", () => {
    expect(source("../app/artifacts/page.tsx")).toContain("ArtifactViewerModal");
    expect(source("./AgentChat.tsx")).toContain("<ArtifactViewerModal");
  });
});

describe("the kind of a file in the chat", () => {
  it.each([
    ["export.xlsx", "outputs/export.xlsx", "sheet"],
    ["deck.pptx", "outputs/deck.pptx", "deck"],
    ["brief.docx", "inputs/t/brief.docx", "docx"],
    ["paper.pdf", "inputs/t/paper.pdf", "pdf"],
  ])("%s is a %s", (name, path, kind) => {
    expect(classifyArtifact(name, path, "application/octet-stream", "workspace")).toBe(kind);
  });
});
