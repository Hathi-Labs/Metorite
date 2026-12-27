import { redirect } from "next/navigation";
import { listOrganizations, orgUsage, ConsoleUnconfigured } from "@/lib/console";
import { fleetMoney } from "@/lib/fleet";
import { formatInr, formatPct } from "@/lib/money";
import type { OrgUsageView } from "@/lib/usage";
import Explain from "./Explain";
import { staffSession } from "@/lib/session";
import {
  formatPaise,
  partitionRoster,
  type OrgList,
  type OrgRow,
} from "@/lib/format";
import { readAiCatalog } from "@/lib/read";
import { rosterTotals } from "@/lib/roster";
import CustomerTable from "./CustomerTable";
import { goLiveSteps, railSummary } from "@/lib/golive";
import NewCustomer from "./NewCustomer";
import Header from "./Header";
import { productName, signInPlace } from "@/lib/brand";
import { provisionBothPlanes } from "@/lib/provision";

export const dynamic = "force-dynamic";

// The deployment the operator most often provisions onto — a prefilled default
// for the "New customer" form's `deployment_label`, NOT a hardcode and NOT a
// sole-deployment inference (both forbidden by name, D46.6 items 1 & 3). Read
// server-side; when unset the field is empty and the operator types it (the
// box's value is `gateway`). A wrong label is caught by the Console's 404.
function defaultDeploymentLabel(): string {
  return (process.env.OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL ?? "").trim();
}

// ⚠️ `StatusPill` and `SeatsCell` moved to `CustomerTable.tsx` with the rest of
// the row rendering. They are not duplicated — searching the roster needs
// client state, and a server component cannot hold a text box's value.

export default async function CustomersPage() {
  const gate = await staffSession();
  if (!gate.configured) {
    return (
      <main className="wrap">
        <h1>Operator Console</h1>
        <div className="banner">
          The staff gate is not configured. Set{" "}
          <code>OPERATOR_CONSOLE_STAFF_SECRET</code> on the server, then reload.
        </div>
      </main>
    );
  }
  if (!gate.ok) redirect("/login");

  let all: OrgRow[] = [];
  let error: string | null = null;
  // WS-50: the usage read, so each row can say what the customer paid us and
  // cost us. A failure here blanks only the money columns, never the list.
  let usageView: Partial<OrgUsageView> | null = null;
  let usageError: string | null = null;
  try {
    const u = await orgUsage(30, { authToken: gate.authToken });
    if (u.status === 200) usageView = JSON.parse(u.body) as Partial<OrgUsageView>;
    else usageError = `the Console answered ${u.status}`;
  } catch (e) {
    usageView = null;
    usageError =
      e instanceof ConsoleUnconfigured ? "the Console is not configured" : "the Console did not answer";
  }
  try {
    // ⚠️ The CALLER's session, not the shared token. Without it this read
    // reaches the Console as `breakglass`, which bypasses the role matrix
    // and logs a warning on every page view.
    const res = await listOrganizations({ authToken: gate.authToken });
    if (res.status === 200) {
      all = (JSON.parse(res.body) as OrgList).organizations;
    } else {
      error = `Console returned ${res.status}: ${res.body}`;
    }
  } catch (e) {
    error =
      e instanceof ConsoleUnconfigured
        ? "Customer Console is not configured (CUSTOMER_CONSOLE_URL / token)."
        : `Could not reach the Customer Console: ${String(e)}`;
  }

  // Tombstones are bookkeeping, not customers — they leave the roster, the
  // headline numbers and the empty-state decision, and reappear only in the
  // collapsed section at the bottom.
  const { roster: rows, purged } = partitionRoster(all);

  // The go-live rail judges the AI pipeline from the same read its pages
  // use. Its origin note is not repeated here — the rail is orientation, and
  // the sample banner belongs to the pages that show sample DATA.
  const aiCatalog = await readAiCatalog({ authToken: gate.authToken });

  const totals = rosterTotals(rows, new Date());
  const setupSteps = goLiveSteps(aiCatalog.data, rows);
  const setupJudged = setupSteps.filter((s) => s.state !== "info").length;
  const setupDone = setupSteps.filter((s) => s.state === "done").length;
  const nextSetup = setupSteps.find((s) => s.state === "todo" || s.state === "partial");
  const fleet = fleetMoney(rows, usageView, new Date());
  const moneyBySlug = Object.fromEntries(fleet.rows.map((r) => [r.org.slug, r.money]));

  return (
    <main className="wrap">
      <Header />
      <div className="pagehead">
        <div>
          <h1>Customers</h1>
          <p className="muted">
            Every customer organization on {productName()}. Click one to manage its
            plan, seats and AI credits.
          </p>
        </div>
        <NewCustomer
          defaultDeploymentLabel={defaultDeploymentLabel()}
          bothPlanes={provisionBothPlanes()}
        />
      </div>

      {error && <div className="banner">{error}</div>}

      {/* WS-50 slice 5: the go-live checklist has its own page. While a step
          is open, the list carries ONE line that names it and links there. */}
      {!railSummary(setupSteps) && nextSetup && (
        <div className="banner info">
          <strong>Setup: {setupDone} of {setupJudged} steps done.</strong> Next:{" "}
          {nextSetup.title}. <a href="/setup">Open the setup checklist →</a>
        </div>
      )}

      {!error && rows.length > 0 && (
        <div className="stats">
          {/* 🔴 Money leads: what the seats bring in each month, and what the
              business kept over the last 30 days. WS-50 replaced the bare
              "MRR", which nobody had defined on the page. */}
          <div className="stat good">
            <div className="lbl">
              Seats a month
              <Explain term="seats" detail="Every active paid subscription: seats bought × plan price." scope="Across customers" />
            </div>
            <div className="num">{formatPaise(totals.mrrPaise)}</div>
          </div>
          <div className={`stat${fleet.totals.profit !== null && fleet.totals.profit < 0 ? " loss" : ""}`}>
            <div className="lbl">
              Profit, 30 days
              <Explain term="profit" scope="Across customers" detail={
                fleet.totals.profit === null
                  ? "Save the credit price on the Pricing page to see this in rupees."
                  : `${formatInr(fleet.totals.charged)} we charged − ${formatInr(fleet.totals.aiCost)} AI cost = ${formatInr(fleet.totals.profit)}. Open Money for every customer.`
              } />
              {fleet.totals.estimated && <span className="est">estimated</span>}
            </div>
            <div className="num">{formatInr(fleet.totals.profit)}</div>
            <div className="sub">Margin {formatPct(fleet.totals.margin)} · <a href="/money">Money →</a></div>
          </div>
          {/* Attention is a JOIN of facts the Console has no column for, so it
              cannot be a lifecycle count. See `lib/roster.ts`. */}
          <div className={`stat ${totals.needsAttention > 0 ? "caution" : ""}`}>
            <div className="num">{totals.needsAttention}</div>
            <div className="lbl">need attention</div>
          </div>
          <div className="stat">
            <div className="num">{totals.customers}</div>
            <div className="lbl">customers</div>
            <div className="sub">
              {totals.active} active · {totals.trial} on trial
            </div>
          </div>
        </div>
      )}

      {!error && rows.length === 0 && (
        <div className="empty">
          <h2>No customers yet</h2>
          <p className="muted">Create your first customer. What happens next:</p>
          <ol className="muted">
            <li>
              You enter their company name, the owner&apos;s email, and how many
              seats they get — a free trial starts immediately.
            </li>
            <li>
              The owner signs in at <strong>{signInPlace()}</strong> with
              Google using that email — no invite link needed.
            </li>
            <li>
              When they&apos;ve paid, open the customer here and{" "}
              <strong>activate their plan</strong>.
            </li>
          </ol>
        </div>
      )}

      {!error && usageError && (
        <p className="field-hint warn">
          The money columns are empty because the usage figures did not load: {usageError}.
        </p>
      )}
      {!error && rows.length > 0 && <CustomerTable rows={rows} money={moneyBySlug} />}

      {!error && purged.length > 0 && (
        <details style={{ marginTop: 24 }}>
          <summary className="muted" style={{ cursor: "pointer" }}>
            {purged.length} purged{" "}
            {purged.length === 1 ? "organization" : "organizations"} — data
            destroyed; the record is kept for billing history
          </summary>
          <div className="tablewrap">
            {/* ⚠️ A wide table must scroll INSIDE its own box. Without this the
            table widens the document and the whole page scrolls
            sideways, which moves the nav and every other panel with
            it. Measured at 390px on 2026-09-20. */}
            <table>
              <tbody>
                {purged.map((o) => (
                  <tr key={o.slug}>
                    <td>
                      <a href={`/customers/${encodeURIComponent(o.slug)}`}>
                        {o.name}
                      </a>
                      <div className="muted small">{o.slug}</div>
                    </td>
                    <td className="muted">purged</td>
                    <td className="muted">{formatPaise(o.mrr_paise)} was MRR</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </main>
  );
}
