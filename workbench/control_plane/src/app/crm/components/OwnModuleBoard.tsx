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

import { useMemo } from "react";

import ScrollCue from "@/components/studio/layouts/ScrollCue";
import StudioBoard from "@/components/studio/StudioBoard";
import { withMeta, type StudioDataDoor } from "@/lib/studio/dataDoor";
import { CrmError } from "../lib/api";
import * as api from "../lib/api";
import { boardData, boardRow, moveDoor } from "../lib/ownModules";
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
  /** A move was kept. The caller reads the rows again. It must keep its identity: the door is made from it. */
  onMoved: () => void;
  onOpen: (id: string) => void;
}) {
  const door = useMemo<StudioDataDoor>(
    () =>
      moveDoor({
        module,
        patch: api.patchModuleRecord,
        onMoved,
        words: (err) => (err instanceof CrmError ? err.message : "The card did not move. Try again."),
      }),
    [module, onMoved],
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
      {/* More stages than the width holds: the cue says "More columns to the right" and scrolls. */}
      <ScrollCue>
        <StudioBoard data={data} rows={rows} door={door} />
      </ScrollCue>
    </div>
  );
}
