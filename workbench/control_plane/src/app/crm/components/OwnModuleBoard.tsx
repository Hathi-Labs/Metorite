"use client";

/**
 * The board of a module that the company made (CRX-1b, task 2734).
 *
 * It is the AI Studio Board (`StudioBoard`), not a second board: the lanes are
 * the stages, a card drags, moves by the keyboard (Space and the arrows) and
 * has a "Move to" menu for a phone. This file is the small door adapter that
 * the Board needs. A move runs `PATCH /crm/modules/{m}/records/{id}` with the
 * new stage, and a refusal puts the card back and shows its words.
 *
 * `StudioBoard` keys its mover on the identity of the door and the rows, so
 * both are memoized here. The page reads the rows again after a move, so the
 * Board settles. A click on a card title opens the record in the side card.
 */

import { useMemo, useRef } from "react";

import StudioBoard from "@/components/studio/StudioBoard";
import { withMeta, type ActionResult, type StudioDataDoor } from "@/lib/studio/dataDoor";
import { CrmError } from "../lib/api";
import * as api from "../lib/api";
import { MOVE_ACTION, boardData, boardRow, moveBody } from "../lib/ownModules";
import type { ModuleRecord } from "../lib/modules";

export default function OwnModuleBoard({
  module,
  records,
  total,
  stages,
  onMoved,
  onOpen,
}: {
  module: string;
  records: readonly ModuleRecord[];
  /** All the records of the module that match, for the line "Showing the first N of M". */
  total: number;
  stages: readonly string[];
  /** A move was kept. The page reads the rows again. */
  onMoved: () => void;
  onOpen: (id: string) => void;
}) {
  const moved = useRef(onMoved);
  moved.current = onMoved;
  const door = useMemo<StudioDataDoor>(
    () => ({
      scope: `crm-module:${module}`,
      read: async () => [],
      run: async (action, args): Promise<ActionResult> => {
        if (action !== MOVE_ACTION) return { ok: false, message: "That move is not possible here." };
        const id = String(args?.id ?? "");
        const stage = (args?.data as { stage?: string | null } | undefined)?.stage ?? null;
        try {
          await api.patchModuleRecord(module, id, moveBody(stage));
          moved.current();
          return { ok: true };
        } catch (err) {
          const message = err instanceof CrmError ? err.message : "The card did not move. Try again.";
          return { ok: false, message };
        }
      },
    }),
    [module],
  );
  const data = useMemo(() => boardData(stages, `?mrec=${module}:`), [stages, module]);
  const rows = useMemo(() => withMeta(records.map(boardRow), { total }), [records, total]);
  return (
    <div
      className="min-h-0 flex-1 overflow-auto p-3"
      data-own-module-board=""
      onClickCapture={(e) => {
        // A click on a card title opens the record in the side card. It is no page load.
        const card = (e.target as Element).closest("[data-card-id]");
        if (card && (e.target as Element).closest("a")) {
          e.preventDefault();
          e.stopPropagation();
          onOpen(card.getAttribute("data-card-id") ?? "");
        }
      }}
    >
      <StudioBoard data={data} rows={rows} door={door} />
    </div>
  );
}
