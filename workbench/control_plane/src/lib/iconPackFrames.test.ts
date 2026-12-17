/**
 * The icon pack and the sandboxed frames (AROH-10h, Metorite task 6080).
 *
 * `lib/icons.tsx` reads the brand when it loads, so that a Metorite build
 * drops the Phosphor glyphs. Two esbuild builds take that file into a frame:
 * the artifact compile (`lib/compileArtifact.ts`) and the kit build of a
 * custom screen (`lib/studio/frameBuild.ts`). A frame has no `process`. So
 * each build defines the brand as empty. Three results, and this file holds
 * them:
 *
 * 1. No bundle keeps the read of `process.env`. A bundle that kept it would
 *    stop at its first line in the frame.
 * 2. No bundle holds a Phosphor glyph, in each brand of the server. A frame
 *    draws Lucide: the kit shim of a custom screen has Lucide geometry.
 * 3. The kit shim exports what `components/Icon.tsx` imports.
 */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";

import { compileArtifact } from "./compileArtifact";
import { buildFrameBundle } from "./studio/frameBuild";

const ROOT = path.resolve(fileURLToPath(new URL("../..", import.meta.url)));

/** A frame entry that draws one icon through the seam. */
const ENTRY = `
import Icon, { themedIcon } from "@/components/Icon";
console.log(Icon, themedIcon("Home"));
`;

/** An artifact that draws through the kit. */
const ARTIFACT = `
import { Card, Icon, Stat } from "@cc/ui";
export default function A() {
  return <Card title="Icons"><Icon name="rocket" /><Stat label="Open" value={3} /></Card>;
}
`;

/** Each Phosphor glyph draws on this grid. A Lucide glyph draws on 24. */
const PHOSPHOR_GRID = "0 0 256 256";

afterEach(() => {
  vi.unstubAllEnvs();
});

// Each case starts a real esbuild build (see `compileArtifact.test.ts`).
describe("a frame bundle draws Lucide, in each brand of the server", { timeout: 60_000 }, () => {
  for (const brandValue of ["", "aroh"]) {
    it(`BRAND="${brandValue}": the kit build holds no brand read and no Phosphor glyph`, async () => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brandValue);
      const { js, inputs } = await buildFrameBundle(ENTRY, ROOT, ROOT);
      // esbuild reads each glyph file, and then drops each one from the output.
      expect(inputs).toContain("src/lib/icons.tsx");
      expect(js).toContain("lucide");
      expect(js).not.toContain("NEXT_PUBLIC_BRAND");
      expect(js).not.toContain(PHOSPHOR_GRID);
    });

    it(`BRAND="${brandValue}": the runtime build of a screen takes the shim, with its exports`, async () => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brandValue);
      const { js, inputs } = await buildFrameBundle(ENTRY, ROOT, ROOT, { iconShim: true });
      expect(inputs).toContain("src/lib/studio/kitIcon.tsx");
      expect(inputs).not.toContain("src/lib/icons.tsx");
      expect(inputs.filter((file) => /@phosphor-icons|lucide-react/.test(file))).toEqual([]);
      expect(js).not.toContain("NEXT_PUBLIC_BRAND");
    });

    it(`BRAND="${brandValue}": an artifact bundle holds no brand read and no Phosphor glyph`, async () => {
      vi.stubEnv("NEXT_PUBLIC_BRAND", brandValue);
      const res = await compileArtifact(ARTIFACT);
      expect(res.ok, res.ok ? "" : res.error).toBe(true);
      if (!res.ok) return;
      expect(res.js).not.toContain("NEXT_PUBLIC_BRAND");
      expect(res.js).not.toContain(PHOSPHOR_GRID);
    });
  }
});
