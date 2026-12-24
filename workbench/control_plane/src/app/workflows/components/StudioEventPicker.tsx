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
 * It starts two reads: the list of apps, then the one app that the trigger
 * names. A stored value that no read returns stays an option, so the control
 * never draws blank and a save never drops it.
 */

import Button from "@/components/ui/Button";
import { SelectButton } from "@/components/ui/SelectButton";
import { getLivePackage, listPackages, type PackageDetail, type PackageSummary } from "@/lib/studio/realDoor";
import { useCachedResource } from "@/lib/useCachedResource";

import { studioAppOptions, studioRecordOptions } from "../lib/eventTriggers";

const PACKAGES_KEY = "/api/studio/packages";
const PACKAGE_ID = /^[0-9a-fA-F-]{36}$/;

export default function StudioEventPicker({
  packageId,
  object,
  onApp,
  onObject,
}: {
  packageId: string;
  object: string;
  onApp: (packageId: string) => void;
  onObject: (object: string) => void;
}) {
  const apps = useCachedResource<PackageSummary[]>(PACKAGES_KEY, () => listPackages());
  const known = PACKAGE_ID.test(packageId);
  const app = useCachedResource<PackageDetail>(known ? `${PACKAGES_KEY}/${packageId}` : null, () => getLivePackage(packageId));
  const failed = (!apps.data && apps.error) || (known && !app.data && app.error);
  const loading = !failed && (!apps.data || (known && !app.data));

  return (
    <>
      <SelectButton
        label="App whose records start the workflow"
        value={packageId}
        defaultValue=""
        options={studioAppOptions(apps.data, packageId)}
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
      {loading && (
        <p role="status" className="text-[10px] text-muted-foreground">
          Loading your apps…
        </p>
      )}
      {failed && (
        <div role="status" className="space-y-1.5">
          <p className="text-[10px] text-destructive">Could not load your apps. Check the connection, then try again.</p>
          <Button variant="secondary" size="sm" onClick={apps.data ? app.refresh : apps.refresh}>
            Try again
          </Button>
        </div>
      )}
    </>
  );
}
