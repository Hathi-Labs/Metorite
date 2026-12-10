/**
 * The Table and the Board can go into the code frame (L4c-1, task 4883,
 * `ai_studio_rows/L4.md` L4c).
 *
 * This test builds their import closure with the plugin of the kit build
 * (`frameBuild.ts` `kitPlugin`). That build fails on each `next/*` import but
 * `next/link`, on `fetch(` and on `useCachedResource` (L4 pin 4).
 *
 * L4c-2 (task 5076): the kit exports both, and they only show rows there. The last case
 * holds that the whole closure has the frame write switch.
 *
 * L4d-1 (task 4884): the kit exports `StudioDetail`. The second case holds the
 * whole closure of `@cc/ui/blocks`, with the frame-safe Markdown of the Detail.
 *
 * STU-L4b-2 (task 5070): the kit exports `StudioForm`. The third case holds that its record
 * picker is the frame shim, so no part of the app picker is in the closure.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { buildFrameBundle } from "./frameBuild";
import {
  KIT_LINK_SHIM,
  KIT_MARKDOWN_SHIM,
  KIT_PICKER_MODULE,
  KIT_PICKER_SHIM,
  KIT_WRITES_MODULE,
  KIT_WRITES_SHIM,
  refusedIn,
} from "./frameRuntime";

const ROOT = path.resolve(__dirname, "../../..");

const ENTRY = [
  'import StudioTable from "./src/components/studio/StudioTable";',
  'import StudioBoard from "./src/components/studio/StudioBoard";',
  "console.log(StudioTable, StudioBoard);",
].join("\n");

/** Chat modules that reach the router or the network. The grid and the chips import none. */
const CHAT_MODULES = [
  "src/components/genUITemplates.tsx",
  "src/components/CardFieldValue.tsx",
  "src/components/ChatTaskRef.tsx",
  "src/components/FencedText.tsx",
  "src/components/GenUiText.tsx",
  "src/components/MarkdownMessage.tsx",
  "src/components/ControlLink.tsx",
];

describe("the closure of StudioTable and StudioBoard stays inside the frame", () => {
  it("builds with the kit plugin, so it holds no next/navigation, fetch( or useCachedResource", async () => {
    const { inputs } = await buildFrameBundle(ENTRY, ROOT, ROOT);
    // `frame-entry.tsx` is the virtual entry above, not a file.
    const files = inputs.filter((p) => !p.includes("node_modules/") && /\.tsx?$/.test(p) && p !== "frame-entry.tsx");
    for (const f of [
      "src/components/studio/StudioTable.tsx",
      "src/components/studio/StudioBoard.tsx",
      "src/components/genui/DataGrid.tsx",
      "src/components/genui/templateFrame.tsx",
      "src/components/ValueChip.tsx",
      "src/components/ui/EntityPill.tsx",
      KIT_LINK_SHIM,
    ]) expect(files).toContain(f);
    for (const f of CHAT_MODULES) expect(files).not.toContain(f);
    expect(inputs.filter((p) => p.includes("node_modules/next/"))).toEqual([]);
    for (const f of files) {
      const text = readFileSync(path.join(ROOT, f), "utf8");
      expect(text, f).not.toMatch(/from\s+["']next\/(?!link["'])/);
      expect(refusedIn(text), f).toEqual([]);
    }
  }, 120_000);
});

/** The modules of chat Markdown and pills that the Detail must not bring into the frame. */
const NOT_IN_THE_KIT = [
  "MarkdownMessage",
  "CardFieldValue",
  "ChatTaskRef",
  "ChatEntityPill",
  "ArtifactLink",
  "ProjectLinkPill",
  "detailMarkdown",
  "refractor",
  "prismjs",
  "react-syntax-highlighter",
  "rehype-raw",
];

describe("the closure of @cc/ui/blocks holds the Detail and stays inside the frame", () => {
  it("draws its Markdown with the frame renderer, and holds no chat, router or highlighter module", async () => {
    const { inputs } = await buildFrameBundle('import * as kit from "@cc/ui/blocks"; console.log(kit);', ROOT, ROOT);
    const files = inputs.filter((p) => !p.includes("node_modules/") && /\.tsx?$/.test(p) && p !== "frame-entry.tsx");
    for (const f of [
      "src/components/studio/StudioDetail.tsx",
      "src/components/ValueChip.tsx",
      "src/components/markdownComponents.tsx",
      KIT_MARKDOWN_SHIM,
      KIT_LINK_SHIM,
    ]) expect(files).toContain(f);
    for (const name of NOT_IN_THE_KIT) expect(inputs.filter((p) => p.includes(name)), name).toEqual([]);
    // `next/link` resolves to the shim, so no file of Next is an input.
    expect(inputs.filter((p) => p.includes("node_modules/next/"))).toEqual([]);
    for (const f of files) {
      const text = readFileSync(path.join(ROOT, f), "utf8");
      expect(text, f).not.toMatch(/from\s+["']next\/(?!link["'])/);
      expect(refusedIn(text), f).toEqual([]);
    }
  }, 120_000);
});

/** The app picker and each module that takes it to the network. */
const APP_PICKER = [
  "src/components/studio/formPicker.ts",
  "src/lib/studio/relationPick.ts",
  "src/lib/studio/corePick.ts",
  "src/lib/studio/relatedPick.ts",
  "src/lib/studio/realDoor.ts",
  "src/lib/studio/packagePreview.ts",
];

describe("the closure of @cc/ui/blocks holds the Form with the frame picker", () => {
  it("swaps the picker module, and holds no part of the app picker", async () => {
    const { inputs } = await buildFrameBundle('import { StudioForm } from "@cc/ui/blocks"; console.log(StudioForm);', ROOT, ROOT);
    const files = inputs.filter((p) => !p.includes("node_modules/") && /\.tsx?$/.test(p) && p !== "frame-entry.tsx");
    for (const f of ["src/components/studio/StudioForm.tsx", KIT_PICKER_SHIM, "src/lib/studio/relationDraft.ts"]) {
      expect(files).toContain(f);
    }
    for (const f of APP_PICKER) expect(files).not.toContain(f);
    // The swap names the module that the Form imports.
    expect(readFileSync(path.join(ROOT, "src/components/studio/StudioForm.tsx"), "utf8")).toContain(`from "${KIT_PICKER_MODULE}"`);
    expect(inputs.filter((p) => p.includes("node_modules/next/"))).toEqual([]);
    for (const f of files) {
      const text = readFileSync(path.join(ROOT, f), "utf8");
      expect(text, f).not.toMatch(/from\s+["']next\/(?!link["'])/);
      expect(text, f).not.toMatch(/["']next\/navigation["']/);
      expect(refusedIn(text), f).toEqual([]);
    }
  }, 120_000);

  it("the app module and the frame shim export the same names", async () => {
    const app = await import("@/components/studio/formPicker");
    const shim = await import("./kitFormPicker");
    expect(Object.keys(shim).sort()).toEqual(Object.keys(app).sort());
    expect(app.RELATIONS_READ_ONLY).toBe(false);
    expect(shim.RELATIONS_READ_ONLY).toBe(true);
    expect(app.NATIVE_SUBMIT).toBe(true);
    expect(shim.NATIVE_SUBMIT).toBe(false);
    // STU-L1c: only the frame form waits for a card, so the app form keeps its submit.
    expect(app.SAVE_WAITS_FOR_APPROVAL).toBe(false);
    expect(shim.SAVE_WAITS_FOR_APPROVAL).toBe(true);
  });
});

describe("the closure of @cc/ui/blocks holds the Table and the Board with no write", () => {
  it("holds both blocks and the frame switch, and no app switch, chat module or router", async () => {
    const { inputs } = await buildFrameBundle('import * as kit from "@cc/ui/blocks"; console.log(kit);', ROOT, ROOT);
    const files = inputs.filter((p) => !p.includes("node_modules/") && /\.tsx?$/.test(p) && p !== "frame-entry.tsx");
    for (const f of ["src/components/studio/StudioTable.tsx", "src/components/studio/StudioBoard.tsx", KIT_WRITES_SHIM]) {
      expect(files).toContain(f);
    }
    expect(files).not.toContain("src/components/studio/gridWrites.ts");
    for (const f of CHAT_MODULES) expect(files).not.toContain(f);
    // The swap names the module that both blocks import. A relative import would pass the swap by.
    for (const f of ["src/components/studio/StudioTable.tsx", "src/components/studio/StudioBoard.tsx"]) {
      const text = readFileSync(path.join(ROOT, f), "utf8");
      expect(text, f).toContain(`from "${KIT_WRITES_MODULE}"`);
      expect(text, f).not.toMatch(/from\s+["']\.\/gridWrites["']/);
    }
    expect(inputs.filter((p) => p.includes("node_modules/next/"))).toEqual([]);
    for (const f of files) {
      const text = readFileSync(path.join(ROOT, f), "utf8");
      expect(text, f).not.toMatch(/from\s+["']next\/(?!link["'])/);
      expect(refusedIn(text), f).toEqual([]);
    }
  }, 120_000);
});
