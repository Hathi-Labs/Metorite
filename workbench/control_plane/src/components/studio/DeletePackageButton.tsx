"use client";

/**
 * The "Delete app" button of the app page (`ai_studio.md` §14 BETA-1, task 1809).
 * The preview, the dialog and the loop are in `usePackageDelete`, which the
 * library card and the Studio IDE share. A 200 calls `onDeleted`, and the page
 * returns to the library. Fence: `packageDelete.test.ts`.
 */
import { usePackageDelete } from "@/components/studio/usePackageDelete";
import Button from "@/components/ui/Button";
import { DELETE_LABEL } from "@/lib/studio/packageDelete";

export interface DeletePackageButtonProps {
  id: string;
  /** The package is gone, or was already gone. */
  onDeleted: () => void;
}

export default function DeletePackageButton({ id, onDeleted }: DeletePackageButtonProps) {
  const { ask, reading, readProblem, dialog } = usePackageDelete(id, onDeleted);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="secondary" size="sm" icon="Trash2" loading={reading} onClick={() => { void ask(); }}>
          {DELETE_LABEL}
        </Button>
        {readProblem ? <span role="alert" className="text-xs text-destructive">{readProblem}</span> : null}
      </div>
      {dialog}
    </>
  );
}
