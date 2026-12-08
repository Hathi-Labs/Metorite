/**
 * STU-D2a fence: the block preview route is gated, and no pane lists it.
 * A route with no entry in `HREF_FEATURES` is unguarded (`access.ts`), so the
 * longest-prefix match of `/studio` has to reach it.
 */
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import StudioRecordPdf from "@/components/studio/StudioRecordPdf";
import { featureForPath } from "@/lib/access";
import { PANES } from "@/lib/nav";
import { PICK_SENTENCE } from "@/lib/studio/recordPdfModel";
import { makeSampleRecordPdfDoor, sampleRecordPdfModel, sampleReportRows } from "@/lib/studio/sampleRecordPdf";

describe("/studio/blocks-preview", () => {
  it("is gated by the feature of /studio", () => {
    const studio = featureForPath("/studio");
    expect(studio).toBeTruthy();
    expect(featureForPath("/studio/blocks-preview")).toBe(studio);
  });

  it("is in no nav pane", () => {
    expect(PANES.some((p) => p.href.startsWith("/studio/blocks-preview"))).toBe(false);
  });
});

/** STU-D13d fence: the sample of the recordPdf block draws on its fake door. */
describe("/studio/blocks-preview, the PDF sample", () => {
  it("draws the block in the page, with a picker that starts with no record", () => {
    const src = readFileSync(new URL("./page.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/<RecordPdfPreview \/>/);
    expect(src).toMatch(/<StudioRecordPdf [^>]*selected=\{picked \|\| null\}/);
    expect(src).toContain('useState("")');
  });

  it("draws the empty state of the sample with no picked record", () => {
    const html = renderToStaticMarkup(createElement(StudioRecordPdf, {
      model: sampleRecordPdfModel(true, true), door: makeSampleRecordPdfDoor(), selected: null, fileHref: () => null,
    }));
    expect(html).toContain(PICK_SENTENCE);
  });

  it("has one sample record for each refusal of the render door", async () => {
    const door = makeSampleRecordPdfDoor(sampleReportRows(), 0);
    const answers = await Promise.all(sampleReportRows().map((r) => door.run("object:report.render", { id: r.id, field: "pdf" })));
    expect(answers.filter((a) => a.ok)).toHaveLength(2);
    expect(answers.filter((a) => !a.ok)).toHaveLength(5);
  });
});
