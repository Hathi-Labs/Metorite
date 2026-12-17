/**
 * Plain words for the Aroh look (AROH-10i, Metorite task 6129).
 *
 * The Aroh look shows no em dash in a visible string. A Metorite build must
 * not change by one pixel, so the strings keep their dash in the source, and
 * `plain()` takes it out at render time, in an Aroh build only. It reads the
 * brand through `arohLook()`, the one helper of `brand.ts`.
 *
 * The rules, in order:
 * 1. A string that is only a dash (the mark of an empty cell) becomes an en
 *    dash.
 * 2. A dash with a space on each side becomes a comma.
 * 3. A dash at the end of a string becomes a colon.
 * 4. Any other dash becomes a comma and a space.
 *
 * Fence: `src/lib/plain.test.ts`. It fails on an em dash in a string of the
 * app that does not go through `plain()`, `DASH` or `<Plain>`.
 */
import { arohLook } from "./brand";

const EM = "—";
const EN = "–";

/** The words `s` with no em dash, in an Aroh build. Metorite gets `s` unchanged. */
export function plain(s: string): string {
  if (!arohLook() || !s.includes(EM)) return s;
  if (s.trim() === EM) return s.replace(EM, EN);
  return s
    .replace(/\s+—\s+/g, ", ")
    .replace(/\s*—\s*$/, ":")
    .replace(/\s*—\s*/g, ", ");
}

/** The mark of an empty cell: an em dash for Metorite, an en dash for Aroh. */
export const DASH = plain(EM);
