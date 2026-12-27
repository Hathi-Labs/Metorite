/**
 * SHARE-2c-2 fence: a value of a sensitive field never goes into the page address.
 *
 * Mutation: return `{ address: s, held: null }` in `splitHeld` always. Each test with a level turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ url: "/app", seen: [] as string[] }));
vi.mock("next/navigation", () => {
  const go = (href: string) => { nav.url = href; nav.seen.push(href); };
  return {
    useRouter: () => ({ push: go, replace: go }),
    usePathname: () => nav.url.split("?")[0],
    useSearchParams: () => new URLSearchParams(nav.url.split("?")[1] ?? ""),
  };
});

import { type Secrets, joinHeld, secretsOf, splitHeld } from "./heldState";
import { decodePageState } from "./pageState";
import { type PageStateApi, usePageState } from "./usePageState";

const objects = (level?: string) => [{ fields: [
  { key: "name", type: "text", hot: true, sensitivity: level }, { key: "stage", type: "select", hot: true },
] }];

function mount(secrets: Secrets | null): PageStateApi {
  let api: PageStateApi | undefined;
  function Probe() { api = usePageState(undefined, secrets); return null; }
  renderToStaticMarkup(createElement(Probe));
  return api as PageStateApi;
}
beforeEach(() => { nav.url = "/app"; nav.seen = []; });

describe("the parts that stay out of the address", () => {
  it("an app with no level has none, and its state is the same object", () => {
    expect(secretsOf(objects())).toBeNull();
    expect(secretsOf(objects("normal"))).toBeNull();
    const s = decodePageState("f.name=Ada&q=x");
    expect(splitHeld(s, null).address).toBe(s);
    expect(joinHeld(s, null)).toBe(s);
  });
  it.each(["personal", "restricted"])("a %s field holds its filter, its search and the bucket", (level) => {
    const secrets = secretsOf(objects(level));
    expect(secrets).toMatchObject({ q: true });
    const s = { ...decodePageState("page=list&f.name=Ada&f.stage=Open&q=ad"), bucket: "Ada" };
    const { address, held } = splitHeld(s, secrets);
    expect(address.filters).toEqual({ stage: "Open" });
    expect(address.q).toBeUndefined();
    expect(address.bucket).toBeUndefined();
    expect(joinHeld(address, held)).toMatchObject({ q: "ad", bucket: "Ada", filters: { name: "Ada", stage: "Open" } });
  });
  it("a held value never reaches another page", () => {
    const { held } = splitHeld(decodePageState("page=list&f.name=Ada"), secretsOf(objects("personal")));
    expect(joinHeld(decodePageState("page=other"), held).filters).toEqual({});
  });
});

describe("usePageState", () => {
  const typed = (api: PageStateApi) => api.update((s) => ({ ...s, q: "secretword", filters: { name: "secretword", stage: "Open" } }));
  it("writes no typed value of a sensitive field, now or at the next write", () => {
    const api = mount(secretsOf(objects("personal")));
    typed(api);
    api.update((s) => { expect(s.filters.name).toBe("secretword"); return { ...s, sort: undefined }; });
    expect(nav.seen).toHaveLength(2);
    expect(nav.seen.join(" ")).not.toContain("secretword");
    expect(nav.seen[0]).toContain("Open");
  });
  it("ignores a value that an old link holds", () => {
    nav.url = "/app?f.name=secretword&f.stage=Open";
    expect(mount(secretsOf(objects("personal"))).state.filters).toEqual({ stage: "Open" });
  });
  it("with no level the address holds each value, as before", () => {
    typed(mount(null));
    expect(nav.url.match(/secretword/g)).toHaveLength(2);
  });
});
