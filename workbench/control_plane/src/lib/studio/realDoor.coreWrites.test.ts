/**
 * STU BRAIN-8c (task 6612): the door of a live app and the two core writes. Each one runs only after a card.
 *
 * Mutations, each turns a named case red:
 *   - drop the core check of `run` -> "sends nothing with no card".
 *   - drop `isCoreWrite` from `viewerActions` -> "gives a viewer the core writes".
 *   - use `doorAnswer` in place of `coreAnswer` -> "gives the card the sentence of the CRM".
 */
import { describe, expect, it } from "vitest";

import { CORE_WRITES, unknownActionMessage } from "./doorVet";
import { PREVIEW_WRITE_SENTENCE } from "./doorWords";
import { previewControls } from "./packagePreview";
import {
  CORE_NO_ACCESS_SENTENCE, CORE_REFUSED_BY_CODE, CORE_REFUSED_SENTENCE, CORE_WRITE_ARGS_SENTENCE, NOT_DECLARED_SENTENCE,
  NOT_OPEN_SENTENCE, createRealDoor, isAskAction, readActions, viewerActions,
} from "./realDoor";
import { UNSURE_SENTENCE } from "./screenMemberWords";
import { makeSampleDoor } from "./sampleDoor";
import { makeTestDoor } from "./sampleRows";

const PKG = "11111111-2222-4333-8444-555555555555";
const RID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
const ACTIONS = [
  { id: "move", uses: "crm.update_deal" }, { id: "todo", uses: "projects.create_task" },
  { id: "deal", uses: "crm.get_deal" }, { id: "add", uses: "object:visit.create" },
];

function door(status = 202, body: unknown = { request_id: RID, expires_at: null }, actions = ACTIONS, codeFirst = false) {
  const calls: { url: string; body: unknown }[] = [];
  const fetchImpl = (async (url: string, init?: RequestInit) => {
    calls.push({ url, body: init?.body === undefined ? null : JSON.parse(String(init.body)) });
    return new Response(JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  return { calls, door: createRealDoor({ packageId: PKG, actions, fetchImpl, codeFirst }) };
}
const refused = (status: number, code: string, message: string) => door(status, { detail: { code, message } }).door;

describe("the core writes of a live app (BRAIN-8c)", () => {
  it("asks for a card with the args as they came, and spends with no body", async () => {
    for (const codeFirst of [false, true]) {
      const d = door(202, undefined, ACTIONS, codeFirst);
      const args = { record_id: "a", status_id: "b" };
      const asked = door(202, { request_id: RID }, ACTIONS, codeFirst);
      expect(await asked.door.ask!("crm.update_deal", args)).toEqual({ state: "awaiting", requestId: RID, expiresAt: null });
      expect(asked.calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/move?ask=1`, body: args }]);
      await d.door.spend!("crm.update_deal", RID);
      expect(d.calls).toEqual([{ url: `/api/studio/apps/${PKG}/actions/move?request_id=${RID}`, body: null }]);
    }
    for (const action of CORE_WRITES) {
      expect(isAskAction(action)).toBe(true);
      expect(unknownActionMessage(action)).toBeNull();
    }
    for (const other of ["crm.create_deal", "crm.delete_deal", "crm.bulk", "projects.update_task", "crm.get_deal", "move"]) {
      expect(isAskAction(other), other).toBe(false);
    }
  });

  it("sends nothing with no card: a run by name, a run by id, and a click", async () => {
    const d = door(200, { result: { id: "a" } });
    for (const action of [...CORE_WRITES, "move", "todo"]) {
      expect(await d.door.run(action, { record_id: "a" })).toEqual({ ok: false, message: NOT_OPEN_SENTENCE });
      expect(await d.door.run(action, { record_id: "a" }, { click: RID })).toMatchObject({ ok: false, message: NOT_OPEN_SENTENCE });
    }
    expect(d.calls).toEqual([]);
  });

  it("refuses a core write that the app does not declare, and one that holds a file", async () => {
    const none = door(202, { request_id: RID }, [ACTIONS[2]]);
    expect(await none.door.ask!("crm.update_deal", {})).toMatchObject({ ok: false, message: NOT_DECLARED_SENTENCE });
    const d = door();
    expect(await d.door.ask!("projects.create_task", { title: new Blob(["x"]) as never })).toMatchObject({ ok: false, status: 0 });
    expect([...none.calls, ...d.calls]).toEqual([]);
  });

  it("gives a viewer the core writes, and no write of an object of the app", () => {
    expect(viewerActions(ACTIONS).map((a) => a.id)).toEqual(["move", "todo", "deal"]);
    expect(previewControls("viewer", ACTIONS).actions.map((a) => a.id)).toEqual(["move", "todo", "deal"]);
    // The cards of the chat and the workflow form still read only.
    expect(readActions(ACTIONS).map((a) => a.id)).toEqual(["deal"]);
  });

  it("gives the card the sentence of the CRM, and the screen a fixed sentence with no name", async () => {
    const words = "Oven works is a space. Create the task in a project inside it.";
    for (const [status, code, message] of [
      [422, "app_refused", CORE_REFUSED_SENTENCE], [422, "made_up", CORE_REFUSED_SENTENCE], [409, "mirror_mode", CORE_REFUSED_SENTENCE],
      [403, "app_refused", CORE_NO_ACCESS_SENTENCE], [404, "app_refused", CORE_NO_ACCESS_SENTENCE],
      [412, "record_changed", CORE_REFUSED_BY_CODE.record_changed], [409, "project_archived", CORE_REFUSED_BY_CODE.project_archived],
      [422, "project_holds_no_tasks", CORE_REFUSED_BY_CODE.project_holds_no_tasks],
    ] as const) {
      const expected = { ok: false, status, code, message, host: words };
      expect(await refused(status, code, words).ask!("crm.update_deal", {}), code).toEqual(expected);
      expect(await refused(status, code, words).spend!("crm.update_deal", RID), code).toEqual(expected);
    }
  });

  it("passes no sentence of the CRM under a code of the gateway, or with no code", async () => {
    const words = "Oven order is locked.";
    for (const status of [400, 401, 403, 404, 409, 413, 422, 429, 500, 503]) {
      for (const code of [undefined, "bad_args", "bad_input", "request_closed", "not_found", "template_missing", "constructor"]) {
        const out = await door(status, { detail: { ...(code ? { code } : {}), message: words, field: "name" } }).door.spend!("crm.update_deal", RID);
        expect(out.ok).toBe(false);
        // `host` is for the card only, so it is not in the check.
        expect(JSON.stringify({ ...out, host: undefined }), `${status} ${code}`).not.toContain("Oven order");
      }
    }
  });

  it("never gives a screen the words that are for an agent", async () => {
    expect(await refused(409, "result_unknown", "send it with ask=1").spend!("crm.update_deal", RID))
      .toMatchObject({ ok: false, code: "result_unknown", message: UNSURE_SENTENCE });
    expect(await refused(422, "bad_args", "Send the args as JSON.").ask!("crm.update_deal", {}))
      .toMatchObject({ ok: false, message: CORE_WRITE_ARGS_SENTENCE });
    for (const [status, code] of [[409, "request_spent"], [403, "not_in_catalog"], [403, "no_person_present"]] as const) {
      const out = await refused(status, code, "send it with ask=1").spend!("crm.update_deal", RID);
      expect(out.ok).toBe(false);
      expect(out.message, code).not.toContain("ask=1");
    }
  });

  it("changes nothing and says so in a preview and in the test view", async () => {
    for (const action of CORE_WRITES) {
      expect(await makeSampleDoor(undefined, undefined, 0).run(action, { title: "x" })).toEqual({ ok: false, message: PREVIEW_WRITE_SENTENCE });
      const test = makeTestDoor("t", { visit: [{ key: "title", type: "text" }] });
      expect((await test.run(action, { title: "x" })).ok).toBe(false);
      expect((test as { ask?: unknown }).ask).toBeUndefined();
    }
  });
});
