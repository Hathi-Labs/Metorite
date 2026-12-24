// Task 5280: the delete of a workflow and of an App Workshop app.
// Mutation: say "runs are deleted" in the workflow copy, and the first test fails.
import { describe, expect, it } from "vitest";

import {
  OFFLINE_DELETE_LINE, canDeleteWorkshopApp, sendDelete, workflowDeleteCopy, workshopDeleteCopy,
} from "./libraryDelete";
import { classifyStep, readPreview } from "./packageDelete";

const answer = (status: number, body?: unknown): typeof fetch =>
  (async () => new Response(body === undefined ? null : JSON.stringify(body), { status })) as typeof fetch;

describe("the words of the dialog", () => {
  it("say that the triggers go and the run records stay", () => {
    const copy = workflowDeleteCopy("Lead intake");
    expect(copy.subject).toBe("Lead intake");
    expect(copy.body).toContain("triggers");
    expect(copy.body).toContain("cannot undo");
    expect(copy.note).toBe("The records of its past runs are not deleted.");
  });
  it("say that the first delete of a Workshop app archives it", () => {
    const first = workshopDeleteCopy({ name: "A", status: "live", role: "own" });
    expect(first.confirmLabel).toBe("Archive app");
    expect(first.body).toContain("does not remove");
    const second = workshopDeleteCopy({ name: "A", status: "archived", role: "own" });
    expect(second.confirmLabel).toBe("Delete for good");
    expect(second.body).toContain("cannot undo");
  });
  it("offer the delete only where the server can allow it", () => {
    expect(canDeleteWorkshopApp({ status: "live", role: "edit" })).toBe(true);
    expect(canDeleteWorkshopApp({ status: "live", role: "use" })).toBe(false);
    expect(canDeleteWorkshopApp({ status: "archived", role: "edit" })).toBe(false);
    expect(canDeleteWorkshopApp({ status: "archived", role: "own" })).toBe(true);
  });
});

describe("one DELETE", () => {
  it("is done on a 204 and on a 404", async () => {
    expect(await sendDelete("/x", answer(204))).toEqual({ ok: true, archived: false });
    expect(await sendDelete("/x", answer(404, { detail: "gone" }))).toEqual({ ok: true, archived: false });
  });
  it("says when the app was only archived", async () => {
    expect(await sendDelete("/x", answer(200, { status: "archived" }))).toEqual({ ok: true, archived: true });
  });
  it("shows the reason of the server on a refusal", async () => {
    expect(await sendDelete("/x", answer(403, { detail: "Only the owner can hard-delete" })))
      .toEqual({ ok: false, message: "Only the owner can hard-delete" });
    const bare = await sendDelete("/x", answer(500, {}));
    expect(bare).toMatchObject({ ok: false, message: expect.stringContaining("HTTP 500") });
  });
  it("says so when the server did not answer", async () => {
    const down = (async () => { throw new TypeError("fetch failed"); }) as typeof fetch;
    expect(await sendDelete("/x", down)).toEqual({ ok: false, message: OFFLINE_DELETE_LINE });
  });
});

describe("a refused package delete", () => {
  it("shows the reason of the server, on the preview and on the DELETE", async () => {
    const body = { detail: { code: "owner_active", message: "The owner is still active." } };
    expect(classifyStep(403, body)).toEqual({ kind: "failed", message: "The owner is still active." });
    expect(await readPreview("p1", answer(403, body)))
      .toEqual({ ok: false, gone: false, message: "The owner is still active." });
  });
});
