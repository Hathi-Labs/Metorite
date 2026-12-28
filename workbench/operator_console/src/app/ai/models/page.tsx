import { redirect } from "next/navigation";

import { servingProviders } from "@/lib/providers";
import { faultMark } from "@/lib/providerHealth";
import { readAccounts, readAiCatalog, readProviderHealth } from "@/lib/read";
import { staffSession } from "@/lib/session";
import DeclareModel from "../../models/DeclareModel";
import ModelBrowser from "../../models/ModelBrowser";
import ProviderAdmin from "../../providers/ProviderAdmin";
import ProviderHealthPanel from "../../providers/ProviderHealthPanel";
import { Legacy } from "../../ui/Legacy";
import Page, { Unconfigured } from "../../ui/Page";
import { SectionTabs } from "../../ui/Tabs";

export const dynamic = "force-dynamic";

// AI, tab Models. OPC-1 puts the old boards of Models and Providers on this
// one address. OPC-3 replaces them with one table, grouped by vendor.
export default async function ModelsPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  // Read TOGETHER. A failure in one is carried by its own `Sourced` wrapper,
  // so it never blanks the rest of the page.
  const deps = { authToken: session.authToken };
  const [catalog, accounts, health] = await Promise.all([
    readAiCatalog(deps),
    readAccounts(deps),
    readProviderHealth(deps),
  ]);

  // Live AND platform, both. A revoked row and an org-scoped BYOK row each look
  // like coverage in a list, and neither is coverage for everybody else. A
  // vendor that signs with the platform's identity (Vertex on aroh) is armed
  // with no row (AROH-4c).
  const armed = servingProviders(
    catalog.data.accounts,
    catalog.data.machineIdentityVendors,
  );

  // One banner for two reads. A key read that failed is the louder one.
  const worst = accounts.origin === "error" && catalog.origin !== "error" ? accounts : catalog;

  return (
    <Page title="AI" origin={worst.origin} note={worst.note ?? catalog.note ?? accounts.note}>
      <SectionTabs section="ai" current="/ai/models" faults={{ "/ai/models": faultMark(health.data) }} />
      <Legacy>
        <ProviderHealthPanel rows={health.data} origin={health.origin} note={health.note} />
        <ProviderAdmin creds={accounts.data} machineIdentityVendors={accounts.machineIdentityVendors} />
        {/* `tiers` is passed for READING only: a card says whether any tier
            serves from that model. The binding itself is on the Tiers tab. */}
        <ModelBrowser
          models={catalog.data.models}
          feed={catalog.data.feed}
          armed={armed}
          tiers={catalog.data.tiers}
        />
        <DeclareModel
          tasks={catalog.data.tasks}
          accounts={catalog.data.accounts}
          accountsKnown={catalog.data.accountsKnown}
          machineIdentityVendors={catalog.data.machineIdentityVendors}
        />
      </Legacy>
    </Page>
  );
}
