// Writes `src/components/onboarding/arohOnboardingPixels.json` (AROH-10f, task 6050).
//
//   node scripts/aroh-onboarding-pixels.mjs
//
// The Aroh onboarding frame puts text on a photograph. The fence
// `src/components/onboarding/arohOnboarding.test.tsx` measures the contrast of
// that text on the real pixels. A unit test must not decode an image, so this
// script decodes each photograph once and keeps a grid of its colours.
//
// For each photograph and each reference window, the grid is the picture as
// the frame draws it: `background-size: cover`, the position and the mirror
// of the stylesheet, and the taller box of the night field.
//
// A cell is about 60 px. A mean of 60 px hides a thin bright or dark part, such
// as the town lights of the night field. So each cell keeps three colours,
// each as six hex digits with no mark before them:
//   mean  : the mean colour of the cell.
//   dark  : the darkest 8 px spot of the cell.
//   light : the lightest 8 px spot of the cell.
// 8 px is about half the height of a letter of the lead text.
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

/** The side of a spot, in px. */
const SPOT = 8;

/**
 * The reference windows, and the grid of each one. The two tall windows are
 * the set-up form, which makes the frame taller than the screen.
 */
const WINDOWS = {
  desktop: { width: 1440, height: 900, columns: 24, rows: 15 },
  desktopTall: { width: 1440, height: 1200, columns: 24, rows: 20 },
  phone: { width: 390, height: 844, columns: 8, rows: 17 },
  phoneTall: { width: 390, height: 1250, columns: 8, rows: 25 },
};

/**
 * How the stylesheet draws each photograph. Keep it equal to the colour block:
 * `--ao-photo-at`, `--ao-photo-flip` and `--ao-photo-inset`. `grow` is the
 * part of the frame height that the box of the photograph adds below it.
 */
const DRAWN = {
  sky: { position: "bottom", mirror: false, grow: 0 },
  meadow: { position: "bottom", mirror: false, grow: 0 },
  aura: { position: "bottom", mirror: false, grow: 0 },
  night: { position: "centre", mirror: true, grow: 0.64 },
};

const hex = (n) => Math.round(n).toString(16).padStart(2, "0");
const linear = (c) => (c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4);
const luminance = ([r, g, b]) => 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);

const out = { spot: SPOT, windows: WINDOWS, photos: {} };
for (const [name, drawn] of Object.entries(DRAWN)) {
  const path = `${PHOTOS}${name}.webp`;
  const grids = {};
  for (const [key, w] of Object.entries(WINDOWS)) {
    const boxHeight = Math.round(w.height * (1 + drawn.grow));
    let image = sharp(path).resize(w.width, boxHeight, { fit: "cover", position: drawn.position });
    if (drawn.mirror) image = image.flop();
    // The frame shows the top of the box, and clips the rest.
    const drawnPng = await image.removeAlpha().png().toBuffer();
    const { data } = await sharp(drawnPng)
      .extract({ left: 0, top: 0, width: w.width, height: w.height })
      .raw()
      .toBuffer({ resolveWithObject: true });
    const cellW = w.width / w.columns;
    const cellH = w.height / w.rows;
    const grid = { mean: "", dark: "", light: "" };
    for (let r = 0; r < w.rows; r++) {
      for (let c = 0; c < w.columns; c++) {
        const x0 = Math.round(c * cellW);
        const x1 = Math.round((c + 1) * cellW);
        const y0 = Math.round(r * cellH);
        const y1 = Math.round((r + 1) * cellH);
        const sum = [0, 0, 0];
        let count = 0;
        let dark = null;
        let light = null;
        for (let sy = y0; sy < y1; sy += SPOT) {
          for (let sx = x0; sx < x1; sx += SPOT) {
            const spot = [0, 0, 0];
            let n = 0;
            for (let y = sy; y < Math.min(sy + SPOT, y1); y++) {
              for (let x = sx; x < Math.min(sx + SPOT, x1); x++) {
                const i = (y * w.width + x) * 3;
                for (let k = 0; k < 3; k++) spot[k] += data[i + k];
                n++;
              }
            }
            for (let k = 0; k < 3; k++) sum[k] += spot[k];
            count += n;
            const colour = spot.map((v) => v / n);
            const l = luminance(colour);
            if (!dark || l < dark.l) dark = { l, colour };
            if (!light || l > light.l) light = { l, colour };
          }
        }
        grid.mean += sum.map((v) => hex(v / count)).join("");
        grid.dark += dark.colour.map(hex).join("");
        grid.light += light.colour.map(hex).join("");
      }
    }
    grids[key] = grid;
  }
  out.photos[name] = {
    sha256: createHash("sha256").update(readFileSync(path)).digest("hex"),
    ...drawn,
    grids,
  };
}
writeFileSync(OUT, `${JSON.stringify(out, null, 2)}\n`, "utf8");
console.log(`wrote ${OUT}`);
