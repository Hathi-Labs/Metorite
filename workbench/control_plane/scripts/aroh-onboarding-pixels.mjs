// Writes `src/components/onboarding/arohOnboardingPixels.json` (AROH-10f, task 6050).
//
//   node scripts/aroh-onboarding-pixels.mjs
//
// The Aroh onboarding frame puts text on a photograph. The fence
// `src/components/onboarding/arohOnboarding.test.ts` measures the contrast of
// that text on the real pixels. A unit test must not decode an image, so this
// script decodes each photograph once and keeps a coarse grid of its colours.
//
// For each photograph and each of two reference windows, the grid is the
// picture as the frame draws it: `background-size: cover`, the position of
// the stylesheet, and the mirror of the night field. Each cell is the mean
// colour of its block, as six hex digits with no mark before them.
//
// The file also keeps the SHA-256 of each photograph. The fence compares it
// with the file in `public/`. Run this script again when a photograph changes.
//
// `sharp` comes with Next. It is not a direct dependency of this package.
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import sharp from "sharp";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const PHOTOS = `${ROOT}public/onboarding/aroh/`;
const OUT = `${ROOT}src/components/onboarding/arohOnboardingPixels.json`;

/** The reference windows, and the grid of each one. A cell is about 60 px. */
const WINDOWS = {
  desktop: { width: 1440, height: 900, columns: 24, rows: 15 },
  phone: { width: 390, height: 844, columns: 8, rows: 17 },
};

/** How the stylesheet draws each photograph. Keep it equal to the colour block. */
// `--ao-photo-at` and `--ao-photo-flip` of the colour block say the same.
const DRAWN = {
  sky: { position: "bottom", mirror: false },
  meadow: { position: "bottom", mirror: false },
  aura: { position: "bottom", mirror: false },
  night: { position: "centre", mirror: true },
};

const hex = (n) => n.toString(16).padStart(2, "0");

const out = { windows: WINDOWS, photos: {} };
for (const [name, drawn] of Object.entries(DRAWN)) {
  const path = `${PHOTOS}${name}.webp`;
  const grids = {};
  for (const [key, w] of Object.entries(WINDOWS)) {
    let image = sharp(path).resize(w.width, w.height, { fit: "cover", position: drawn.position });
    if (drawn.mirror) image = image.flop();
    const cells = await sharp(await image.removeAlpha().png().toBuffer())
      .resize(w.columns, w.rows, { fit: "fill", kernel: "cubic" })
      .raw()
      .toBuffer();
    let grid = "";
    for (let i = 0; i < cells.length; i += 3) grid += hex(cells[i]) + hex(cells[i + 1]) + hex(cells[i + 2]);
    grids[key] = grid;
  }
  out.photos[name] = {
    sha256: createHash("sha256").update(readFileSync(path)).digest("hex"),
    mirror: drawn.mirror,
    position: drawn.position,
    grids,
  };
}
writeFileSync(OUT, `${JSON.stringify(out, null, 2)}\n`, "utf8");
console.log(`wrote ${OUT}`);
