import { redirect } from "next/navigation";

import { cleanStartAllowed } from "@/lib/cleanStartAllowed";
import { ConsoleUnconfigured, listOrganizations } from "@/lib/console";
import type { OrgList } from "@/lib/format";
import { isDeleted } from "@/lib/roster";
import { staffSession } from "@/lib/session";
import { Notice } from "../ui/Layout";
import Page, { Unconfigured } from "../ui/Page";
import CleanStart from "./CleanStart";

export const dynamic = "force-dynamic";

// "Clean start" (OPC-8, task 7048): pick customers, see before and after, then
// put them on a free trial. The Console refuses it while its switch is off.

const BACK = { href: "/", label: "Customers" };

export default async function CleanStartPage() {
  const gate = await staffSession();
  if (!gate.configured) return <Unconfigured />;
  if (!gate.ok) redirect("/login");
  const deps = { authToken: gate.authToken };
  const { list, error } = await read(deps);
  const allowed = list?.clean_start === true && (await cleanStartAllowed(deps));
  return (
    <Page back={BACK} origin="live">
      {error ? (
        <Notice tone="danger">{error}</Notice>
      ) : !list?.clean_start ? (
        <Notice tone="warn">Clean start is off on this Console.</Notice>
      ) : !allowed ? (
        <Notice tone="warn">Only an admin can run a clean start.</Notice>
      ) : (
        <CleanStart
          orgs={list.organizations
            .filter((o) => !isDeleted(o))
            .map((o) => ({ slug: o.slug, name: o.name, status: o.status, balance: o.credit_balance }))}
        />
      )}
    </Page>
  );
}

async function read(deps: { authToken?: string }): Promise<{ list: OrgList | null; error: string | null }> {
  try {
    const res = await listOrganizations(deps);
    if (res.status !== 200) return { list: null, error: `The customers did not load: the Console answered ${res.status}.` };
    return { list: JSON.parse(res.body) as OrgList, error: null };
  } catch (e) {
    return {
      list: null,
      error: e instanceof ConsoleUnconfigured ? "The Console is not configured." : "The Console did not answer.",
    };
  }
}
