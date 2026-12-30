"use client";

/**
 * The install and the end date of an app, in the app bar (STU-UX-1, task 5592), dark behind
 * `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task 5554, `lib/studio/installWordsFlag.ts`).
 *
 * One button reads "Install for the team" or "Installed ✓" and opens the dialog of the consent
 * (`InstallWords`). The end date is one quiet line in the "⋯" menu, and a notice shows only at
 * 7 days or fewer (`PackageLifetimeMenu`). The caller mounts this for the owner only, inside the
 * owner guard that also holds the IDE and Delete buttons, and only with the flag on. With the
 * flag off, the page draws `InstallConsent` and `PackageLifetimeBar` in the page, as before.
 * Fence: `AppInstallBar.test.tsx`.
 */
import InstallWords from "@/components/studio/InstallWords";
import PackageLifetimeMenu from "@/components/studio/PackageLifetimeMenu";
import { SHARE_ON } from "@/lib/studio/shareFlag";

export default function AppInstallBar({ pkg, purpose, labels, lifetime = true, share = SHARE_ON }: {
  pkg: string;
  /** The line that the manifest states for the app. */
  purpose?: string | null;
  /** The label of each object by name, from the manifest. */
  labels?: Record<string, string>;
  /** False for the floor view, which draws no end date. */
  lifetime?: boolean;
  /** The window "Who can use this app" shares the app, so no install button shows (SHARE-3a-2b). */
  share?: boolean;
}) {
  return (
    <>
      {share ? null : <InstallWords pkg={pkg} scope="org" purpose={purpose} labels={labels} />}
      {lifetime ? <PackageLifetimeMenu pkg={pkg} /> : null}
    </>
  );
}
