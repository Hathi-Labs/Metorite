import { redirect } from "next/navigation";

import { ConsoleUnconfigured, activityActions, listOperators, listOrganizations } from "@/lib/console";
import { partitionRoster } from "@/lib/format";
import { staffSession } from "@/lib/session";
import Page, { Unconfigured } from "../ui/Page";
import { SectionTabs } from "../ui/Tabs";
import Activity from "./Activity";

export const dynamic = "force-dynamic";

// The audit trail: each act of this company on a customer, newest first. Every
// role reads it, because a record of who did what must need no privilege.
//
// ⚠️ **The commercial record only.** It holds OUR acts on a customer. It is not
// a window into the customer's own data, and it must not become one.

/** The choices of one filter. A failed read leaves the filter short, and the
 *  log below still loads and says its own errors. */
async function choices<T>(read: Promise<{ status: number; body: string }>, pick: (body: never) => T[]): Promise<T[]> {
  try {
    const res = await read;
    return res.status === 200 ? pick(JSON.parse(res.body) as never) : [];
  } catch (e) {
    if (!(e instanceof ConsoleUnconfigured)) throw e;
    return [];
  }
}

export default async function ActivityPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  const deps = { authToken: session.authToken };
  const [actions, staff, orgs] = await Promise.all([
    choices(activityActions(deps), (b: { actions: string[] }) => b.actions),
    choices(listOperators(deps), (b: { operators: { email: string }[] }) => b.operators.map((o) => o.email)),
    choices(listOrganizations(deps), (b: { organizations: { slug: string; name: string }[] }) => b.organizations),
  ]);

  // A purged customer keeps its acts, so it stays in the filter, at the end.
  const { roster, purged } = partitionRoster(orgs);
  const named = (list: typeof orgs, mark = "") =>
    list.map((o) => ({ slug: o.slug, name: `${o.name}${mark}` })).sort((a, b) => a.name.localeCompare(b.name));

  return (
    <Page title="Team" origin="live">
      <SectionTabs section="team" current="/team" />
      <Activity
        actions={actions}
        staff={staff}
        orgs={[...named(roster), ...named(purged, ", deleted")]}
      />
    </Page>
  );
}
