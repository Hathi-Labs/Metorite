import { redirect } from "next/navigation";
import { ConsoleUnconfigured, activityActions } from "@/lib/console";
import { staffSession } from "@/lib/session";
import { Legacy } from "../ui/Legacy";
import Page, { Unconfigured } from "../ui/Page";
import { SectionTabs } from "../ui/Tabs";
import ActivityFeed from "../activity/ActivityFeed";

export const dynamic = "force-dynamic";

// The audit trail — WS-31 CP-12f, D64.5.
//
// Every act this company took against a customer, newest first, across every
// customer. Readable by every role: a record of who did what is worth nothing
// if seeing it needs a privilege.
//
// ⚠️ **The commercial record only.** `control_audit` holds OUR acts against a
// tenant. It is not a window into the tenant's own data, and this page must
// not become one (D64.5, NG-1).

export default async function ActivityPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  // The filter dropdown offers only actions that actually occurred, read from
  // the data rather than from a constant list that would drift.
  let actions: string[] = [];
  try {
    const result = await activityActions({ authToken: session.authToken });
    if (result.status === 200) {
      actions = (JSON.parse(result.body) as { actions: string[] }).actions;
    }
  } catch (e) {
    if (!(e instanceof ConsoleUnconfigured)) throw e;
  }

  return (
    <Page title="Team" origin="live">
      <SectionTabs section="team" current="/team" />
      <Legacy>
        <ActivityFeed actions={actions} />
      </Legacy>
    </Page>
  );
}
