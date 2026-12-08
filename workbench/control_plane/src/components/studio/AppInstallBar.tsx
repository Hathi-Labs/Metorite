"use client";

/**
 * The install and the end date of an app, in the app bar (STU-UX-1, task 5592).
 *
 * One button reads "Install for the team" or "Installed ✓" and opens the dialog of the consent
 * (`InstallConsent`). The end date is one quiet line in the "⋯" menu, and a notice shows only at
 * 7 days or fewer (`PackageLifetimeBar`). The caller mounts this for the owner only, inside the
 * owner guard that also holds the IDE and Delete buttons. Fence: `AppInstallBar.test.tsx`.
 */
import InstallConsent from "@/components/studio/InstallConsent";
import PackageLifetimeBar from "@/components/studio/PackageLifetimeBar";

export default function AppInstallBar({ pkg, purpose, labels, lifetime = true }: {
  pkg: string;
  /** The line that the manifest states for the app. */
  purpose?: string | null;
  /** The label of each object by name, from the manifest. */
  labels?: Record<string, string>;
  /** False for the floor view, which draws no end date. */
  lifetime?: boolean;
}) {
  return (
    <>
      <InstallConsent pkg={pkg} scope="org" purpose={purpose} labels={labels} />
      {lifetime ? <PackageLifetimeBar pkg={pkg} /> : null}
    </>
  );
}
