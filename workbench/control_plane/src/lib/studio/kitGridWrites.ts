/**
 * STU-L4c-2 (task 5076). The Table and the Board in the frame of a custom screen only show rows.
 *
 * The kit build (`frameBuild.ts`, `KIT_WRITES_SHIM`) puts this file in the place of
 * `components/studio/gridWrites.ts`. The app never imports it.
 *
 * With `BLOCK_WRITES` false, `StudioTable` makes no edit store, no row action and no bulk action,
 * and `StudioBoard` makes no mover. So no prop of a screen can make either block call `door.run`.
 *
 * Fence: `studioKitClosure.test.ts`, `kitGridWrites.test.ts` and `e2e/studio-kit-frame.spec.ts`.
 */
export const BLOCK_WRITES: boolean = false;
