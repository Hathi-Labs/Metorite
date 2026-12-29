/**
 * The pure rules of "Make owner" (task 6438): which roster row shows the
 * button, the confirm question, the BFF body, the rank, and the one line
 * that names both results.
 */
import { describe, expect, it } from "vitest";
import type { MemberRow } from "./format";
import {
  isSplitAnswer,
  makeOwnerLine,
  makeOwnerSummary,
  mayMakeOwner,
  readMakeOwnerRequest,
  rowOffersMakeOwner,
  showMakeOwner,
} from "./makeOwner";

const row = (role: string, status: string): MemberRow => ({
  email: "ana@acme.test",
  role,
  status,
  seats: [],
});

describe("showMakeOwner", () => {
  it("shows on an active or invited non-owner row on Aroh", () => {
    expect(showMakeOwner(row("member", "active"), "aroh")).toBe(true);
    expect(showMakeOwner(row("admin", "active"), "aroh")).toBe(true);
    expect(showMakeOwner(row("member", "invited"), "aroh")).toBe(true);
  });

  it("is hidden on a row that is owner now", () => {
    expect(showMakeOwner(row("owner", "active"), "aroh")).toBe(false);
    expect(showMakeOwner(row("owner", "invited"), "aroh")).toBe(false);
  });

  it("is hidden on a removed or suspended row", () => {
    expect(showMakeOwner(row("member", "removed"), "aroh")).toBe(false);
    expect(showMakeOwner(row("member", "suspended"), "aroh")).toBe(false);
  });

  it("is hidden on the Metorite brand", () => {
    expect(showMakeOwner(row("member", "active"), "metorite")).toBe(false);
  });
});

describe("makeOwnerLine", () => {
  it("names the org, and says that the other owners stay", () => {
    // The dialog names the person beside it: `seatTiers.test.ts` of the page.
    const p = makeOwnerLine("acme");
    expect(p).toContain("acme");
    expect(p).toContain("Other owners stay");
  });
});

describe("readMakeOwnerRequest", () => {
  it("reads a good body", () => {
    expect(
      readMakeOwnerRequest({ org_slug: " acme ", email: "a@b.c", confirm: "a@b.c" }),
    ).toEqual({ ok: true, req: { slug: "acme", email: "a@b.c" } });
  });

  it("refuses a missing slug, a missing email and a wrong confirm", () => {
    expect(readMakeOwnerRequest({ email: "a@b.c", confirm: "a@b.c" }).ok).toBe(false);
    expect(readMakeOwnerRequest({ org_slug: "acme", confirm: "" }).ok).toBe(false);
    expect(
      readMakeOwnerRequest({ org_slug: "acme", email: "a@b.c", confirm: "A@b.c" }).ok,
    ).toBe(false);
    expect(readMakeOwnerRequest(null).ok).toBe(false);
  });
});

describe("mayMakeOwner", () => {
  it("admits an editor, an admin and the break-glass token", () => {
    expect(mayMakeOwner({ method: "session", actor: "x", role: "editor" })).toBeNull();
    expect(mayMakeOwner({ method: "session", actor: "x", role: "admin" })).toBeNull();
    expect(mayMakeOwner({ method: "breakglass", actor: null, role: null })).toBeNull();
  });

  it("refuses a viewer and an unknown role", () => {
    expect(mayMakeOwner({ method: "session", actor: "x", role: "viewer" })).toMatch(/editor/);
    expect(mayMakeOwner({ method: "session", actor: "x", role: null })).toMatch(/editor/);
  });
});

describe("makeOwnerSummary", () => {
  it("names both planes for a change", () => {
    const text = JSON.stringify({
      registry: { changed: true },
      tenant: { changed: true, roles: ["owner", "admin"] },
    });
    expect(makeOwnerSummary("ana@acme.test", text)).toBe(
      "ana@acme.test is an owner. Console: billing owner now. " +
        "App: owner now (roles: owner, admin).",
    );
  });

  it("says when each plane was already owner", () => {
    const text = JSON.stringify({
      registry: { changed: false },
      tenant: { changed: false, roles: ["owner"] },
    });
    expect(makeOwnerSummary("ana@acme.test", text)).toBe(
      "ana@acme.test is an owner. Console: already a billing owner. " +
        "App: already an owner.",
    );
  });
});

describe("isSplitAnswer", () => {
  it("reads the split mark of the BFF, and nothing else", () => {
    expect(isSplitAnswer(JSON.stringify({ split: true, refused_by: "tenant" }))).toBe(true);
    expect(isSplitAnswer(JSON.stringify({ refused_by: "tenant" }))).toBe(false);
    expect(isSplitAnswer(JSON.stringify({ split: "yes" }))).toBe(false);
    expect(isSplitAnswer("no answer")).toBe(false);
  });
});

describe("rowOffersMakeOwner", () => {
  it("keeps the button on a split row, although the registry says owner", () => {
    const m = row("owner", "active");
    expect(rowOffersMakeOwner(m, "aroh", [], [])).toBe(false);
    expect(rowOffersMakeOwner(m, "aroh", [], [m.email])).toBe(true);
  });

  it("drops the button once the row is made owner on this screen", () => {
    const m = row("member", "active");
    expect(rowOffersMakeOwner(m, "aroh", [], [])).toBe(true);
    expect(rowOffersMakeOwner(m, "aroh", [m.email], [m.email])).toBe(false);
  });

  it("never offers it off Aroh, or on a removed row", () => {
    expect(rowOffersMakeOwner(row("owner", "active"), "metorite", [], ["ana@acme.test"])).toBe(false);
    expect(rowOffersMakeOwner(row("member", "removed"), "aroh", [], ["ana@acme.test"])).toBe(false);
  });
});
