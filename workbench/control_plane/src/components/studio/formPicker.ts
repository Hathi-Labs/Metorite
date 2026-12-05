/**
 * STU-L4b-2 (task 5070). The parts of `StudioForm` that the frame of a custom screen changes.
 * This module is swapped.
 *
 * The app draws the form with this module, so a relation picks its record by name
 * (`lib/studio/relationPick.ts`). The frame of a custom screen has no network. So the kit build
 * (`lib/studio/frameBuild.ts`) puts `lib/studio/kitFormPicker.ts` in its place, and a relation
 * is read-only there. Both modules export the same names.
 */
export { pickTarget, pickerOf } from "@/lib/studio/relationPick";

/** True when a form may only show a relation, and may not change it. */
export const RELATIONS_READ_ONLY: boolean = false;

/** True when the browser may submit the `<form>` itself. */
export const NATIVE_SUBMIT: boolean = true;

/**
 * True when a save waits for the member to approve a card (STU-L1c). While it waits, the form
 * shows the waiting line, and a second press sends nothing and clears nothing.
 */
export const SAVE_WAITS_FOR_APPROVAL: boolean = false;
