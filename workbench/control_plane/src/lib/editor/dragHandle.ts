// ── The end of a drag of the block handle (task 7378) ──────────────────────

/**
 * Give this as `onElementDragEnd` to each `DragHandle` of the app.
 *
 * A drag of the handle sets `view.dragging`. The handle is outside `view.dom`, so the view never hears its `dragend`.
 * A drag that was released outside the editor then left the block there, and the next drop of outside text was lost
 * and moved that block. `drop` runs before `dragend`, so a drop inside the view has used `view.dragging` already.
 */
export function endHandleDrag(view: { dragging: unknown }): void {
  view.dragging = null;
}
