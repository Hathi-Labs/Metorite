/**
 * Where a `Modal` draws, as a React context (ONE-2, `ai_studio.md` §6.3).
 *
 * `Modal` draws into a portal at the end of the body. The app pane of the Studio IDE draws an app
 * in a phone frame of 390 px on a desktop page. A dialog of that app must open inside the frame,
 * as it would on a phone. So the frame gives its element here, and `Modal` portals into it. The
 * frame is the containing block of the dialog (`contain: layout paint`), so `fixed inset-0` covers
 * the frame and not the window.
 *
 * With no provider the value is `null`, and each dialog draws at the end of the body as before.
 * Fence: `app/studio/build/previewFrame.test.ts`.
 */
import { createContext, useContext } from "react";

/** The element that a dialog draws into. Only the phone frame of the Studio IDE provides one. */
export const ModalContainerContext = createContext<HTMLElement | null>(null);

/** The element that a dialog of the caller draws into, or `null` for the end of the body. */
export function useModalContainer(): HTMLElement | null {
  return useContext(ModalContainerContext);
}
