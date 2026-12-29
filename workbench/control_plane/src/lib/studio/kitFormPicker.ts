/**
 * STU-L4b-2 (task 5070). The parts of a form in the frame of a custom screen.
 *
 * The kit build (`frameBuild.ts`, `KIT_PICKER_SHIM`) puts this file in the place of
 * `components/studio/formPicker.ts`. The app never imports it.
 *
 *  - No record picker. The app picker searches the CRM, Projects and People through the network,
 *    which the frame does not have. So no field picks, and `StudioForm` shows each relation as
 *    text. The type imports are erased, so no file of the app picker reaches the bundle.
 *  - No native submit. The sandbox of the frame is `allow-scripts` only. Without `allow-forms`
 *    the browser blocks a submission before the `submit` event. So the button and Enter call the
 *    form themselves.
 *  - A save waits for the member (STU-L1c). `run` of the frame door goes through `cc.door.run`,
 *    and the parent asks the member on a card under the frame. The answer comes after Approve,
 *    a Decline or the 300 s end. While it waits, the form shows `WAITING_SENTENCE`, and a second
 *    Enter or click sends nothing and clears nothing.
 *
 * Fence: `studioKitClosure.test.ts`, `kitFormPicker.test.ts` and `e2e/studio-kit-frame.spec.ts`.
 */
import type * as App from "./relationPick";

export const pickTarget: typeof App.pickTarget = () => null;

export const noPickWords: typeof App.noPickWords = () => null;

export const pickerOf: typeof App.pickerOf = () => {
  throw new Error("A screen has no record picker.");
};

export const RELATIONS_READ_ONLY: boolean = true;

export const NATIVE_SUBMIT: boolean = false;

export const SAVE_WAITS_FOR_APPROVAL: boolean = true;

/** The door of the frame holds `pickFile` only when the org may upload, so the door decides (task 6781). */
export const useFormUploads = (): boolean => true;
