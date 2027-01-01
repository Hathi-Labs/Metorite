/**
 * MT-1k: a save names the organization that its page was opened for.
 *
 * Spec: `project-docs/specs/saas_multitenancy.md` §11 MT-1k.
 *
 * Mutations. Each one turns this file red:
 * - `fixPageAccount` drops `if (fixed) return`;
 * - it keeps an answer with one of the two values;
 * - it drops its `try`;
 * - a save drops `pageAccountHeaders()`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getFormsApi } from "@/app/crm/lib/forms/formsApi";
import type { FormIn } from "@/app/crm/lib/forms/types";
import { formsErrorMessage } from "@/app/crm/lib/forms/formsErrors";
import { createPage } from "@/app/knowledge/lib/api";
import { saveFailure } from "@/app/settings/agents/guidance";
import { fixPageAccount, pageAccountHeaders, resetPageAccountForTest } from "@/lib/pageAccount";

const ORG = "11111111-1111-4111-8111-111111111111";
const MEMBER = "22222222-2222-4222-8222-222222222222";
const OTHER = "33333333-3333-4333-8333-333333333333";
const NAMED = { "X-Expected-Organization": ORG, "X-Expected-Member": MEMBER };
const SENTENCE =
  "Your account changed since you opened this page, so nothing was saved. Copy your text, then load the page again.";
const REFUSED = { detail: { code: "other_organization", message: SENTENCE } };

type Call = { url: string; init?: RequestInit };
function answer(status: number, body: unknown): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
  return calls;
}

beforeEach(() => resetPageAccountForTest());
afterEach(() => vi.unstubAllGlobals());

describe("the account of the page", () => {
  it("names nothing before the first complete answer", () => {
    expect(pageAccountHeaders()).toEqual({});
    fixPageAccount({ user_id: MEMBER, organization: {} });
    fixPageAccount({ user_id: "", organization: { id: ORG } });
    fixPageAccount({ user_id: MEMBER, organization: { id: "acme" } });
    expect(pageAccountHeaders()).toEqual({});
  });

  it.each([
    ["null", null],
    ["undefined", undefined],
    ["a text", "x"],
    ["no organization key", { user_id: MEMBER }],
    ["a null organization", { user_id: MEMBER, organization: null }],
    ["ids of another type", { user_id: 7, organization: { id: [ORG] } }],
    ["an answer that throws", { get organization() { throw new Error("x"); } }],
  ])("fixes nothing from %s, and does not throw", (_name, strange) => {
    expect(() => fixPageAccount(strange as unknown as Parameters<typeof fixPageAccount>[0])).not.toThrow();
    expect(pageAccountHeaders()).toEqual({});
    fixPageAccount({ user_id: MEMBER, organization: { id: ORG } });
    expect(pageAccountHeaders()).toEqual(NAMED);
  });

  it("keeps the first complete answer", () => {
    fixPageAccount({ user_id: MEMBER, organization: { id: ORG } });
    fixPageAccount({ user_id: OTHER, organization: { id: OTHER } });
    fixPageAccount({ user_id: "", organization: {} });
    expect(pageAccountHeaders()).toEqual(NAMED);
  });
});

describe("the saves", () => {
  const SAVES: [string, () => unknown][] = [
    ["/api/crm/forms", () => getFormsApi().create({ name: "x" } as FormIn)],
    ["/api/knowledge/pages", () => createPage({ title: "x" })],
  ];
  it.each(SAVES)("%s names the organization and the member", async (url, save) => {
    fixPageAccount({ user_id: MEMBER, organization: { id: ORG } });
    const calls = answer(200, {});
    await save();
    expect(calls.map((c) => [c.url, c.init?.method])).toEqual([[url, "POST"]]);
    expect(calls[0].init?.headers).toEqual({ "Content-Type": "application/json", ...NAMED });
  });

  it.each(SAVES)("%s sends its old headers before the first answer", async (_url, save) => {
    const calls = answer(200, {});
    await save();
    expect(calls[0].init?.headers).toEqual({ "Content-Type": "application/json" });
  });

  it("make a page in one place, so the import and the sub-page name it too", () => {
    const at = (p: string) => readFileSync(join(process.cwd(), "src/app/knowledge", p), "utf8");
    for (const p of ["components/NewPageDialog.tsx", "components/editor/KnowledgeEditor.tsx", "components/ImportDialog.tsx"])
      expect(at(p), p).toMatch(/createPage/);
    // `api.ts` holds the one POST to "/pages".
    expect(at("lib/api.ts").match(/"\/pages", \{/g)).toHaveLength(1);
  });
});

describe("the words of a refusal", () => {
  it("are the one sentence, in each of the three places", async () => {
    answer(409, REFUSED);
    const form = await getFormsApi().create({ name: "x" } as FormIn).catch((e: unknown) => e);
    expect(formsErrorMessage(form, "The form was not saved.")).toBe(SENTENCE);
    const page = await createPage({ title: "x" }).catch((e: unknown) => e);
    expect((page as Error).message).toBe(SENTENCE);
    expect(saveFailure(409, REFUSED.detail)).toBe(SENTENCE);
  });
});
