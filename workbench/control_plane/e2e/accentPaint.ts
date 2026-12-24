/** Shared by the accent ink specs (UI-INK, task 4788). */
import type { Page } from "@playwright/test";

export const ACCENTS: Array<string | null> = [
  null, // the app's own blue
  "hsl(206 100% 42%)", // Azure, the accent of the owner's report
  "hsl(258 60% 55%)",
  "hsl(158 64% 38%)",
  "hsl(32 95% 48%)",
  "hsl(347 77% 50%)",
  "#0a84ff",
  "#ffcc00",
  "#14213d",
];

/** Store an accent as Settings → Appearance does, then load the page again. */
export async function useAccent(page: Page, accent: string | null) {
  await page.evaluate((a) => {
    for (const key of Object.keys(localStorage)) if (key.startsWith("cc-accent")) localStorage.removeItem(key);
    // A signed-in member's keys carry a scope (`cc-accent:<email>|<org>`).
    const scope = localStorage.getItem("cc-appearance-scope");
    if (a) localStorage.setItem(scope ? `cc-accent:${scope}` : "cc-accent", a);
  }, accent);
  await page.reload();
  await page.waitForLoadState("domcontentloaded");
  if (accent) {
    // The store writes the pair once it reads the stored accent.
    await page.waitForFunction(() => document.documentElement.style.getPropertyValue("--primary-foreground") !== "");
  }
}

export async function useModeAndBrand(page: Page, light: boolean, brand: string | null) {
  await page.evaluate(
    ([isLight, name]) => {
      const root = document.documentElement;
      root.classList.toggle("light", isLight as boolean);
      if (name) root.setAttribute("data-brand", name as string);
      else root.removeAttribute("data-brand");
    },
    [light, brand] as const,
  );
}
