/**
 * OB-1c fence: ONE invite form. Settings and the Get started card both draw
 * `InviteForm`, and neither holds its own call to the invite route.
 */
import { readFileSync } from "node:fs";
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
});
