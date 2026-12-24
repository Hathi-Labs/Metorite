/**
 * The two package reads of the app store (STORE-1, task 5573). The Installed
 * section (`AppLauncher.tsx`) and the sections under it
 * (`AppStoreSections.tsx`) read them through the one read cache with the SAME
 * keys, so the store sends each request once (AGENTS.md rule 9).
 *
 * Null means the route is off for this member: 404 or 403.
 */
import { StudioOff, listOrgPackages, listPackages, type OrgPackages, type PackageSummary } from "@/lib/studio/realDoor";

export const STORE_PACKAGES_KEY = "store:/api/studio/packages";
export const STORE_ORG_KEY = "store:/api/studio/packages?scope=org";

export async function readStorePackages(): Promise<PackageSummary[] | null> {
  try {
    return await listPackages();
  } catch (e) {
    if (e instanceof StudioOff) return null;
    throw e;
  }
}

export async function readStoreOrg(): Promise<OrgPackages | null> {
  try {
    return await listOrgPackages();
  } catch (e) {
    if (e instanceof StudioOff) return null;
    throw e;
  }
}
