"use client";

/**
 * The ONE "Build an app" button (STORE-2, task 5573, `ai_studio.md` §6.8).
 *
 * The store head row (`AppLauncher.tsx`) and the Studio library (`/studio`)
 * draw this button. On `/studio` it opens `BuildAppDialog`. In the store it
 * calls `onOpen`, and the store draws the panel in its own dialog, so no
 * dialog opens over another. It draws
 * nothing while `NEXT_PUBLIC_STUDIO_STORE` is off, or for a member without
 * the `studio` right, so no member sees a path that would answer 403. The
 * dialog loads only on the first press.
 */
import dynamic from "next/dynamic";
import { useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Button, { type ButtonSize, type ButtonVariant } from "@/components/ui/Button";
import { appStoreOn } from "@/lib/shell/appStoreFlag";
import { BUILD_WORDS, buildPaths } from "./buildAppEntry";

const BuildAppDialog = dynamic(() => import("./BuildAppDialog"), { ssr: false });

export default function BuildAppButton({
  onOpen,
  variant = "primary",
  size = "sm",
}: {
  /** The store: it draws the panel itself. With no `onOpen`, the button opens its own dialog. */
  onOpen?: () => void;
  variant?: ButtonVariant;
  size?: ButtonSize;
}) {
  const { access } = useAccess();
  // Read once, so a render never flips the button.
  const [storeOn] = useState(() => appStoreOn());
  const [open, setOpen] = useState(false);
  // Mounted from the first press on, so a close keeps its motion and gives the focus back.
  const [loaded, setLoaded] = useState(false);
  // A 404 of the folder routes: the organization does not have the upload. Path c hides.
  const [uploadOff, setUploadOff] = useState(false);
  const paths = buildPaths(storeOn, access.features);
  if (!paths.show) return null;
  return (
    <>
      <Button variant={variant} size={size} icon="Plus" onClick={() => {
        if (onOpen) return onOpen();
        setLoaded(true);
        setOpen(true);
      }} data-build-app-button="">
        {BUILD_WORDS.button}
      </Button>
      {loaded && (
        <BuildAppDialog
          open={open}
          onClose={() => setOpen(false)}
          paths={{ ...paths, upload: paths.upload && !uploadOff }}
          onUploadOff={() => setUploadOff(true)}
        />
      )}
    </>
  );
}
