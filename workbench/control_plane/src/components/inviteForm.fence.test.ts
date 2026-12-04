/**
 * OB-1c fence: ONE invite form. Settings and the Get started card both draw
 * `InviteForm`, and neither holds its own call to the invite route.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const SRC = fileURLToPath(new URL("..", import.meta.url));
const read = (rel: string) => readFileSync(SRC + rel, "utf-8");
const code = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

const SETTINGS = "app/settings/organization/OrganizationAdmin.tsx";
const CARD = "lib/shell/GetStartedCard.tsx";

describe("one InviteForm (OB-1c)", () => {
  it.each([SETTINGS, CARD])("%s imports the shared InviteForm and draws it", (rel) => {
    const text = code(read(rel));
    expect(text).toMatch(/import InviteForm from "@\/components\/InviteForm"/);
    expect(text).toMatch(/<InviteForm\b/);
  });
  it.each([SETTINGS, CARD])("%s holds no call to the invite route", (rel) => {
    expect(code(read(rel))).not.toContain("/api/admin/members/invite");
  });
  it("the invite route is called in InviteForm only", () => {
    expect(code(read("components/InviteForm.tsx"))).toContain("/api/admin/members/invite");
  });
  it("the form keeps the seat rules in inviteSeat.ts", () => {
    expect(code(read("components/InviteForm.tsx"))).toContain("@/app/settings/organization/lib/inviteSeat");
  });
  it("no other file in src/ holds the invite route", () => {
    // Allowed: the form, the route handler and its test, and test files.
    const allowed = (rel: string) =>
      rel === "components/InviteForm.tsx" ||
      rel === "app/api/admin/members/invite/route.ts" ||
      /\.(test|spec)\.[tj]sx?$/.test(rel);
    const hits: string[] = [];
    const walk = (dir: string) => {
      for (const entry of readdirSync(dir)) {
        const full = join(dir, entry);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.[tj]sx?$/.test(entry)) {
          const rel = relative(SRC, full).split(sep).join("/");
          if (!allowed(rel) && readFileSync(full, "utf-8").includes("/api/admin/members/invite")) hits.push(rel);
        }
      }
    };
    walk(SRC);
    expect(hits).toEqual([]);
  });
});
