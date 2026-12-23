/**
 * The sample claims of the first open. The screen shows them only while the app holds no claim of its own, and marks
 * each one "Sample". They live in this file, never in the store. An approval, a rejection or a payment of a sample
 * changes this page only.
 *
 * Three samples are in the name of the member who views the page, so My claims shows how a claim moves. The others
 * are in the names of made-up colleagues, so Approvals and To pay have work in them. No sample holds a receipt file,
 * because a sample has no record to hold one.
 *
 * "Save as a new claim" copies the title and the expenses of a sample into a new claim of the member. It never copies
 * a person, a team, a decision or a payment of a sample (`copyOfSample`).
 *
 * Each date counts from today, so a sample never reads as old. The colleagues are made up.
 */
import { addDays, type Category, type ClaimStatus } from "./expense";
import { emptyLine, newClaim, newKey, rowOf, type ClaimForm, type ClaimRow, type Viewer } from "./data";

interface SampleLine {
  /** Days before today. */
  ago: number;
  category: Category;
  /** In rupees. */
  amount: number;
  reason: string;
}

interface Sample {
  id: string;
  number: string;
  title: string;
  /** Null for a claim of the member who views the page. */
  by: { name: string; email: string; team: string } | null;
  note?: string;
  status: ClaimStatus;
  /** Days before today. */
  submittedAgo?: number;
  decided?: { ago: number; by: string; reason?: string };
  paid?: { ago: number; ref: string; by: string };
  lines: SampleLine[];
}

const SAMPLES: readonly Sample[] = [
  {
    id: "sample-8", number: "CLM-SAMPLE-0008", title: "Client visit to Pune", by: null, status: "submitted", submittedAgo: 1,
    note: "Two days at the plant of the client for the line audit.",
    lines: [
      { ago: 6, category: "travel", amount: 1_840, reason: "Train, Mumbai to Pune and back, 3 AC" },
      { ago: 6, category: "local", amount: 620, reason: "Cab, Pune station to the plant" },
      { ago: 5, category: "lodging", amount: 4_200, reason: "Hotel, one night" },
      { ago: 5, category: "meals", amount: 780, reason: "Lunch and dinner" },
      { ago: 5, category: "local", amount: 450, reason: "Cab, the plant to the station" },
    ],
  },
  {
    id: "sample-7", number: "CLM-SAMPLE-0007", title: "Trade fair in Mumbai", by: { name: "Anjali Rao", email: "anjali@example.in", team: "Sales" },
    status: "submitted", submittedAgo: 2, note: "Our stand at the packaging fair, three days.",
    lines: [
      { ago: 12, category: "travel", amount: 6_450, reason: "Flight, Bengaluru to Mumbai and back" },
      { ago: 11, category: "lodging", amount: 9_800, reason: "Hotel, two nights near the fair" },
      { ago: 11, category: "local", amount: 1_150, reason: "Cabs to the fair" },
      { ago: 10, category: "meals", amount: 1_620, reason: "Meals on the three days" },
    ],
  },
  {
    id: "sample-6", number: "CLM-SAMPLE-0006", title: "Spare belt for the packing line", by: { name: "Rakesh Patil", email: "rakesh@example.in", team: "Production" },
    status: "submitted", submittedAgo: 3, note: "The line stopped. Stores had no belt, so I bought one in the market.",
    lines: [
      { ago: 4, category: "supplies", amount: 3_480, reason: "Drive belt, B-42, from the market" },
      { ago: 4, category: "fuel", amount: 600, reason: "Fuel for the trip to the market" },
    ],
  },
  {
    id: "sample-5", number: "CLM-SAMPLE-0005", title: "Printer paper and toner", by: { name: "Farah Khan", email: "farah@example.in", team: "Admin" },
    status: "approved", submittedAgo: 8, decided: { ago: 5, by: "Priya Menon" },
    lines: [
      { ago: 9, category: "supplies", amount: 1_740, reason: "Paper, 6 reams" },
      { ago: 9, category: "supplies", amount: 1_200, reason: "Toner cartridge" },
    ],
  },
  {
    id: "sample-4", number: "CLM-SAMPLE-0004", title: "Team lunch after the release", by: null, status: "draft",
    lines: [{ ago: 2, category: "meals", amount: 3_150, reason: "Lunch for the team of six" }],
  },
  {
    id: "sample-3", number: "CLM-SAMPLE-0003", title: "Dinner with the auditors", by: { name: "Suresh Iyer", email: "suresh@example.in", team: "Accounts" },
    status: "rejected", submittedAgo: 10, decided: { ago: 7, by: "Priya Menon", reason: "A dinner with a client or an auditor needs approval first. Ask your manager, then file it again." },
    lines: [{ ago: 14, category: "meals", amount: 5_600, reason: "Dinner for four" }],
  },
  {
    id: "sample-2", number: "CLM-SAMPLE-0002", title: "Internet at home, last month", by: null, status: "paid", submittedAgo: 18,
    decided: { ago: 16, by: "Priya Menon" }, paid: { ago: 12, ref: "UTR SAMPLE 0002", by: "Kiran Desai" },
    lines: [{ ago: 25, category: "phone", amount: 1_199, reason: "Broadband bill" }],
  },
  {
    id: "sample-1", number: "CLM-SAMPLE-0001", title: "Site visit to the Hosur plant", by: { name: "Vikram Shetty", email: "vikram@example.in", team: "Maintenance" },
    status: "paid", submittedAgo: 20, decided: { ago: 19, by: "Priya Menon" }, paid: { ago: 15, ref: "UTR SAMPLE 0001", by: "Kiran Desai" },
    lines: [
      { ago: 22, category: "fuel", amount: 1_400, reason: "Fuel, own car, 140 km" },
      { ago: 22, category: "meals", amount: 360, reason: "Lunch" },
    ],
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

/** The form of each sample, with dates that count from `today`. A claim of the member takes the name of `me`. */
export function sampleForms(today: string, me: Viewer | null): ClaimForm[] {
  return SAMPLES.map((s) => ({
    id: s.id, number: s.number, title: s.title,
    claimant: s.by ? s.by.name : me?.name || me?.email || "You",
    claimantEmail: s.by ? s.by.email : me?.email || "",
    team: s.by?.team ?? "", note: s.note ?? "", status: s.status,
    submittedOn: s.submittedAgo === undefined ? "" : addDays(today, -s.submittedAgo),
    decidedBy: s.decided?.by ?? "", decidedByEmail: "",
    decidedOn: s.decided ? addDays(today, -s.decided.ago) : "",
    rejectionReason: s.decided?.reason ?? "",
    paidOn: s.paid ? addDays(today, -s.paid.ago) : "", paymentRef: s.paid?.ref ?? "", paidBy: s.paid?.by ?? "",
    storedTotal: s.lines.reduce((sum, l) => sum + Math.round(l.amount * 100), 0), storedLineCount: s.lines.length,
    lines: s.lines.map((l) => ({ key: newKey(), spentOn: addDays(today, -l.ago), category: l.category, amount: String(l.amount), reason: l.reason })),
    receipts: [],
  }));
}

/** The list rows of the samples, each marked as a sample. */
export function sampleRows(forms: readonly ClaimForm[]): ClaimRow[] {
  return forms.map((f) => rowOf(f, true));
}

/**
 * A new draft claim of the member from a sample: the next real number, the name of the member, the title and the
 * expenses of the sample. It takes no person, team, note, decision or payment of the sample, because those are made
 * up. Each expense is a new line with no record id. A sample holds no receipt, so each receipt here is one that the
 * member added on this page.
 */
export function copyOfSample(sample: ClaimForm, existing: readonly string[], today: string, me: Viewer | null): ClaimForm {
  const lines = sample.lines.map((l) => ({ ...l, key: newKey(), id: undefined }));
  return { ...newClaim(existing, today, me), title: sample.title, lines: lines.length ? lines : [emptyLine(today)], receipts: sample.receipts };
}
