/**
 * Fence of task 6781: what a file field of a ready form draws.
 * Mutation: drop the `useFormFiles` line of `Control` in `StudioForm.tsx`. "a create form" turns red.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const fact = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/shell/shellPrefs", async (orig) => ({ ...(await orig<object>()), useStudioFileUploadOn: () => fact.on }));

import StudioForm, { FormView } from "@/components/studio/StudioForm";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { FILE_TYPES_LINE, NO_FILE_LINE, SAMPLE_FILE_LINE } from "@/lib/studio/formFile";

const ID = "00000000-0000-4000-8000-000000000001";
const OTHER = "00000000-0000-4000-8000-000000000002";
const PHOTO = { key: "photo", type: "file" as const, label: "Photo" };
const door = (over: object = {}) => ({ scope: "a:live", read: vi.fn(), run: vi.fn(), upload: vi.fn(), ...over }) as unknown as StudioDataDoor;
const draw = (d: StudioDataDoor, field: object = PHOTO, initial?: Record<string, unknown>) => renderToStaticMarkup(
  <StudioForm fields={[{ ...PHOTO, ...field }]} door={d} action={initial ? "object:visit.update" : "object:visit.create"}
    initial={initial} extraArgs={initial ? { id: OTHER } : undefined} />);

beforeEach(() => { fact.on = true; });

describe("a file field of a ready form", () => {
  it("a create form has a picker and no text box", () => {
    const html = draw(door());
    expect(html).toContain("Choose a file");
    expect(html).toMatch(/<input[^>]*type="file"/);
    expect(html).not.toMatch(/<input[^>]*type="text"/);
    expect(html).not.toContain("multiple");
  });
  it("a field of many files takes more than one", () => {
    const html = draw(door(), { many: true });
    expect(html).toContain("Choose files");
    expect(html).toMatch(/<input[^>]*multiple/);
    expect(html).not.toContain("<textarea");
  });
  it("an edit says that a file is there, offers Replace and Remove, and shows no id", () => {
    const html = draw(door(), {}, { photo: { id: ID } });
    expect(html).toContain("File attached");
    expect(html).toContain("Replace");
    expect(html).toContain("Remove File attached from Photo");
    expect(html).not.toContain(ID);
  });
  it("says why it takes no file: in the preview, and with the upload off", () => {
    expect(draw(door({ sample: true }))).toContain(SAMPLE_FILE_LINE);
    fact.on = false;
    const html = draw(door());
    expect(html).toContain(NO_FILE_LINE);
    expect(html).not.toMatch(/<input/);
    expect(html).not.toContain(FILE_TYPES_LINE);
  });
  it("a form with no object, such as the write step of a workflow, keeps its box", () => {
    const html = renderToStaticMarkup(<FormView fields={[PHOTO]} drafts={{ photo: "{{step.file}}" }} errors={{}} formId="f"
      onDraft={() => {}} onBlur={() => {}} onSubmit={() => {}} />);
    expect(html).toContain("{{step.file}}");
    expect(html).not.toMatch(/ type="file"/);
    expect(html).toContain("The id of an uploaded file");
  });
});
