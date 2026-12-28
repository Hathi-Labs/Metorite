import { redirect } from "next/navigation";

import { listOrganizations } from "@/lib/console";
import { partitionRoster, type OrgList, type OrgRow } from "@/lib/format";
import { servingProviders } from "@/lib/providers";
import { faultMark } from "@/lib/providerHealth";
import { readAiCatalog, readProviderHealth } from "@/lib/read";
import { staffSession } from "@/lib/session";
import GoLiveRail from "../GoLiveRail";
import CreditPrice from "../pricing/CreditPrice";
import PriceBoard from "../pricing/PriceBoard";
import TierBoard from "../tiers/TierBoard";
import { Legacy } from "../ui/Legacy";
import Page, { Unconfigured } from "../ui/Page";
import { SectionTabs } from "../ui/Tabs";

export const dynamic = "force-dynamic";

// AI, tab Tiers. OPC-1 puts the old boards of Tiers, Pricing and Setup on this
// one address. OPC-3 replaces them with one table and one drawer.
export default async function AiPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  const deps = { authToken: session.authToken };
  const [catalog, health, orgs] = await Promise.all([
    readAiCatalog(deps),
    readProviderHealth(deps),
    roster(deps),
  ]);

  // Live AND platform, both. A revoked row and an org-scoped BYOK row each look
  // like coverage in a list, and neither is coverage for everybody else. A
  // vendor that signs with the platform's identity (Vertex on aroh) is armed
  // with no row (AROH-4c).
  const armed = servingProviders(
    catalog.data.accounts,
    catalog.data.machineIdentityVendors,
  );

  return (
    <Page title="AI" origin={catalog.origin} note={catalog.note}>
      <SectionTabs section="ai" current="/ai" faults={{ "/ai/models": faultMark(health.data) }} />
      <Legacy>
        <GoLiveRail catalog={catalog.data} orgs={orgs.length > 0 ? orgs : undefined} />
        <TierBoard catalog={catalog.data} armed={armed} />
        <CreditPrice price={catalog.data.creditPrice} />
        <PriceBoard catalog={catalog.data} />
      </Legacy>
    </Page>
  );
}

/** The customers, for the last step of the setup. Empty means "unknown" and
 *  never "none": `customersWithoutKeys` reads no evidence from it. */
async function roster(deps: { authToken?: string }): Promise<OrgRow[]> {
  try {
    const res = await listOrganizations(deps);
    if (res.status !== 200) return [];
    return partitionRoster((JSON.parse(res.body) as OrgList).organizations).roster;
  } catch {
    return [];
  }
}
