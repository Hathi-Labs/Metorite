// The drawer of a person: the role and the customers, and the writes of a Save
// (OPC-ID-9c, `operator_signin_and_record.md` §11.5).
//
// ⚠️ Nothing here decides who may act. `GET /operators` says it, and the
// Console asks its guards again on each write.

import type { IconName } from "./icons";
import { typedReason } from "./reason";
import type { Sent } from "./send";
import { capital, staffRefusal, type Customer, type StaffRow } from "./staffList";

export const SUPER = "super_admin";

/** The four roles, each with an icon and one line. "Also staff" is gone from
 *  the admin: while a super admin exists, only that role changes staff. */
export const ROLE_CHOICES: { value: string; label: string; line: string; icon: IconName }[] = [
  { value: "viewer", label: "Viewer", line: "Reads everything. Changes nothing.", icon: "viewer" },
  { value: "editor", label: "Editor", line: "Runs customers: seats, plans and credits.", icon: "edit" },
  { value: "admin", label: "Admin", line: "Also prices, keys, suspend and delete.", icon: "admin" },
  { value: SUPER, label: "Super admin", line: "Everything, and who is staff.", icon: "owner" },
];
export const roleIcon = (role: string): IconName | null => ROLE_CHOICES.find((r) => r.value === role)?.icon ?? null;

export type StaffDraft = { role: string; all: boolean; customers: Customer[] };

export const staffDraft = (r: StaffRow): StaffDraft => ({
  role: r.role,
  all: r.customer_scope !== "assigned",
  customers: r.customers ?? [],
});

/** A super admin holds all customers, so the role decides for that person. */
export const holdsAll = (d: StaffDraft): boolean => d.all || d.role === SUPER;

/** What the "Customers" column says. */
export function customersWords(r: StaffRow): string {
  if (r.customer_scope === undefined) return "Not known";
  if (r.customer_scope !== "assigned") return "All";
  if (!r.customers) return "Some";
  const n = r.customers.length;
  return n === 0 ? "None" : `${n} customer${n === 1 ? "" : "s"}`;
}

const slugs = (d: StaffDraft): string[] => (holdsAll(d) ? [] : d.customers.map((c) => c.slug).sort());
const scopeChanged = (d: StaffDraft, was: StaffDraft): boolean =>
  holdsAll(d) !== holdsAll(was) || slugs(d).join() !== slugs(was).join();

export type StaffStep = { part: "role" | "customers"; path: string; body: Record<string, unknown> };

/** The writes of a Save, in order.
 *
 * 🔴 The Console refuses a super admin with assigned customers, after each
 * write. So the customers go first, and for a super admin who gets a lower role
 * the role goes first. For another person that order also never gives a higher
 * role together with the wider old customers. */
export function staffSteps(id: string, d: StaffDraft, was: StaffDraft, mayScope: boolean, reason: string): StaffStep[] {
  const why = typedReason(reason);
  const steps: StaffStep[] = [];
  if (mayScope && scopeChanged(d, was)) {
    const all = holdsAll(d);
    steps.push({
      part: "customers",
      path: `/api/operator/operators/${id}/scope`,
      body: { customer_scope: all ? "all" : "assigned", org_slugs: slugs(d), ...why },
    });
  }
  if (d.role !== was.role) {
    const role: StaffStep = { part: "role", path: `/api/operator/operators/${id}`, body: { role: d.role, ...why } };
    if (was.role === SUPER) steps.unshift(role);
    else steps.push(role);
  }
  return steps;
}

/** The draft of the server after the parts that landed. */
export const staffLanded = (was: StaffDraft, d: StaffDraft, saved: StaffStep["part"][]): StaffDraft => ({
  role: saved.includes("role") ? d.role : was.role,
  all: saved.includes("customers") ? holdsAll(d) : was.all,
  customers: saved.includes("customers") ? (holdsAll(d) ? [] : d.customers) : was.customers,
});

/** Run the writes, and stop at the first refusal. A person must read which part
 *  is saved, because the first one can cut the access of a colleague. */
export async function runStaff(
  steps: StaffStep[],
  send: (path: string, method: "PATCH", body: unknown) => Promise<Sent<unknown>>,
): Promise<{ saved: StaffStep["part"][]; error: string | null }> {
  const saved: StaffStep["part"][] = [];
  for (const step of steps) {
    const got = await send(step.path, "PATCH", step.body);
    if (!got.ok) {
      const said = staffRefusal(got.status, got.error);
      return { saved, error: saved.length ? `${capital(saved[0])} saved. ${capital(step.part)} not saved: ${said}` : said };
    }
    saved.push(step.part);
  }
  return { saved, error: null };
}
