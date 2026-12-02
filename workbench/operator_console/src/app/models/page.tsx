import { redirect } from "next/navigation";

import { servingProviders } from "@/lib/providers";
import { readAiCatalog } from "@/lib/read";
import { staffSession } from "@/lib/session";
import SectionTabs from "../SectionTabs";
import Shell, { Unconfigured } from "../Shell";
import DeclareModel from "./DeclareModel";
import ModelBrowser from "./ModelBrowser";

export const dynamic = "force-dynamic";

// The model catalog — WS-31 CP-10 slice 3, rebuilt as a browser.
//
// 🔴 **Tiers left this page.** It used to do two jobs: hold the catalog AND
// bind each tier to a model. That is why it was confusing — the reader had to
// know which of the two questions they were answering before they could read
// anything. Tiers and their backups now live at `/tiers`, and this page finds
// a model.
//
// ⚠️ **Readable by every role.** What we can call and what it costs are things
// the team should see without asking. Only the WRITES are gated, and the
// Console decides that — not this page.
//
// ⚠️ **Read HERE, server-side, with the caller's own token.** A shared token
// reaches the Console as `breakglass`, which bypasses the §5 role matrix and
// logs a warning on every page view.

export default async function ModelsPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  const catalog = await readAiCatalog({ authToken: session.authToken });

  // Live AND platform, both. A revoked row and an org-scoped BYOK row each look
  // like coverage in a list, and neither is coverage for everybody else. A
  // vendor that signs with the platform's identity (Vertex on aroh) is armed
  // with no row (AROH-4c).
  const armed = servingProviders(
    catalog.data.accounts,
    catalog.data.machineIdentityVendors,
  );

  return (
    <Shell
      title="Models"
      lede="Everything we can call, what each one is good at, and whether we can sell it yet."
      origin={catalog.origin}
      note={catalog.note}
    >
      <SectionTabs current="/models" />
      {/* The pricing cockpit lives on /pricing — D67 keyed the customer's
          price on the tier, and the owner's IA pass gave money its own
          page. This page is the SUPPLY side: what exists, what it can do,
          what WE pay. */}
      {/* ⚠️ `tiers` is passed for READING only — this page binds nothing. A
          card uses it to say whether any tier serves from that model, which is
          the difference between a load-bearing model and an idle one. The
          binding itself still lives at /tiers. */}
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
    </Shell>
  );
}
