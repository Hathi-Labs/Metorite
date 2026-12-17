// The real gateway client, run against the contract stub (task 4942).
import { afterEach, describe, expect, it, vi } from "vitest";

import { createFormsStub, type StubOptions } from "./__fixtures__/formsStub";
import { blankModel, toInput } from "./editorState";
import { getFormsApi } from "./formsApi";
import { FORM_ERROR_WORDS, FORM_GONE, formsErrorMessage } from "./formsErrors";

function setup(options: StubOptions = {}) {
  const stub = createFormsStub(options);
  vi.stubGlobal("fetch", stub.fetch);
  return { stub, api: getFormsApi() };
}

afterEach(() => vi.unstubAllGlobals());

const input = async () => {
  const lists = await getFormsApi().lists();
  return toInput({ ...blankModel(lists), name: "Contact us" });
};

describe("the forms client", () => {
  it("calls the routes of the spec table with their methods", async () => {
    const { stub, api } = setup({ pageSize: 2 });
    const first = await api.list();
    expect(first.items).toHaveLength(2);
    await api.list(first.next_cursor);
    // Publish needs a privacy contact (S4 build notes, B4).
    const ready = { ...(await input()), privacy_contact: "privacy@example.com" };
    const made = await api.create(ready);
    expect(made).toMatchObject({ status: "draft", version: 1, token: null });
    await api.get(made.id);
    const saved = await api.update(made.id, ready, 1);
    expect(saved.version).toBe(2);
    expect((await api.publish(made.id, 2)).status).toBe("live");
    await api.embed(made.id);
    await api.rotateToken(made.id);
    expect((await api.pause(made.id)).status).toBe("paused");
    expect((await api.close(made.id)).status).toBe("closed");
    await api.remove(made.id);
    const seen = stub.calls.map((c) => `${c.method} ${c.path.replace(made.id, "{id}")}`);
    for (const route of [
      "GET /api/crm/forms",
      "GET /api/crm/forms?cursor=2",
      "GET /api/crm/forms/targets",
      "POST /api/crm/forms",
      "GET /api/crm/forms/{id}",
      "PATCH /api/crm/forms/{id}",
      "POST /api/crm/forms/{id}/publish",
      "GET /api/crm/forms/{id}/embed",
      "POST /api/crm/forms/{id}/rotate-token",
      "POST /api/crm/forms/{id}/pause",
      "POST /api/crm/forms/{id}/close",
      "DELETE /api/crm/forms/{id}",
    ]) {
      expect(seen).toContain(route);
    }
    expect(stub.calls.find((c) => c.path.endsWith("/publish"))?.body).toEqual({ version: 2 });
    const patch = stub.calls.find((c) => c.method === "PATCH")!.body as Record<string, unknown>;
    expect(patch.version).toBe(1);
    expect(Object.keys(patch)).not.toContain("status");
  });
  it("reads a longText target type as textarea, and builds the QR address on the BFF", async () => {
    const { api } = setup();
    expect(api.qrUrl("form-live", "poster")).toBe("/api/crm/forms/form-live/qr.svg?tag=poster");
    expect(api.qrUrl("form-live", null)).toBe("/api/crm/forms/form-live/qr.svg");
    vi.stubGlobal("fetch", async (path: string) =>
      new Response(
        JSON.stringify(
          path.endsWith("targets")
            ? { items: [{ target_id: "lead", label: "Lead", fields: [{ field_key: "d", label: "D", types: ["longText"], required: false }] }] }
            : path.endsWith("owners")
              ? { owners: [{ email: "a@example.com", name: "A", member: false }] }
              : [],
        ),
      ),
    );
    const lists = await api.lists();
    expect(lists.targets[0].fields[0].types).toEqual(["textarea"]);
    expect(lists.owners).toEqual([]);
  });
});

describe("each refusal has plain words", () => {
  const words = async (run: () => Promise<unknown>) => {
    try {
      await run();
    } catch (e) {
      return formsErrorMessage(e);
    }
    return "no refusal";
  };
  it("403 not_crm_admin", async () => {
    const { api } = setup({ admin: false });
    for (const run of [() => api.publish("form-draft", 1), () => api.pause("form-live"), () => api.close("form-live"), () => api.rotateToken("form-live")]) {
      expect(await words(run)).toBe(FORM_ERROR_WORDS.not_crm_admin);
    }
  });
  it("409 version_conflict, form_live, form_closed, form_not_live", async () => {
    const { api } = setup();
    const body = await input();
    expect(await words(() => api.update("form-draft", body, 9))).toBe(FORM_ERROR_WORDS.version_conflict);
    // WF-6a: a form that changed after the confirm showed it does not go live. A resume is the same.
    for (const id of ["form-draft", "form-paused"]) {
      expect(await words(() => api.publish(id, 9))).toBe(FORM_ERROR_WORDS.version_conflict);
      expect((await api.get(id)).status).not.toBe("live");
    }
    expect(await words(() => api.remove("form-live"))).toBe(FORM_ERROR_WORDS.form_live);
    expect(await words(() => api.remove("form-paused"))).toBe(FORM_ERROR_WORDS.form_live);
    expect(await words(() => api.publish("form-closed", 1))).toBe(FORM_ERROR_WORDS.form_closed);
    expect(await words(() => api.pause("form-draft"))).toBe(FORM_ERROR_WORDS.form_not_live);
    expect(await words(() => api.close("form-draft"))).toBe(FORM_ERROR_WORDS.form_not_live);
    expect(await words(() => api.embed("form-draft"))).toBe(FORM_ERROR_WORDS.form_not_live);
    expect(await words(() => api.embed("form-closed"))).toBe(FORM_ERROR_WORDS.form_closed);
  });
  it("the S2 refusals of publish and save", async () => {
    const { api } = setup();
    for (const code of ["duplicate_mapping", "required_unmapped", "target_not_ready"]) {
      vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ detail: { code } }), { status: 422 }));
      expect(await words(() => api.publish("form-draft", 1))).toBe(FORM_ERROR_WORDS[code]);
    }
  });
  it.each(["choice_not_in_list", "choice_ambiguous"])("422 %s says the server message, and the map words with none (FX-6)", async (code) => {
    const { api } = setup();
    const refuse = (detail: object) =>
      vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ detail }), { status: 422 }));
    const message = "Choice 'Gold' is not in the CRM list. Add it or remove it.";
    refuse({ code, message, choices: ["Gold"] });
    expect(await words(() => api.publish("form-draft", 1))).toBe(message);
    refuse({ code });
    expect(await words(() => api.publish("form-draft", 1))).toBe(FORM_ERROR_WORDS[code]);
  });
  it("publishes a Deal form with an open stage, and refuses a won stage (S7)", async () => {
    const { api, stub } = setup();
    // Publish also needs a privacy contact (S4, S9b).
    const draft = stub.forms.find((x) => x.id === "form-draft");
    Object.assign(draft!, { privacy_contact: "privacy@example.com" });
    const live = await api.publish("form-draft", 1);
    expect(live.status).toBe("live");
    const closed = stub.forms.find((x) => x.id === "form-paused");
    Object.assign(closed!, { target: "deal", deal_pipeline_id: "pl-sales", deal_stage_id: "st-won" });
    expect(await words(() => api.publish("form-paused", 1))).toBe(FORM_ERROR_WORDS.stage_closed);
    expect(FORM_ERROR_WORDS.stage_closed).toMatch(/open stage/);
  });
  it("409 mirror_mode_create", async () => {
    const { api } = setup({ mirror: true });
    expect(await words(() => api.publish("form-draft", 1))).toBe(FORM_ERROR_WORDS.mirror_mode_create);
  });
  it("each 422 code of a save", async () => {
    const { api } = setup();
    const body = await input();
    const cases: [string, Partial<typeof body>][] = [
      ["unknown_target", { target: "ticket" }],
      ["unknown_field_key", { fields: [{ ...body.fields[0], maps_to: { target_id: "lead", field_key: "gone" } }] }],
      ["pipeline_not_found", { target: "deal", fields: [{ ...body.fields[0], maps_to: null }], deal_pipeline_id: "x" }],
      ["stage_not_in_pipeline", { target: "deal", fields: [{ ...body.fields[0], maps_to: null }], deal_pipeline_id: "pl-sales", deal_stage_id: "en-intro" }],
      ["bad_origin", { allowed_origins: ["http://a.example"] }],
      ["bad_redirect", { thank_you: { kind: "redirect", url: "http://a.example" } }],
      ["owner_not_member", { owner_rule: { kind: "member", email: "gone@example.com" } }],
    ];
    for (const [code, patch] of cases) {
      expect(await words(() => api.create({ ...body, ...patch })), code).toBe(FORM_ERROR_WORDS[code]);
    }
    expect(await words(() => api.create({ ...body, fields: [] }))).toBe(
      `${FORM_ERROR_WORDS.invalid_field_spec} Each field needs a key and a label.`,
    );
  });
  it("says a missing form plainly", async () => {
    const { api } = setup();
    expect(await words(() => api.get("nope"))).toBe(FORM_GONE);
  });
});
