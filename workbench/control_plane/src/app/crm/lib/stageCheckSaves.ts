// ── The writes of the setup check (CRM tidy 3a, task 6057) ─────────────────
//
// Each proposal is one write through `PATCH /crm/statuses/{kind}/{id}`, the
// route of the stage editor. The gateway puts each change in the change log.
// Each write has an Undo that writes the old values back through the same
// route. Every entry puts a value in place and adds nothing, so it is safe to
// run twice (rule 6 of `lib/useAction.ts`).

import type { ActionSpec } from "@/lib/useAction";

import * as api from "./api";
import { markLostBody, unmarkBody, type Tidy } from "./stageCheck";
import { applyPatches } from "./settings";
import { keepInScope } from "./undoScope";
import { putBack, type SettingsWrite } from "./saveUndo";
import type { StatusKind } from "./types";

export const TIDY_FAILED = "That change did not save. Try again.";

type PatchApi = { patchStatus: (kind: StatusKind, id: string, body: Record<string, unknown>) => Promise<unknown> };

async function sendAll(
  send: PatchApi,
  kind: StatusKind,
  items: Array<{ id: string; body: Record<string, unknown> }>
): Promise<void> {
  const failures = await applyPatches(
    items.map((item) => ({ id: item.id, position: 0 })),
    (patch) => send.patchStatus(kind, patch.id, items.find((i) => i.id === patch.id)!.body)
  );
  if (failures.length) throw new Error(failures[0]);
}

/** The save of one proposal that marks a stage Lost, or moves the closed stages. */
export function tidySpec(opts: {
  tidy: Extract<Tidy, { kind: "lost" | "order" }>;
  write: SettingsWrite;
  send?: PatchApi;
}): ActionSpec<void> {
  const { tidy, write, send = api } = opts;
  const kind = tidy.entity;
  if (tidy.kind === "lost") {
    const { status } = tidy;
    const after = [{ id: status.id, body: markLostBody() }];
    const before = [{ id: status.id, body: unmarkBody(status) }];
    const put = (items: typeof after) => write(() => sendAll(send, kind, items));
    return keepInScope({
      write: () => put(after),
      undo: putBack(put, before, after, `marked ${status.name} as Lost`),
      failure: TIDY_FAILED,
    });
  }
  const after = tidy.patches.map((p) => ({ id: p.id, body: { position: p.to } }));
  const before = tidy.patches.map((p) => ({ id: p.id, body: { position: p.from } }));
  const put = (items: typeof after) => write(() => sendAll(send, kind, items));
  return keepInScope({
    write: () => put(after),
    undo: putBack(put, before, after, "moved the closed stages"),
    failure: TIDY_FAILED,
  });
}

/** The save of the rename of one stage. Undo writes the old name back. */
export function renameStageSpec(opts: {
  kind: StatusKind;
  id: string;
  before: string;
  after: string;
  write: SettingsWrite;
  send?: PatchApi;
}): ActionSpec<void> {
  const { kind, id, before, after, write, send = api } = opts;
  const put = (name: string) => write(() => send.patchStatus(kind, id, { name }));
  return keepInScope({
    write: () => put(after),
    undo: putBack(put, before, after, `renamed ${before}`),
    failure: TIDY_FAILED,
  });
}
