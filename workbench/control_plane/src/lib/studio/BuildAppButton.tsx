"use client";

/**
 * The ONE "Build an app" button (STORE-2, task 5573, `ai_studio.md` §6.8).
 *
 * The store head row (`AppLauncher.tsx`) and the Studio library (`/studio`)
 * draw this button, and nothing else opens `BuildAppDialog`. It draws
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
  onLeave,
  variant = "primary",
  size = "sm",
}: {
  /** Called when a path goes to another page, so a dialog under this one closes too. */
  onLeave?: () => void;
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
        setLoaded(true);
        setOpen(true);
      }} data-build-app-button="">
        {BUILD_WORDS.button}
      </Button>
      {loaded && (
        <BuildAppDialog
          open={open}
          onClose={() => setOpen(false)}
          onLeave={onLeave}
          paths={{ ...paths, upload: paths.upload && !uploadOff }}
          onUploadOff={() => setUploadOff(true)}
        />
      )}
    </>
  );
}
