import { redirect } from "next/navigation";

import { servingProviders } from "@/lib/providers";
import { faultMark } from "@/lib/providerHealth";
import { readAccounts, readAiCatalog, readProviderHealth } from "@/lib/read";
import { staffSession } from "@/lib/session";
import { readStamps } from "@/lib/stamps";
import { Notice } from "../../ui/Layout";
import Page, { Unconfigured } from "../../ui/Page";
import { Stamps } from "../../ui/Stamp";
import { SectionTabs } from "../../ui/Tabs";
import CreditPrice from "../CreditPrice";
import ModelTable from "./ModelTable";

export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

// AI, tab Models: one table, each vendor over its own models. `?q=` fills the
// filter, so a model in a tier opens its own row.
export default async function ModelsPage({ searchParams }: { searchParams: Search }) {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  // Read TOGETHER. A failure in one is carried by its own `Sourced` wrapper,
  // so it never blanks the rest of the page.
  const deps = { authToken: session.authToken };
  const [q, catalog, accounts, health] = await Promise.all([
    searchParams,
    readAiCatalog(deps),
    readAccounts(deps),
    readProviderHealth(deps),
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

  // One banner for two reads. A key read that failed is the louder one.
  const worst = accounts.origin === "error" && catalog.origin !== "error" ? accounts : catalog;

  const vendors = [...accounts.data.map((a) => a.provider), ...catalog.data.models.map((m) => m.provider)];
  const stamps = await readStamps(
    [
      { kind: "credit_price", id: "global" },
      ...vendors.map((id) => ({ kind: "provider_key", id })),
      ...catalog.data.models.map((m) => ({ kind: "model", id: m.id })),
    ],
    deps,
  );

  const page = (
    <Page title="AI" origin={worst.origin} note={worst.note ?? catalog.note ?? accounts.note}>
      <SectionTabs
        section="ai"
        current="/ai/models"
        faults={{ "/ai/models": faultMark(health.data) }}
        end={live && <CreditPrice price={catalog.data.creditPrice} />}
      />
      {/* ⚠️ Never silent. A vendor with no balance beside it looks healthy. */}
      {(health.origin === "error" || health.origin === "missing") && (
        <Notice tone={health.origin === "error" ? "danger" : "info"}>{health.note ?? "Vendor balances did not load."}</Notice>
      )}
      <ModelTable
        catalog={catalog.data}
        accounts={accounts.data}
        accountsKnown={catalog.data.accountsKnown && accounts.origin !== "error"}
        identity={accounts.machineIdentityVendors ?? []}
        health={health.data}
        armed={armed}
        feed={catalog.data.feed}
        start={typeof q.q === "string" ? q.q : ""}
        now={new Date().toISOString()}
      />
    </Page>
  );
  return <Stamps data={stamps}>{page}</Stamps>;
}
