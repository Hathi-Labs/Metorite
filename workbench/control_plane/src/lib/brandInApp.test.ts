/**
 * AROH-3b (task 4244): the words of the signed-in screens. With no `BRAND`,
 * every word is Metorite and none is Aroh. With `BRAND=aroh`, none is
 * Metorite. It imports each `.ts` module of `tests/unit/brand_files/*.txt` and
 * reads its exported words. `tests/unit/test_brand_in_app.py` fences the
 * source of every listed file, `.tsx` too.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const LISTS = join(__dirname, "../../../../tests/unit/brand_files");

const MODULES = readdirSync(LISTS)
  .flatMap((name) => readFileSync(join(LISTS, name), "utf-8").split("\n"))
  .map((line) => line.trim())
  // A route handler needs the Next server, so only its source is fenced.
  .filter((line) => line.endsWith(".ts") && !line.endsWith("/route.ts"));

async function words(raw: string): Promise<string> {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_BRAND", raw);
  const seen: string[] = [];
  for (const file of MODULES) {
    const mod: Record<string, unknown> = await import(join(__dirname, "../..", file));
    seen.push(JSON.stringify(mod) ?? "");
  }
  return seen.join("\n");
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the words of the signed-in screens", () => {
  it("with no BRAND, say Metorite and never Aroh", async () => {
    const text = await words("");
    expect(text).toMatch(/\bMetorite\b/);
    expect(text).not.toMatch(/\bAroh\b/);
  }, 60_000);

  it("with BRAND=aroh, say Aroh and never Metorite", async () => {
    const text = await words("aroh");
    expect(text).toMatch(/\bAroh\b/);
    expect(text).not.toMatch(/\bMetorite\b/);
  }, 60_000);
});
