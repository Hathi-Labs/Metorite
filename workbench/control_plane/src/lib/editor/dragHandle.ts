/** Give this as `onElementDragEnd` to each `DragHandle` of the app.
 *
 * The handle is outside `view.dom`, so ProseMirror does not hear its `dragend`
 * and keeps `view.dragging`. The next drop from outside then moves the old block.
 *
 * This is the rule of ProseMirror's own `dragend` handler. It waits 50 ms, so a
 * drop that runs after `dragend` can still use the drag. A newer drag stays.
 */
export function endHandleDrag(view: { dragging: unknown }): void {
  const dragging = view.dragging;
  setTimeout(() => {
    if (view.dragging === dragging) view.dragging = null;
  }, 50);
}
