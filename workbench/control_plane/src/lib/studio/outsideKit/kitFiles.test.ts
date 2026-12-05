// The made files of the outside kit equal a fresh build (ONE-6, task 5278).
//
// `scripts/build-studio-kit.mjs` makes `types/cc.d.ts`, `types/ui-kit.d.ts` and `mock/door.ts` in
// `packages/acb_playbook/acb_playbook/studio_kit/` from the source of this app. A hand edit of a
// made file, or a change of the kit source with no new build, turns this test red.
//
// Mutations, each turns a case red:
//   - add an export to `lib/artifactUiBlocks.ts` and do not run the script -> "equal a fresh build".
//   - drop `Icon` from the kit -> "the UI kit types hold each block".
import { describe, expect, it } from "vitest";

import { kitFiles, staleFiles } from "../../../../scripts/build-studio-kit.mjs";

describe("the made files of the outside kit", () => {
  const files = kitFiles();

  it("equal a fresh build. Run: node scripts/build-studio-kit.mjs", () => {
    expect(staleFiles(files)).toEqual([]);
  });

  it("the UI kit types hold each block and the door", () => {
    const ui = files["types/ui-kit.d.ts"];
    for (const name of ["StudioTable", "StudioBoard", "StudioForm", "StudioDetail", "StudioStat", "Tabs", "Button", "Icon", "useToast"]) {
      expect(ui).toMatch(new RegExp(`export declare (function|const) ${name}\\b`));
    }
    expect(ui).toMatch(/export interface StudioDataDoor\b/);
    expect(ui).not.toMatch(/import\("/);
  });

  it("the cc types declare window.cc with the door only", () => {
    const cc = files["types/cc.d.ts"];
    expect(cc).toMatch(/interface Window \{\n\s+cc: ScreenSdk;/);
    expect(cc).toMatch(/read\(source: StudioSource\)/);
    expect(cc).not.toMatch(/storage|tools|import\(/);
  });
}, 120_000);
