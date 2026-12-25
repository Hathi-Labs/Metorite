/**
 * Fence of task 6781: the files of a record show their name, a picture of an image and a link, and never an id as text.
 * Mutation: give each file a link. "a file that the server did not name" turns red.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Value } from "@/components/studio/StudioDetail";
import StudioRecordFiles from "@/components/studio/StudioRecordFiles";
import { displayValue, fileLabel } from "@/lib/studio/blocks";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { answerFiles, answerNames } from "@/lib/studio/realDoor";

const A = "00000000-0000-4000-8000-00000000000a";
const B = "00000000-0000-4000-8000-00000000000b";
const REC = "00000000-0000-4000-8000-0000000000ff";
const door = { fileUrl: (r: { id: string }) => `/api/x/${r.id}` } as unknown as StudioDataDoor;
const FILES = { [A]: { name: "gate.jpg", mime: "image/jpeg" }, [B]: { name: "quote.pdf", mime: "application/pdf" } };
const draw = (value: unknown, files?: typeof FILES | object) => renderToStaticMarkup(
  <StudioRecordFiles door={door} object="visit" record={REC} field="photo" label="Photo" value={value} files={files as typeof FILES} />);
const words = (html: string) => html.replace(/<[^>]*>/g, " ");

describe("StudioRecordFiles", () => {
  it("draws the picture of an image, the name of each file and a link that saves it", () => {
    const html = draw([{ id: A }, { id: B }], FILES);
    // A picture waits for its turn, so the first paint holds its box and no request.
    expect(html.match(/h-14 w-14/g)).toHaveLength(1);
    expect(html).not.toContain("<img");
    expect(html).toContain(`href="/api/x/${B}"`);
    expect(html).toContain('download="quote.pdf"');
    expect(words(html)).toContain("gate.jpg");
    expect(words(html)).not.toContain(A);
  });
  it("a file that the server did not name has no link and shows no id", () => {
    for (const files of [undefined, {}]) {
      const html = draw({ id: A }, files);
      expect(html).toContain("File attached");
      expect(html).not.toContain(A);
      expect(html).not.toContain("<a ");
    }
  });
});

describe("a file that the role hides (SHARE-1f-2)", () => {
  it("reads Hidden in Details, and an empty one still reads as a dash", () => {
    const f = { key: "photo", type: "file" as const };
    expect(renderToStaticMarkup(<Value field={{ ...f, reads: false } as never} value={undefined} />)).toContain("Hidden");
    expect(renderToStaticMarkup(<Value field={f} value={undefined} />)).toContain("—");
    expect(renderToStaticMarkup(<Value field={f} value={{ id: A }} names={{ [A]: "gate.jpg" }} />)).toContain("gate.jpg");
  });
});

describe("the names of a read", () => {
  const body = { names: { [REC]: "Site 1" }, files: { ...FILES, bad: { name: "x", mime: "y" }, [REC]: { name: 3 } } };
  it("answerFiles keeps the good entries only", () => {
    expect(answerFiles(body)).toEqual(FILES);
    expect(answerFiles({})).toBeUndefined();
  });
  it("answerNames holds the names of the links and of the files, and is absent with neither", () => {
    expect(answerNames(body)).toEqual({ [REC]: "Site 1", [A]: "gate.jpg", [B]: "quote.pdf" });
    expect(answerNames({ files: FILES })).toEqual({ [A]: "gate.jpg", [B]: "quote.pdf" });
    expect(answerNames({})).toBeUndefined();
  });
  it("a cell reads each name, or the count when one is not known", () => {
    const f = { key: "photos", type: "file" as const, many: true };
    const names = answerNames({ files: FILES });
    expect(displayValue(f, [{ id: A }, { id: B }], names)).toBe("gate.jpg, quote.pdf");
    expect(fileLabel([{ id: A }, { id: REC }], names)).toBe("2 files");
  });
});
