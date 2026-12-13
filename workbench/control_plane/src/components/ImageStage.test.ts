/**
 * ImageStage — the one picture viewer body (task 6230).
 *
 * The repo has no jsdom, so these tests pin the pure rules and the drawn
 * markup, and read the wiring from source. The click, the + button and the
 * double-click run in a real browser: `e2e/image-viewer-zoom.spec.ts`.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import ImageStage, { ZOOM_MAX, ZOOM_MIN, ZOOM_STEP, clampZoom, neighbours, percentText } from "./ImageStage";

const read = (rel: string) => readFileSync(new URL(rel, import.meta.url), "utf8");
const pic = (id: string) => ({ attachment_id: id, name: `${id}.png`, url: `/p/${id}.png` });

describe("ImageStage zoom rules", () => {
  it("one + from 100% reads 125%, and the zoom stays in range", () => {
    // Mutation: change ZOOM_STEP and the percent changes.
    expect(percentText(1 * ZOOM_STEP)).toBe("125%");
    expect(percentText(1)).toBe("100%");
    expect(clampZoom(100)).toBe(ZOOM_MAX);
    expect(clampZoom(0.001)).toBe(ZOOM_MIN);
  });

  it("pages between the pictures of one set", () => {
    const list = [pic("a"), pic("b"), pic("c")];
    expect(neighbours(list[1], list)).toMatchObject({ index: 1, total: 3, prev: list[0], next: list[2] });
    expect(neighbours(list[0], [list[0]]).total).toBe(1);
  });
});

describe("ImageStage markup", () => {
  const html = renderToStaticMarkup(createElement(ImageStage, { file: pic("a"), prev: null, next: pic("b") }));
  it("opens at fit with the zoom bar and the percent", () => {
    expect(html).toContain('data-image-zoom="fit"');
    expect(html).toContain("data-image-zoom-in");
    expect(html).toContain("data-image-zoom-out");
    expect(html).toContain('aria-label="Show the picture at 100%"');
    expect(html).toContain("data-image-percent");
    expect(html).toContain('aria-label="Next picture"');
  });
  it("both viewers draw the picture here, and the chat card opens on a click", () => {
    expect(read("../app/projects/components/AttachmentViewer.tsx")).toContain('from "@/components/ImageStage"');
    const modal = read("./ArtifactViewerModal.tsx");
    expect(modal).toContain('from "@/components/ImageStage"');
    expect(modal).not.toContain("max-h-[70vh]");
    const card = read("./ArtifactCard.tsx");
    expect(card).toContain("data-chat-picture-open");
    // On a touch screen the picture itself opens the viewer, and the viewer has
    // Download. The overlay uses `reveal-on-hover`, never the always-visible
    // escape that `lib/revealOnHover.test.ts` refuses (task 6271).
    expect(card).toContain("reveal-on-hover");
    expect(card).not.toContain("[@media(hover:none)]");
    expect(read("./ArtifactViewerModal.tsx")).toContain("download: true");
    const src = read("./ImageStage.tsx");
    expect(src).toContain("onDoubleClick={toggle}");
    expect(src).toContain('{ passive: false }'); // Ctrl plus the wheel, so the page does not zoom
  });
});
