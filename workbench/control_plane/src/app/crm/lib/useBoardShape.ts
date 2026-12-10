"use client";

/**
 * The choices of one member for one board (CRM-X8b). The rules and the
 * browser store are in `boardShape.ts`.
 */

import { useMemo, useState } from "react";

import { readBoardShape, writeBoardShape, type BoardEntity, type BoardShape } from "./boardShape";

export type BoardShapeControl = {
  entity: BoardEntity;
  shape: BoardShape;
  /** Keep the change, and draw the board again. */
  change: (patch: Partial<BoardShape>) => void;
};

export function useBoardShape(scope: string | null, entity: BoardEntity): BoardShapeControl {
  const saved = useMemo(() => readBoardShape(scope, entity), [scope, entity]);
  // A pick of this visit. It belongs to one board of one member, so a change
  // of the member or of the board reads the store again.
  const at = `${entity}:${scope ?? ""}`;
  const [picked, setPicked] = useState<{ at: string; shape: BoardShape } | null>(null);
  const shape = picked?.at === at ? picked.shape : saved;
  const change = (patch: Partial<BoardShape>) => {
    const next = { ...shape, ...patch };
    writeBoardShape(scope, entity, next);
    setPicked({ at, shape: next });
  };
  return { entity, shape, change };
}
