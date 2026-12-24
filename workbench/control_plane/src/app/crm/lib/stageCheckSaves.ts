// ── The writes of the setup check (CRM tidy 3a, task 6057) ─────────────────
//
// Each proposal is one write through `PATCH /crm/statuses/{kind}/{id}`, the
// route of the stage editor. The gateway puts each change in the change log.
// Each write has an Undo that writes the old values back through the same
// route. Two rules:
//
// - An Undo reads the stage first. When another edit changed it since, the
//   Undo writes nothing and says so. It never overwrites a later edit.
// - A deal stage is retyped without a win chance in the body (`markLostBody`),
//   so no pipeline loses its own win chance to the Undo.

import type { ActionSpec } from "@/lib/useAction";

import * as api from "./api";
import { markLostBody, unmarkBody, type Tidy } from "./stageCheck";
import { keepInScope } from "./undoScope";
import { putBack, type SettingsWrite } from "./saveUndo";
import type { Status, StatusKind } from "./types";

export const TIDY_FAILED = "That change did not save. Try again.";
export const TIDY_CHANGED = "This stage was changed after the tidy-up, so nothing was undone.";

type Api = {
  patchStatus: (kind: StatusKind, id: string, body: Record<string, unknown>) => Promise<unknown>;
  listStatuses: (kind: StatusKind) => Promise<Status[]>;
};

/** Does the stage still hold `expect`? When not, another edit changed it since. */
async function stands(send: Api, kind: StatusKind, id: string, expect: Record<string, unknown>): Promise<boolean> {
  const now = (await send.listStatuses(kind)).find((r) => r.id === id) as unknown as Record<string, unknown> | undefined;
  return !!now && Object.entries(expect).every(([k, v]) => now[k] === v);
}

/** The save of one proposal that marks a stage Lost. */
export function tidySpec(opts: {
  tidy: Extract<Tidy, { kind: "lost" }>;
  write: SettingsWrite;
  send?: Api;
}): ActionSpec<void> {
  const { tidy, write, send = api } = opts;
  const { id } = tidy.status;
  const kind = tidy.entity;
  const after = markLostBody(kind);
  const before = unmarkBody(kind, tidy.status);
  // `expect` is what must stand now. When it does not, the stage changed since.
  const put = (body: Record<string, unknown>, expect: Record<string, unknown> | null) =>
    write(async () => {
      // The stage already holds the wanted values (an older Undo or a redo did
      // it): nothing to write, and nothing to refuse.
      if (await stands(send, kind, id, body)) return;
      if (expect && !(await stands(send, kind, id, expect))) throw new Error(TIDY_CHANGED);
      await send.patchStatus(kind, id, body);
    });
  const run = (way: "undo" | "redo") => (way === "undo" ? put(before, after) : put(after, before));
  return keepInScope({
    write: () => put(after, null),
    undo: putBack(run, "undo", "redo", `marked ${tidy.status.name} as Lost`),
    failure: TIDY_FAILED,
  });
}

/** The save of the rename of one stage. Undo writes the old name back, if the name still stands. */
export function renameStageSpec(opts: {
  kind: StatusKind;
  id: string;
  before: string;
  after: string;
  write: SettingsWrite;
  send?: Api;
}): ActionSpec<void> {
  const { kind, id, before, after, write, send = api } = opts;
  const put = (name: string, expect: string | null) =>
    write(async () => {
      if (await stands(send, kind, id, { name })) return;
      if (expect !== null && !(await stands(send, kind, id, { name: expect }))) {
        throw new Error(TIDY_CHANGED);
      }
      await send.patchStatus(kind, id, { name });
    });
  const run = (way: "undo" | "redo") => (way === "undo" ? put(before, after) : put(after, before));
  return keepInScope({
    write: () => put(after, null),
    undo: putBack(run, "undo", "redo", `renamed ${before}`),
    failure: TIDY_FAILED,
  });
}
