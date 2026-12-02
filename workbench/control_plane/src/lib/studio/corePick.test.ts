/**
 * STU-REL-R4b-2 fence: a Studio relation to a CRM core target searches the CRM list by name.
 *
 * The search goes through `api.listRecords` of the CRM, the one way to call `/api/crm`. The test
 * stubs `fetch`, so it reads the real path of that client. A hit never names its record by its id,
 * and a refusal never shows the message of the error.
 *
 * Mutations (each was run, and each turned this file red):
 * M1. `CORE_ENTITY` maps `crm.company` to `contacts`: "searches the list of the CRM".
 * M2. `searchCore` names a hit with no name by its id: "reads (untitled)".
 * M3. `corePickFailed` returns the message of a 403: "gives the same fixed words".
 * M4. `searchCore` keeps the ids of `exclude`: "drops the records that the field holds".
 */
import { readdirSync, readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CrmError, TRY_AGAIN } from "@/app/crm/lib/api";

import {
  CORE_ENTITY, CORE_PICK_PAGE, CRM_SEARCH_REFUSED, UNTITLED, corePickFailed, corePickTarget, searchCore,
} from "./corePick";

const ACME = "11111111-aaaa-4aaa-8aaa-111111111111";
const BLANK = "22222222-bbbb-4bbb-8bbb-222222222222";
const HELD = "33333333-cccc-4ccc-8ccc-333333333333";

const calls: string[] = [];
let answer: { status: number; body: unknown } = { status: 200, body: { rows: [], total: 0 } };

beforeEach(() => {
  calls.length = 0;
  answer = { status: 200, body: { rows: [], total: 0 } };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    calls.push(url);
    return new Response(JSON.stringify(answer.body), { status: answer.status });
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the CRM pick target", () => {
  it("maps each CRM core target and the alias to its CRM list", () => {
    expect(corePickTarget("crm.lead")).toEqual({ core: "crm.lead", entity: "leads", label: "Lead" });
    expect(corePickTarget("crm.contact")).toEqual({ core: "crm.contact", entity: "contacts", label: "Contact" });
    expect(corePickTarget("crm.company")).toEqual({ core: "crm.company", entity: "organizations", label: "Company" });
    expect(corePickTarget("crm.deal")).toEqual({ core: "crm.deal", entity: "deals", label: "Deal" });
    expect(corePickTarget("crm.account")).toEqual({ core: "crm.company", entity: "organizations", label: "Company" });
    expect(Object.keys(CORE_ENTITY)).toEqual(["crm.lead", "crm.contact", "crm.company", "crm.deal"]);
  });

  it("gives no target for another dotted target or a bare name", () => {
    for (const to of ["crm.product", "crm.organization", "crm.widget", "task", "customer", "", undefined]) {
      expect(corePickTarget(to)).toBeNull();
    }
  });
});

describe("the CRM search", () => {
  it.each([
    ["crm.lead", "leads"], ["crm.contact", "contacts"], ["crm.company", "organizations"],
    ["crm.deal", "deals"], ["crm.account", "organizations"],
  ])("searches the list of the CRM for %s, 10 hits with the words", async (to, entity) => {
    await searchCore(corePickTarget(to)!, "  acme ");
    expect(calls).toEqual([`/api/crm/${entity}?q=acme&page_size=${CORE_PICK_PAGE}`]);
    expect(CORE_PICK_PAGE).toBe(10);
  });

  it("asks the first records when the box is empty", async () => {
    await searchCore(corePickTarget("crm.deal")!, "");
    expect(calls).toEqual(["/api/crm/deals?page_size=10"]);
  });

  it("names each hit by the CRM name of its kind", async () => {
    answer.body = { rows: [{ id: ACME, lead_name: "Acme lead" }], total: 1 };
    expect(await searchCore(corePickTarget("crm.lead")!, "a")).toEqual([{ id: ACME, name: "Acme lead" }]);
    answer.body = { rows: [{ id: ACME, first_name: "Asha", last_name: "Rao" }], total: 1 };
    expect(await searchCore(corePickTarget("crm.contact")!, "a")).toEqual([{ id: ACME, name: "Asha Rao" }]);
    answer.body = { rows: [{ id: ACME, name: "Acme Plant" }], total: 1 };
    expect(await searchCore(corePickTarget("crm.account")!, "a")).toEqual([{ id: ACME, name: "Acme Plant" }]);
  });

  it.each([
    ["crm.lead", { lead_name: "  " }], ["crm.contact", { first_name: "", last_name: null }],
    ["crm.company", { name: "" }], ["crm.deal", {}],
  ])("reads (untitled) for a record of %s with no name, and never its id", async (to, row) => {
    answer.body = { rows: [{ id: BLANK, ...row }], total: 1 };
    const hits = await searchCore(corePickTarget(to)!, "x");
    expect(hits).toEqual([{ id: BLANK, name: UNTITLED }]);
    expect(UNTITLED).toBe("(untitled)");
    expect(JSON.stringify(hits.map((h) => h.name))).not.toContain(BLANK);
  });

  it("reads (untitled) for a name that only repeats the id of the record", async () => {
    // The same id with dashes, without dashes, and in capitals: none of them is a name.
    for (const text of [BLANK, BLANK.replace(/-/g, ""), BLANK.toUpperCase()]) {
      answer.body = { rows: [{ id: BLANK, name: text }], total: 1 };
      const hits = await searchCore(corePickTarget("crm.company")!, "x");
      expect(hits).toEqual([{ id: BLANK, name: UNTITLED }]);
    }
  });

  it("drops the records that the field holds, and a row with no id", async () => {
    answer.body = { rows: [{ id: HELD, name: "Held" }, { id: ACME, name: "Acme" }, { name: "No id" }], total: 3 };
    expect(await searchCore(corePickTarget("crm.company")!, "a", [HELD])).toEqual([{ id: ACME, name: "Acme" }]);
  });
});

describe("a failed CRM search", () => {
  it("gives the same fixed words for a 403 and a 404, never the message", async () => {
    for (const status of [403, 404]) {
      answer = { status, body: { detail: "crm_access_denied: group sales only" } };
      const error = await searchCore(corePickTarget("crm.company")!, "a").catch((e: unknown) => e);
      expect(error).toBeInstanceOf(CrmError);
      expect(corePickFailed(error)).toBe(CRM_SEARCH_REFUSED);
    }
    expect(CRM_SEARCH_REFUSED).toBe("You cannot search the CRM.");
  });

  it("gives the fixed words of the CRM for each other failure", () => {
    expect(corePickFailed(new CrmError("database is down at db.py:12", 500))).toBe(TRY_AGAIN);
    expect(corePickFailed(new Error("TypeError: fetch failed"))).toBe(TRY_AGAIN);
    expect(corePickFailed("x")).toBe(TRY_AGAIN);
  });
});

describe("the one CRM client", () => {
  it("lib/studio calls /api/crm only through the CRM client, with no fetch of its own", () => {
    const dir = new URL("./", import.meta.url);
    const files = readdirSync(dir).filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f));
    expect(files).toContain("corePick.ts");
    for (const f of files) {
      const src = readFileSync(new URL(f, dir), "utf8");
      expect(src, f).not.toMatch(/fetch\s*\(\s*[`"'][^`"']*\/api\/crm/);
    }
    const core = readFileSync(new URL("corePick.ts", dir), "utf8");
    expect(core).toContain('from "@/app/crm/lib/api"');
    expect(core).not.toMatch(/\bfetch\s*\(/);
  });
});
