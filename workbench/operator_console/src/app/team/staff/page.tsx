import { redirect } from "next/navigation";

import { ConsoleUnconfigured, listOperators, listOrganizations } from "@/lib/console";
import { partitionRoster } from "@/lib/format";
import { refusalText } from "@/lib/send";
import { staffSession } from "@/lib/session";
import { staffRefusal, type Customer, type StaffList } from "@/lib/staffList";
import { readStamps } from "@/lib/stamps";
import { Notice } from "../../ui/Layout";
import Page, { Unconfigured } from "../../ui/Page";
import { Stamps } from "../../ui/Stamp";
import { SectionTabs } from "../../ui/Tabs";
import Staff from "../Staff";
import StaffRoles from "../StaffRoles";

export const dynamic = "force-dynamic";

// Our staff. ⚠️ **Every role reads it.** The team must see who holds power over
// our customers without asking. Only the WRITES are for an admin, and the
// Console decides that, not this page.

/** The customers that a person can get. Null: the read failed, and the drawer says so. */
async function customers(authToken: string | undefined): Promise<Customer[] | null> {
  try {
    const res = await listOrganizations({ authToken });
    if (res.status !== 200) return null;
    const { roster } = partitionRoster((JSON.parse(res.body) as { organizations: (Customer & { status: string })[] }).organizations);
    return roster
      .filter((o) => o.status !== "deleted")
      .map((o) => ({ slug: o.slug, name: o.name }))
      .sort((a, b) => a.name.localeCompare(b.name));
  } catch {
    return null;
  }
}

export default async function StaffPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  let list: StaffList = { operators: [] };
  let error: string | null = null;
  try {
    // The caller's own token, so even this READ names them.
    const result = await listOperators({ authToken: session.authToken });
    if (result.status === 200) {
      list = JSON.parse(result.body) as StaffList;
    } else {
      // ⚠️ Never swallow it. An empty table would hide a Console whose staff
      // table was never made.
      // A 403 here is about the reader's customers, and an admin can get it.
      error = result.status === 403 ? "You may not see the staff list." : staffRefusal(result.status, refusalText(result.status, result.body));
    }
  } catch (e) {
    if (!(e instanceof ConsoleUnconfigured)) throw e;
    error = "The Customer Console is not configured on this deployment.";
  }

  // Only for the person who gives customers, in the drawer.
  const orgs = list.may_scope ? await customers(session.authToken) : null;
  const rows = list.operators;
  const stamps = await readStamps(rows.map((r) => ({ kind: "operator", id: r.email })), { authToken: session.authToken });
  return (
    <Page title="Team" origin="live">
      <SectionTabs section="team" current="/team/staff" />
      {error ? <Notice tone="danger">{error}</Notice> : (
        <Stamps data={stamps}>
          {list.super_admin ? <StaffRoles list={list} orgs={orgs} /> : <Staff rows={rows} />}
        </Stamps>
      )}
    </Page>
  );
}
