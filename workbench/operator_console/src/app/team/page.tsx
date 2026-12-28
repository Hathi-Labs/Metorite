import { redirect } from "next/navigation";

import { ConsoleUnconfigured, activityActions, listOperators, listOrganizations, listUnroutedSignins } from "@/lib/console";
import { partitionRoster } from "@/lib/format";
import { staffSession } from "@/lib/session";
import { unroutedView } from "@/lib/unrouted";
import { Notice } from "../ui/Layout";
import Page, { Unconfigured } from "../ui/Page";
import { SectionTabs } from "../ui/Tabs";
import Activity from "./Activity";
import Unrouted from "./Unrouted";

export const dynamic = "force-dynamic";

// The audit trail: each act of this company on a customer, newest first. Every
// role reads it, because a record of who did what must need no privilege.
//
// ⚠️ **The commercial record only.** It holds OUR acts on a customer. It is not
// a window into the customer's own data, and it must not become one.

/** The choices of one filter. `null`: the read failed, and the page says so.
 *  A short filter with no word reads as "nobody else did a thing". */
async function choices<T>(read: Promise<{ status: number; body: string }>, pick: (body: never) => T[]): Promise<T[] | null> {
  try {
    const res = await read;
    return res.status === 200 ? pick(JSON.parse(res.body) as never) : null;
  } catch (e) {
    if (!(e instanceof ConsoleUnconfigured)) throw e;
    return null;
  }
}

/** The sign-ins that found no customer. An unset Console has its own words. */
async function unrouted(deps: Parameters<typeof listUnroutedSignins>[0]) {
  try {
    const res = await listUnroutedSignins(deps);
    return unroutedView(res.status, res.body);
  } catch (e) {
    if (!(e instanceof ConsoleUnconfigured)) throw e;
    return null;
  }
}

export default async function ActivityPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  const deps = { authToken: session.authToken };
  const [actions, staff, orgs, strangers] = await Promise.all([
    choices(activityActions(deps), (b: { actions: string[] }) => b.actions),
    choices(listOperators(deps), (b: { operators: { email: string }[] }) => b.operators.map((o) => o.email)),
    choices(listOrganizations(deps), (b: { organizations: { slug: string; name: string }[] }) => b.organizations),
    unrouted(deps),
  ]);

  // A purged customer keeps its acts, so it stays in the filter, at the end.
  const { roster, purged } = partitionRoster(orgs ?? []);
  const named = (list: typeof roster, mark = "") =>
    list.map((o) => ({ slug: o.slug, name: `${o.name}${mark}` })).sort((a, b) => a.name.localeCompare(b.name));

  return (
    <Page title="Team" origin="live">
      <SectionTabs section="team" current="/team" />
      {strangers && ("error" in strangers ? <Notice tone="danger">{strangers.error}</Notice> : <Unrouted read={strangers.read} />)}
      <Activity
        // Only a session of a person carries a token of its own (`session.ts`).
        named={session.authToken !== undefined}
        actions={actions ?? []}
        staff={staff ?? []}
        orgs={[...named(roster), ...named(purged, ", deleted")]}
        missing={[actions === null && "acts", staff === null && "staff", orgs === null && "customers"].filter((w) => w !== false)}
      />
    </Page>
  );
}
