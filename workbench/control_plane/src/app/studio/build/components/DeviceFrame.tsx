"use client";

/**
 * The desktop or the phone frame of an app in the Studio IDE. The Draft view (`AppPreview`) and the Live view
 * (`LiveApp`, STU-RUN-2) both draw in it, so the two views differ in their data and never in their shape.
 *
 * Phone gives the phone frame, not a squeezed desktop one: `ViewModeScope` tells the parts inside that they draw
 * for a phone. A dialog of the app opens inside the phone frame (`lib/modalContainer.ts`): the frame is the
 * containing block of its `fixed` layer.
 */
import { useState, type ReactNode } from "react";

import { ViewModeScope } from "@/components/ViewModeProvider";
import { ModalContainerContext } from "@/lib/modalContainer";

/** The width of the phone frame, in px. */
export const PHONE_WIDTH = 390;
/** The height of the phone frame, in px. The pane scrolls when it is lower. */
export const PHONE_HEIGHT = 780;

export default function DeviceFrame({ device, children }: { device: "desktop" | "phone"; children: ReactNode }) {
  const phone = device === "phone";
  // The phone frame, once it mounts. Its dialogs draw in it.
  const [phoneBox, setPhoneBox] = useState<HTMLDivElement | null>(null);
  return (
    <div className={`flex min-h-0 flex-1 flex-col ${phone ? "items-center overflow-y-auto bg-muted py-3" : ""}`}>
      <div data-preview-frame={device} ref={phone ? setPhoneBox : undefined}
        className={phone ? "flex shrink-0 flex-col overflow-hidden rounded-3xl border-4 border-border bg-background shadow-lg" : "flex min-h-0 flex-1 flex-col"}
        style={phone ? { width: PHONE_WIDTH, maxWidth: "100%", height: PHONE_HEIGHT, contain: "layout paint" } : undefined}>
        <ModalContainerContext.Provider value={phone ? phoneBox : null}>
          <ViewModeScope mobile={phone}>{children}</ViewModeScope>
        </ModalContainerContext.Provider>
      </div>
    </div>
  );
}
