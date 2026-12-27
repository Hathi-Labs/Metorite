/// <reference types="vite/client" />
/**
 * The real Studio requests that the tests of the approval card read (task 6727). Tests only: no page imports this file.
 *
 * Each call comes from the reference app itself: its own `data.ts` makes the write, as its screen does. So a change of
 * the shape of a write reaches the card tests. The file entries (`card.files`) are the ones that the gateway makes
 * (`invoke._field_entries`). `call` is the call that `invoke._door_call` stores.
 */
import type { AppRequest, AppRequestFile } from "@/lib/appRequest";

type Data = Record<string, unknown>;
interface Plan {
  action: string;
  args: { id?: string; data: Data };
}
type Mod = Record<string, (...args: never[]) => unknown>;

const FILES = import.meta.glob<Mod>("../../../../packages/acb_common/acb_common/studio_templates/{shipments,spare_parts,expenses,recruiting}/screens/*/data.ts", { eager: true });

/** A function of the `data.ts` of a reference app. */
function from<T>(app: string, name: string): (...args: unknown[]) => T {
  const found = Object.entries(FILES).find(([path]) => path.includes(`/${app}/`));
  if (!found || typeof found[1][name] !== "function") throw new Error(`${app} has no ${name}`);
  return found[1][name] as unknown as (...args: unknown[]) => T;
}

export const PKG = "c1a0f3d2-5b6e-4c7d-8e9f-0a1b2c3d4e5f";
export const SHIPMENT = "3f0c9a51-7d2e-4b8a-9c61-5e4d3c2b1a09";
export const PROOF_1 = "11111111-aaaa-4bbb-8ccc-000000000001";
export const PROOF_2 = "11111111-aaaa-4bbb-8ccc-000000000002";
export const PROOF_NEW = "11111111-aaaa-4bbb-8ccc-000000000003";
export const PART = "7b1d2c3e-4f5a-4678-9abc-def012345678";
export const CLAIM = "9c8b7a65-4d3e-4f21-8a0b-1c2d3e4f5a6b";
export const LINE_1 = "22222222-aaaa-4bbb-8ccc-000000000001";
export const LINE_2 = "22222222-aaaa-4bbb-8ccc-000000000002";
export const RECEIPT = "33333333-aaaa-4bbb-8ccc-000000000001";
export const OPENING = "44444444-aaaa-4bbb-8ccc-000000000001";
export const CANDIDATE = "55555555-aaaa-4bbb-8ccc-000000000001";
/** The stamp of the record. The gateway keeps it for a change that names a file field, and never for a new record. */
export const STAMP = "2026-12-24T09:00:00.123456+00:00";
export const NOW = Date.parse("2026-12-24T10:15:42Z");

const BY = { name: "Asha Kulkarni", email: "asha@example.in", now: NOW };
const file = (id: string, name: string) => ({ key: id, id, name, mime: "image/jpeg", size: 1 });

/** One request of the Studio door, as `GET /agent-access/requests` gives it. */
export function studioRequest(app: string, uses: string, title: string, body: unknown, files: AppRequestFile[] = [], n = 1): AppRequest {
  return {
    request_id: `a60e8cc6-81e5-4e3a-ac8e-2ca42970${String(n).padStart(4, "0")}`,
    run_id: `b60e8cc6-81e5-4e3a-ac8e-2ca42970${String(n).padStart(4, "0")}`,
    state: "awaiting", decision: null, source: "studio", app: "studio", subject: PKG, op: "change", class: "B",
    client_via: "studio:door",
    card: { app_name: app, title, class_line: `You can undo this in ${app}.`, client: "Studio", ...(files.length ? { files } : {}) },
    call: {
      method: "POST", template: "/studio/apps/{app_id}/actions/{action}", path: `/studio/apps/${PKG}/actions/${uses}`,
      query: [["uses", uses]], body, if_match: files.length && Object.hasOwn(body as object, "id") ? STAMP : null,
    },
    expires_at: "2099-01-01T10:00:00+00:00", created_at: "2026-12-24T10:15:43+00:00", decided_at: null,
  };
}

/** The request of one plan of an app. */
function asked(app: string, title: string, plan: Plan | null, files: AppRequestFile[], n: number): AppRequest {
  if (!plan) throw new Error(`${app} made no plan`);
  const { id, data } = plan.args;
  return studioRequest(app, plan.action, title, id === undefined ? { data } : { id, data }, files, n);
}

/** A second delivery in Shipments: two proofs of the first one, one new proof, one new line with its slot. */
export function secondDelivery(): AppRequest {
  const line = (position: number, kind: string, stage: string) => ({
    id: `66666666-aaaa-4bbb-8ccc-00000000000${position}`, kind, stage, position, happened_at: "2026-12-22T09:00:00Z",
    saved_at: "2026-12-22T09:00:00Z", author: "Ben", author_email: "ben@example.in",
  });
  const form = from<Data>("shipments", "shipFormOf")({
    id: SHIPMENT, reference: "SO-1042", customer: "Lotus Packaging", carrier: "Bluewing", tracking: "BWC1", origin: "Pune",
    destination: "Nagpur", packages: 3, weight: 42.5, due: "2026-12-25", stage: "out for delivery", last_place: "Nagpur",
    problem: null, problem_at: null, receiver: null, delivered_at: null, proof: [{ id: PROOF_1 }, { id: PROOF_2 }], files: [],
    notes: "", event_count: 2, last_event_at: "2026-12-22T09:00:00Z", added_by: "Asha", added_by_email: "asha@example.in",
  }, from<unknown[]>("shipments", "linesOf")([line(2, "opened again", "out for delivery"), line(1, "delivered", "delivered")]));
  const draft = {
    action: "deliver", stage: "delivered", place: "Nagpur", due: "", note: "Left with the guard at gate 2.",
    receiver: "Farah Shaikh", when: null, proof: [file(PROOF_NEW, "gate-2.jpg")],
  };
  return asked("Shipments", "Change a record of shipment. Attach 1 file (JPEG, 2.1 MB).",
    from<Plan | null>("shipments", "changePlan")(form, draft, BY),
    [{ field: "proof", change: "keep" }, { field: "proof", change: "keep" }, { field: "proof", change: "add", name: "gate-2.jpg" }], 1);
}

/** A stock change in Spares: 4 pieces go out, with one new line. */
export function stockChange(): AppRequest {
  const part = from<Data>("spare_parts", "partFormOf")({
    id: PART, number: "BRG-6204", name: "Bearing 6204", bin: "A-12", supplier: "Sai Bearings", unit: "pcs",
    unit_cost: { minor: 18500, currency: "INR" }, reorder_at: 5, order_qty: 20, on_hand: 12, notes: "", photo: null, files: [],
    move_count: 6, last_move_at: "2026-12-20T09:00:00Z", added_by: "Asha", added_by_email: "asha@example.in",
  }, []);
  return asked("Spares", "Change a record of part.",
    from<Plan | null>("spare_parts", "stockPlan")(part, { kind: "out", quantity: "4", reason: "Pump 3, job 118", order: "leave" }, BY), [], 2);
}

const claim = (over: Data) => ({
  number: "EXP-0007", title: "Site visit to Nagpur", claimant: "Asha Kulkarni", claimantEmail: "asha@example.in", team: "Service",
  note: "", status: "draft", submittedOn: "", decidedBy: "", decidedByEmail: "", decidedOn: "", rejectionReason: "", paidOn: "",
  paymentRef: "", paidBy: "", storedTotal: 0, storedLineCount: 0, receipts: [], ...over,
});
const expense = (key: string, spentOn: string, category: string, amount: string, reason: string, id?: string) =>
  ({ key, spentOn, category, amount, reason, ...(id ? { id } : {}) });

/** A new expense claim with three lines and one receipt, sent for approval. */
export function newClaim(): AppRequest {
  const form = claim({
    lines: [
      expense("a", "2026-12-21", "travel", "1,840", "Train to Nagpur"),
      expense("b", "2026-12-21", "stay", "3200", "One night, two people"),
      expense("c", "2026-12-22", "meals", "612.50", "Lunch with the customer"),
    ],
    receipts: [file(RECEIPT, "hotel bill.pdf")],
  });
  return asked("Expense claims", "Add a record to claim. Attach 1 file (PDF, 240 KB).",
    from<Plan>("expenses", "savePlan")(form, true, "2026-12-24"), [{ field: "receipts", change: "add", name: "hotel bill.pdf" }], 3);
}

/** An edit of a claim: one line changes, one line leaves the claim, and one line is new. Two fields are cleared. */
export function changedClaim(): AppRequest {
  const one = expense("a", "2026-12-21", "travel", "1840", "Train to Nagpur", LINE_1);
  const two = expense("b", "2026-12-21", "stay", "3200", "One night", LINE_2);
  const before = claim({ id: CLAIM, lines: [one, two], receipts: [file(RECEIPT, "")] });
  const form = { ...before, team: "", lines: [{ ...one, amount: "1480" }, expense("c", "2026-12-22", "meals", "450", "Lunch")] };
  return asked("Expense claims", "Change a record of claim.",
    from<Plan>("expenses", "savePlan")(form, false, "2026-12-24", before), [{ field: "receipts", change: "keep" }], 4);
}

/** An edit of a candidate: a relation to an opening, and a cleared phone. */
export function changedCandidate(): AppRequest {
  const form = {
    id: CANDIDATE, name: "Meera Iyer", email: "meera@example.in", phone: "", opening: OPENING, source: "", owner: "", ownerName: "",
    stage: "applied", stageSince: "", joiningDate: "", addedBy: "", addedByEmail: "", addedAt: "", notes: [], files: [],
  };
  return asked("Recruiting", "Change a record of candidate.", from<Plan>("recruiting", "candidatePlan")(form, NOW), [], 5);
}
