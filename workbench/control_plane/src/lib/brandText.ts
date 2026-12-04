/**
 * AROH-7c (task 4945): the few words that name the first tenant on a screen.
 *
 * Migration 130 seeds Metorite's first org as "Fracktal Works". A screen that
 * shows that name or its mail domain reads it here, so an Aroh build shows
 * Dewin and a neutral address. This file is the ONLY place in user-visible
 * code that may spell the word. Fence: `brandText.test.ts`.
 *
 * ⚠️ Brand layer only. The table in `brand.ts` is the master of the product
 * name. This file holds copy that the table does not.
 */
import { brand, type BrandKey } from "./brand";

type Words = { company: string; team: string; emailPlaceholder: string };

const WORDS: Record<BrandKey, Words> = {
  metorite: {
    company: "Fracktal Works",
    team: "Fracktal",
    emailPlaceholder: "person@fracktal.in",
  },
  aroh: {
    company: "Dewin",
    team: "Dewin",
    emailPlaceholder: "name@company.com",
  },
};

/** The company name in a placeholder or in the chat persona. */
export function companyName(): string {
  return WORDS[brand().key].company;
}

/** The short team name: "Everyone at <team>". */
export function teamName(): string {
  return WORDS[brand().key].team;
}

/** The example address in a "Work email" field. */
export function emailPlaceholder(): string {
  return WORDS[brand().key].emailPlaceholder;
}
