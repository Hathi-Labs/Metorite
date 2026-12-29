import { redirect } from "next/navigation";

import { listOrganizations } from "@/lib/console";
import { partitionRoster, type OrgList, type OrgRow } from "@/lib/format";
import { servingProviders } from "@/lib/providers";
import { faultMark } from "@/lib/providerHealth";
import { readAiCatalog, readProviderHealth } from "@/lib/read";
import { staffSession } from "@/lib/session";
import { readStamps } from "@/lib/stamps";
import { deadVendors, tierRows } from "@/lib/tierTable";
import Page, { Unconfigured } from "../ui/Page";
import { Stamps } from "../ui/Stamp";
import { SectionTabs } from "../ui/Tabs";
import CreditPrice from "./CreditPrice";
import Setup from "./Setup";
import TierTable from "./TierTable";

export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

// AI, tab Tiers. `?tier=tier-fast` opens the drawer of one tier, and
// `?edit=credit` opens the price of a credit. The setup steps and the Models
// tab use both.
export default async function AiPage({ searchParams }: { searchParams: Search }) {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  const deps = { authToken: session.authToken };
  const [q, catalog, health, orgs] = await Promise.all([
    searchParams,
    readAiCatalog(deps),
    readProviderHealth(deps),
    roster(deps),
  ]);

  // Live AND platform, both. A revoked row and the own key of one customer each
  // look like coverage in a list, and neither is coverage for everybody else. A
  // vendor that signs with the platform's identity (Vertex on aroh) is armed
  // with no row (AROH-4c).
  const armed = servingProviders(
    catalog.data.accounts,
    catalog.data.machineIdentityVendors,
  );
  const live = catalog.origin === "live" || catalog.origin === "sample";

  const tiers = tierRows(catalog.data, armed, deadVendors(health.data)).flatMap((g) => g.rows);
  const stamps = await readStamps(
    [
      { kind: "credit_price", id: "global" },
      ...tiers.flatMap((r) => [
        { kind: "tier", id: r.tier.slug },
        { kind: "tier_rate", id: `${r.tier.slug}/${r.job.task}` },
      ]),
    ],
    deps,
  );

  const page = (
    <Page title="AI" origin={catalog.origin} note={catalog.note}>
      <SectionTabs
        section="ai"
        current="/ai"
        faults={{ "/ai/models": faultMark(health.data) }}
        end={live && <CreditPrice price={catalog.data.creditPrice} open={q.edit === "credit"} />}
      />
      {/* A read that failed proves nothing, so it assigns no work. */}
      {live && <Setup catalog={catalog.data} orgs={orgs.length > 0 ? orgs : undefined} />}
      <TierTable
        catalog={catalog.data}
        armed={armed}
        dead={deadVendors(health.data)}
        start={typeof q.tier === "string" ? q.tier : undefined}
        empty={live ? undefined : "Not loaded"}
      />
    </Page>
  );
  return <Stamps data={stamps}>{page}</Stamps>;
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
