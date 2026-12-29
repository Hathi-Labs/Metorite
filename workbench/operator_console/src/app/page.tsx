import { redirect } from "next/navigation";

import { cleanStartAllowed } from "@/lib/cleanStartAllowed";
import { ConsoleUnconfigured, listOrganizations, orgUsage } from "@/lib/console";
import { fleetMoney } from "@/lib/fleet";
import type { OrgList, OrgRow } from "@/lib/format";
import { provisionBothPlanes } from "@/lib/provision";
import { consoleQuery, rangeFrom } from "@/lib/range";
import { isDeleted } from "@/lib/roster";
import { staffSession } from "@/lib/session";
import type { OrgUsageView } from "@/lib/usage";
import CustomerTable from "./CustomerTable";
import s from "./customers.module.css";
import NewCustomer from "./NewCustomer";
import { CountsFrom } from "./ui/CountsFrom";
import { Notice } from "./ui/Layout";
import Page, { Unconfigured } from "./ui/Page";
import { SectionTabs } from "./ui/Tabs";

export const dynamic = "force-dynamic";

// The deployment the operator most often provisions onto — a prefilled default
// for the "New customer" form's `deployment_label`, NOT a hardcode and NOT a
// sole-deployment inference (both forbidden by name, D46.6 items 1 & 3). Read
// server-side; when unset the field is empty and the operator types it. A wrong
// label is caught by the Console's 404.
function defaultDeploymentLabel(): string {
  return (process.env.OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL ?? "").trim();
}

export default async function CustomersPage({ searchParams }: { searchParams: Promise<{ older?: string }> }) {
  const gate = await staffSession();
  if (!gate.configured) return <Unconfigured />;
  if (!gate.ok) redirect("/login");

  // ⚠️ The CALLER's session, not the shared token. Without it each read reaches
  // the Console as `breakglass`, which bypasses the role matrix and logs a
  // warning on every page view.
  const deps = { authToken: gate.authToken };
  const now = new Date();
  const range = rangeFrom({ older: (await searchParams).older }, now);
  // A usage read that fails blanks only the money columns, never the list.
  const [list, usage] = await Promise.all([read(listOrganizations(deps)), read(orgUsage(30, deps, consoleQuery(range)))]);
  const orgs: OrgRow[] = list.body ? (list.body as OrgList).organizations : [];
  const mayStart = (list.body as OrgList | null)?.clean_start === true && (await cleanStartAllowed(deps));
  const view = usage.body as Partial<OrgUsageView> | null;
  // One join for the list, the Money page and the customer page, so the three
  // never quote two profits for one customer.
  const fleet = fleetMoney(orgs, view, now);

  return (
    <Page title="Customers" origin="live">
      <SectionTabs
        section="customers"
        current="/"
        end={<CountsFrom orgs={orgs.filter((o) => !isDeleted(o))} path="/" range={range} now={now} />}
      />
      {list.error ? (
        <Notice tone="danger">The customers did not load: {list.error}</Notice>
      ) : (
        <>
          {usage.error && <Notice tone="warn">The money did not load: {usage.error}</Notice>}
          <CustomerTable
            orgs={orgs}
            money={Object.fromEntries(fleet.rows.map((r) => [r.org.slug, r.money]))}
            drawsSince={view?.drawsSince ?? null}
            windowDays={fleet.windowDays}
            add={
              <span key="add" className={s.adds}>
                {mayStart && <a className={s.start} href="/clean-start">Clean start</a>}
                <NewCustomer
                  defaultDeploymentLabel={defaultDeploymentLabel()}
                  bothPlanes={provisionBothPlanes()}
                />
              </span>
            }
          />
        </>
      )}
    </Page>
  );
}

/** One read of the Console: the body, or why there is none. */
async function read(call: Promise<{ status: number; body: string }>): Promise<{ body: unknown; error: string | null }> {
  try {
    const res = await call;
    if (res.status !== 200) return { body: null, error: `the Console answered ${res.status}.` };
    return { body: JSON.parse(res.body), error: null };
  } catch (e) {
    return {
      body: null,
      error: e instanceof ConsoleUnconfigured ? "the Console is not configured." : "the Console did not answer.",
    };
  }
}
