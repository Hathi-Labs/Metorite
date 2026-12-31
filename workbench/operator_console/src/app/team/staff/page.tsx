import { redirect } from "next/navigation";

import { ConsoleUnconfigured, listOperators, readOperatorSession } from "@/lib/console";
import { passkeyWord } from "@/lib/passkeySignin";
import { refusalText } from "@/lib/send";
import { staffSession } from "@/lib/session";
import { showsPasskeys, staffRefusal, type StaffRow, withoutPasskeys } from "@/lib/staffList";
import { readStamps } from "@/lib/stamps";
import { readWhoami } from "@/lib/whoami";
import { Notice } from "../../ui/Layout";
import Page, { Unconfigured } from "../../ui/Page";
import { Stamps } from "../../ui/Stamp";
import { SectionTabs } from "../../ui/Tabs";
import Staff from "../Staff";

export const dynamic = "force-dynamic";

// Our staff. ⚠️ **Every role reads it.** The team must see who holds power over
// our customers without asking. Only the WRITES are for an admin, and the
// Console decides that, not this page.

async function ownRow(rows: StaffRow[], authToken: string | undefined): Promise<string | null> {
  try {
    const got = await readOperatorSession({ authToken });
    const actor = got.status === 200 ? readWhoami(JSON.parse(got.body))?.actor?.toLowerCase() : undefined;
    return rows.find((r) => r.email.toLowerCase() === actor)?.id ?? null;
  } catch {
    return null;
  }
}

export default async function StaffPage() {
  const session = await staffSession();
  if (!session.configured) return <Unconfigured />;
  if (!session.ok) redirect("/login");

  let rows: StaffRow[] = [];
  let error: string | null = null;
  let me: string | null = null;
  try {
    // The caller's own token, so even this READ names them.
    const result = await listOperators({ authToken: session.authToken });
    if (result.status === 200) {
      rows = (JSON.parse(result.body) as { operators: StaffRow[] }).operators;
      if (passkeyWord() !== "on") rows = withoutPasskeys(rows);
      // Only a hidden button hangs on it. With no answer the button shows on each
      // row, and the Console refuses a reset of the own row in words.
      if (showsPasskeys(rows)) me = await ownRow(rows, session.authToken);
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
          <Staff rows={rows} me={me} />
        </Stamps>
      )}
    </Page>
  );
}
