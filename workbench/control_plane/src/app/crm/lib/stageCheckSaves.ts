// ── The writes of the setup check (CRM tidy 3a, task 6057) ─────────────────
//
// Each proposal is one write through `PATCH /crm/statuses/{kind}/{id}`, the
// route of the stage editor. The gateway puts each change in the change log.
// Each write has an Undo that writes the old values back through the same
// route. Three rules:
//
// - A write that fails half way puts back what it wrote, and then throws. A
//   proposal never leaves a part of itself in the saved order.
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

type Item = { id: string; body: Record<string, unknown> };

/** Send each item. On a failure, put back the items that landed, then throw. */
async function sendAll(send: Api, kind: StatusKind, items: Item[], back: Item[]): Promise<void> {
  const landed: Item[] = [];
  for (const item of items) {
    try {
      await send.patchStatus(kind, item.id, item.body);
      landed.push(item);
    } catch (err) {
      for (const done of landed.reverse()) {
        const was = back.find((b) => b.id === done.id);
        if (was) await send.patchStatus(kind, was.id, was.body).catch(() => undefined);
      }
      throw err;
    }
  }
}

/** Does every item of `expect` match the stage as it stands now? */
async function stands(send: Api, kind: StatusKind, expect: Item[]): Promise<boolean> {
  const now = await send.listStatuses(kind);
  return expect.every((item) => {
    const s = now.find((r) => r.id === item.id) as unknown as Record<string, unknown> | undefined;
    return !!s && Object.entries(item.body).every(([k, v]) => s[k] === v);
  });
}

/** The save of one proposal that marks a stage Lost, or moves the closed stages. */
export function tidySpec(opts: {
  tidy: Extract<Tidy, { kind: "lost" | "order" }>;
  write: SettingsWrite;
  send?: Api;
}): ActionSpec<void> {
  const { tidy, write, send = api } = opts;
  const kind = tidy.entity;
  let after: Item[];
  let before: Item[];
  let label: string;
  if (tidy.kind === "lost") {
    after = [{ id: tidy.status.id, body: markLostBody(kind) }];
    before = [{ id: tidy.status.id, body: unmarkBody(kind, tidy.status) }];
    label = `marked ${tidy.status.name} as Lost`;
  } else {
    after = tidy.patches.map((p) => ({ id: p.id, body: { position: p.to } }));
    before = tidy.patches.map((p) => ({ id: p.id, body: { position: p.from } }));
    label = "moved the closed stages";
  }
  // `expect` is what must stand now. When it does not, the stage changed since.
  const put = (items: Item[], back: Item[], expect: Item[] | null) =>
    write(async () => {
      if (expect && !(await stands(send, kind, expect))) throw new Error(TIDY_CHANGED);
      await sendAll(send, kind, items, back);
    });
  const run = (way: "undo" | "redo") => (way === "undo" ? put(before, after, after) : put(after, before, before));
  return keepInScope({
    write: () => put(after, before, null),
    undo: putBack(run, "undo", "redo", label),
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
      if (expect !== null && !(await stands(send, kind, [{ id, body: { name: expect } }]))) {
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
