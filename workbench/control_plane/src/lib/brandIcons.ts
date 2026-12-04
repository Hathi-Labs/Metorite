/**
 * The favicon slot of the brand layer (AROH-3d, Metorite task 4568).
 *
 * The Metorite icons are files: `app/favicon.ico`, `app/icon.svg` and
 * `app/apple-icon.png` (Next metadata files), the three PNGs in `public/`
 * that `app/manifest.ts` names, and the four status-dot icons in `public/`.
 * A brand that is not the default puts its own files in
 * `public/brand/<key>/`, with the same names.
 *
 * `next.config.ts` calls `brandIconRewrites()` at `next build` (and at
 * `next dev` start). For each brand file that exists, it adds a `beforeFiles`
 * rewrite from the Metorite path to the brand file. The default brand gets no
 * rewrite. A brand with no files gets none either, so the Metorite icons
 * serve. Aroh has its ten files since AROH-3e (task 4689):
 * `brand/make_icons.py aroh` writes them.
 *
 * The rewrite keeps the page head the same: `<link rel="icon">` still names
 * `/icon.svg`, and the server answers it with the brand file. `proxy.ts`
 * sees the Metorite path, which `PUBLIC_PAGES` already lets through.
 *
 * ⚠️ `next.config.ts` imports this file with a relative path, so it imports
 * nothing through the `@/` alias. Fence: `brandIcons.test.ts`.
 */
import { DEFAULT_BRAND, type BrandKey } from "./brand";

/** The icon files a brand may replace, by the name Metorite serves them at. */
export const BRAND_ICON_FILES = [
  "favicon.ico",
  "icon.svg",
  "apple-icon.png",
  "icon-192.png",
  "icon-512.png",
  "icon-maskable-512.png",
  // The tab icon with a status dot (`lib/runSignals.ts`). It draws the mark
  // too, so a brand replaces it with the others.
  "favicon-needs.png",
  "favicon-needs.svg",
  "favicon-reply.png",
  "favicon-reply.svg",
] as const;

export type BrandIconRewrite = { source: string; destination: string };

/** Where brand `key` keeps its icon file `file`, relative to `public/`. */
export function brandIconPath(key: BrandKey, file: string): string {
  return `brand/${key}/${file}`;
}

/**
 * The `beforeFiles` rewrites of brand `key`. `exists` answers for a path
 * relative to `public/`. Only a file that exists gets a rewrite.
 */
export function brandIconRewrites(
  key: BrandKey,
  exists: (publicPath: string) => boolean,
): BrandIconRewrite[] {
  if (key === DEFAULT_BRAND) return [];
  return BRAND_ICON_FILES.filter((file) => exists(brandIconPath(key, file))).map((file) => ({
    source: `/${file}`,
    destination: `/${brandIconPath(key, file)}`,
  }));
}
