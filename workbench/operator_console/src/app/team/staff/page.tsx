import { redirect } from "next/navigation";

import { ConsoleUnconfigured, listOperators } from "@/lib/console";
import { refusalText } from "@/lib/send";
import { staffSession } from "@/lib/session";
import { staffRefusal, type StaffRow } from "@/lib/staffList";
import { readStamps } from "@/lib/stamps";
import { Notice } from "../../ui/Layout";
import Page, { Unconfigured } from "../../ui/Page";
import { Stamps } from "../../ui/Stamp";
import { SectionTabs } from "../../ui/Tabs";
import Staff from "../Staff";

export const dynamic = "force-dynamic";

// Our staff. ⚠️ **Every role reads it.** The team must see who holds power over
// our customers without asking. Only the WRITES are for an admin, and the
// Console decides that, not this page.

export default async function StaffPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  let rows: StaffRow[] = [];
  let error: string | null = null;
  try {
    // The caller's own token, so even this READ names them.
    const result = await listOperators({ authToken: session.authToken });
    if (result.status === 200) {
      rows = (JSON.parse(result.body) as { operators: StaffRow[] }).operators;
    } else {
      // ⚠️ Never swallow it. An empty table would hide a Console whose staff
      // table was never made.
      error = staffRefusal(result.status, refusalText(result.status, result.body));
    }
  } catch (e) {
    if (!(e instanceof ConsoleUnconfigured)) throw e;
    error = "The Customer Console is not configured on this deployment.";
  }

  const stamps = await readStamps(rows.map((r) => ({ kind: "operator", id: r.email })), { authToken: session.authToken });
  return (
    <Page title="Team" origin="live">
      <SectionTabs section="team" current="/team/staff" />
      {error ? <Notice tone="danger">{error}</Notice> : (
        <Stamps data={stamps}>
          <Staff rows={rows} />
        </Stamps>
      )}
    </Page>
  );
}
