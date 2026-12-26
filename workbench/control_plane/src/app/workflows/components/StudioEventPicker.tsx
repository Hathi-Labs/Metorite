"use client";

/**
 * The app and the kind of record of one Studio event trigger, as two pickers
 * (WS-STU BRAIN-5c).
 *
 * The trigger panel took both as typed text, and the app is an id that no
 * screen shows. So the owner could not build "a record of app A changes". The
 * panel draws these pickers only when `record_write` is in the catalog, and
 * only for the owner of the workflow. Each other member keeps the text fields.
 *
 * It starts two reads: the list of the apps that the member can open, their own
 * and the installed ones, then the one app that the trigger names. The server
 * takes the same two (`studio.access.member_package`). A stored value that no read returns stays an option, so the control
 * never draws blank and a save never drops it.
 */

import type { ReactNode } from "react";

import Button from "@/components/ui/Button";
import { SelectButton } from "@/components/ui/SelectButton";
import { getLivePackage, listSeenApps, type PackageDetail } from "@/lib/studio/realDoor";
import { useCachedResource } from "@/lib/useCachedResource";

import { EVERY_KIND_NOTE, pickerProblem, pickerRead, studioAppOptions, studioRecordOptions } from "../lib/eventTriggers";

const PACKAGES_KEY = "/api/studio/packages";

export default function StudioEventPicker({
  packageId,
  object,
  onApp,
  onObject,
  condition,
}: {
  packageId: string;
  object: string;
  onApp: (packageId: string) => void;
  onObject: (object: string) => void;
  /** BRAIN-5f-2. The condition, over the one read of the app: undefined with no answer yet, null for an app that is closed. */
  condition?: (app: PackageDetail | null | undefined) => ReactNode;
}) {
  const apps = useCachedResource(`${PACKAGES_KEY}?scope=seen`, () => pickerRead(listSeenApps()));
  // `getLivePackage` answers a stored value that is no id as an app that is gone.
  const app = useCachedResource<PackageDetail>(
    packageId ? `${PACKAGES_KEY}/${packageId}` : null, () => pickerRead(getLivePackage(packageId)));
  const listProblem = !apps.data && apps.error ? pickerProblem("list", apps.error) : null;
  const appProblem = packageId && !app.data && app.error ? pickerProblem("app", app.error) : null;
  const problem = listProblem ?? appProblem;
  const loading = !problem && (!apps.data || (packageId !== "" && !app.data));
  const storedLabel = app.data?.name || (appProblem && !appProblem.retry ? "App that you cannot open" : undefined);

  return (
    <>
      <SelectButton
        label="App whose records start the workflow"
        value={packageId}
        defaultValue=""
        options={studioAppOptions(apps.data, packageId, storedLabel)}
        onChange={onApp}
        filterAbove={6}
        widthClass="w-full"
      />
      {(packageId || object) && (
        <SelectButton
          label="Kind of record that starts the workflow"
          value={object}
          defaultValue=""
          options={studioRecordOptions(app.data?.objects, object)}
          onChange={onObject}
          filterAbove={6}
          widthClass="w-full"
        />
      )}
      {packageId && !object && !appProblem && (
        <p role="status" className="text-[10px] text-warning">
          {EVERY_KIND_NOTE}
        </p>
      )}
      {loading && (
        <p role="status" className="text-[10px] text-muted-foreground">
          Loading your apps…
        </p>
      )}
      {problem && (
        <div role="status" className="space-y-1.5">
          <p className="text-[10px] text-destructive">{problem.text}</p>
          {problem.retry && (
            <Button variant="secondary" size="sm" onClick={listProblem ? apps.refresh : app.refresh}>
              Try again
            </Button>
          )}
        </div>
      )}
      {condition?.(app.data ?? (appProblem && !appProblem.retry ? null : undefined))}
    </>
  );
}
