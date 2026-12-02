import { describe, expect, it } from "vitest";

import { FormsApiError } from "./formsApiError";
import { createFormsMock } from "./formsMock";
import { blankModel, toDraft } from "./editorState";
import { isFormToken } from "./embedBridge";

const api = () => createFormsMock({ delayMs: 0, now: () => "2026-12-02T00:00:00Z" });

describe("the forms mock", () => {
  it("holds three forms in three states, a Lead and a Deal", async () => {
    const rows = await api().list();
    expect(rows.map((r) => r.status).sort()).toEqual(["closed", "draft", "live"]);
    expect(rows.some((r) => r.target.kind === "lead")).toBe(true);
    expect(rows.some((r) => r.target.kind === "deal")).toBe(true);
    for (const r of rows) expect(isFormToken(r.token)).toBe(true);
  });
  it("makes a form with a token that an embed accepts", async () => {
    const a = api();
    const lists = await a.lists();
    const made = await a.create(toDraft({ ...blankModel(lists), name: "Fresh" }));
    expect(made.status).toBe("draft");
    expect(isFormToken(made.token)).toBe(true);
    expect((await a.list())[0].id).toBe(made.id);
  });
  it("refuses a name that another form has", async () => {
    const a = api();
    const lists = await a.lists();
    const draft = toDraft({ ...blankModel(lists), name: "website contact FORM" });
    await expect(a.create(draft)).rejects.toMatchObject({ code: "name_clash" });
  });
  it("lets a form keep its own name on update", async () => {
    const a = api();
    const [first] = await a.list();
    await expect(a.update(first.id, { ...first, status: first.status })).resolves.toMatchObject({ id: first.id });
  });
  it("injects a refused save once", async () => {
    const a = api();
    const lists = await a.lists();
    const draft = toDraft({ ...blankModel(lists), name: "Another" });
    a.inject({ on: "save", message: "No." });
    await expect(a.create(draft)).rejects.toBeInstanceOf(FormsApiError);
    await expect(a.create(draft)).resolves.toBeTruthy();
  });
  it("injects a name clash for a name that is free", async () => {
    const a = api();
    const lists = await a.lists();
    a.inject({ on: "name_clash" });
    await expect(a.create(toDraft({ ...blankModel(lists), name: "Free name" }))).rejects.toMatchObject({ code: "name_clash" });
  });
  it("changes a status, and removes a form", async () => {
    const a = api();
    const [first] = await a.list();
    expect((await a.setStatus(first.id, "closed")).status).toBe("closed");
    await a.remove(first.id);
    await expect(a.get(first.id)).rejects.toMatchObject({ code: "not_found" });
  });
  it("hands out copies, so an edit outside does not change the store", async () => {
    const a = api();
    const [first] = await a.list();
    first.name = "Changed";
    expect((await a.get(first.id)).name).not.toBe("Changed");
  });
  it("lists pipelines, owners and fields of the four entities", async () => {
    const lists = await api().lists();
    expect(lists.pipelines.length).toBeGreaterThan(1);
    expect(new Set(lists.mappable.map((m) => m.target.entity))).toEqual(new Set(["lead", "contact", "company", "deal"]));
    expect(lists.mappable.filter((m) => m.target.custom).length).toBe(2);
  });
});
