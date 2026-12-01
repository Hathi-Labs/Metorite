# AF-10b

Tier: STD

Gate: AGENT-SAFE, with the UI gate. After AF-3, AF-4 and AF-10a

## What

**The front end of a saved view** (task 3188). Rung 6. AF-10b is split. **AF-10b-1 (task 3290, STD, no UI, built dark 2026-11-14):** `lib/studio/savedViewRows.ts` maps the page state of AF-4 to a spec `{filter, sort, layout}` and back (`stateToSpec`, `specToState`), maps a wire view to the seam `SavedView`, and builds the dropped note. A condition with no chip is dropped and counted. `group`, `me` and `columns` are not stored. Done when the round trip holds for each chip kind, a hostile spec gives a valid state, and `lib/savedViews/index.test.ts` passes with no change. **AF-10b-2 (task 3291, STD, UI gate, built dark 2026-12-01 behind `NEXT_PUBLIC_STUDIO_APP_FRAME`):** the chip strip above the list through `ViewChips` and `useScopedViews`, a door for GET, POST, PATCH and DELETE on `/api/studio/packages/{id}/views`, cache prefix `studio-views:`. A private view shows to its owner, a shared view to every viewer, only the package owner sees Share, with the warning that every viewer reads the name. **AF-10b-3 (task 3292, HIGH, built dark 2026-11-29, see its row [AF-10b-3](AF-10b-3.md)):** one chat tool in the dark pack `studio-views`. AF-10b-2 adds the four COVERED rows in the PR of its first UI call, because a COVERED row that no UI file sends is stale. So AF-10b-3 does not move `DEBT_CEILING['studio']`. **Decisions (defaults, open on task 3188):** chips above the list, not rail rows (the CRM moved them out of its rail in CRM-U8). A view is stored per object, not per page. **Non-goals:** a rail row of a view (AF-3 and a later slice), `group`, `me`, `columns`, a delete-preview count. AF-10a (the store and routes) is built.

**AF-10b-2 as built (2026-12-01, task 3291).** `lib/studio/savedViewsDoor.ts` is the door. `components/studio/StudioSavedViews.tsx` wires the shared `ViewChips` over `useScopedViews`. It sits above `StudioFilterBar` in `AppFrame.tsx`. `ViewChips` gains one optional prop, `shareNote`. With it, a share asks first, and the CRM passes none.

`savedViewRows.ts` gains `withSavedView`, `defaultListState`, `listDirty`, `SHARE_NOTE` and `studioDeleteCopy`. The chip in effect is the view that the member picked, or else the view whose spec equals the screen. A viewer sees the dropped note under the strip. `chat_parity.py` has the four COVERED rows for `studio_view_manage`. Fences: `savedViewsDoor.test.ts` and `viewerSurfaces.test.ts`. The views route is the one package route that a viewer reaches.

**AF-10b-2, verify round 1.** A view becomes the chip in effect by equality only through `autoViewId`. The default screen matches no view, and a view that the server cut or that holds a part this list cannot show never matches. Such a view says "n parts of this view do not show in this list".

"Update view" refuses to drop a stored part, and it refuses a blank view (`updateRefusal`). A failed list says so and hides Save. A chat write reads the list again through `useLiveRefresh`. Fence: `components/studio/StudioSavedViews.test.ts`.

## Done when

Verify: `cd workbench/control_plane && npx vitest run src/lib/studio src/lib/savedViews`, `npx tsc --noEmit`, `uv run pytest tests/unit/test_studio_saved_view_rows_parity.py`.
