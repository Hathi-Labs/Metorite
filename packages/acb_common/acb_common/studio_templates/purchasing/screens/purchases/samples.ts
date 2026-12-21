/**
 * The sample requests of the first open. The screen shows them only while the app holds no request of its own, and
 * marks each one "Sample". They live in this file, never in the store. An approval or a rejection of a sample
 * changes this page only. "Save as a new request" copies the title, the team, the date, the reason and the items of
 * a sample into a new request of the member. It never copies the sample quotes, because their vendors are made up.
 *
 * Each date counts from today, so a sample never reads as old. The vendors and the people are made up.
 */
import { addDays, type RequestStatus } from "./purchase";
import { newKey, rowOf, type RequestForm, type RequestRow } from "./data";

interface SampleItem {
  item: string;
  detail?: string;
  unit?: string;
  quantity: number;
  price: number;
}

interface SampleQuote {
  vendor: string;
  contact?: string;
  total: number;
  days?: number;
  terms?: string;
  /** Days from today. A negative number is a quote that has expired. */
  validFor?: number;
  note?: string;
  chosen?: boolean;
}

interface Sample {
  id: string;
  number: string;
  title: string;
  team: string;
  by: string;
  email: string;
  /** Days from today. */
  needIn: number;
  reason: string;
  status: RequestStatus;
  /** Days before today. */
  submittedAgo?: number;
  decided?: { ago: number; by: string; po?: string; reason?: string };
  receivedAgo?: number;
  items: SampleItem[];
  quotes: SampleQuote[];
}

const SAMPLES: readonly Sample[] = [
  {
    id: "sample-6", number: "PR-SAMPLE-0006", title: "Laptops for two new designers", team: "Design", by: "Anjali Rao",
    email: "anjali@example.in", needIn: 10, status: "submitted", submittedAgo: 1,
    reason: "Two designers join on the 1st. Their work needs 16 GB of memory and a colour-true screen.",
    items: [
      { item: "Laptop, 16 GB, 512 GB SSD", detail: "14 inch, sRGB screen", unit: "nos", quantity: 2, price: 92_000 },
      { item: "Laptop bag", unit: "nos", quantity: 2, price: 1_800 },
    ],
    quotes: [
      { vendor: "Pixel Systems", contact: "Rohan, +91 98450 11220", total: 1_89_400, days: 3, terms: "30 days credit", validFor: 12 },
      { vendor: "Shree Laxmi IT Mart", contact: "sales@laxmiit.example.in", total: 1_86_900, days: 7, terms: "Full advance", validFor: 20,
        note: "Bags are a free gift with the order." },
      { vendor: "Sai Computers", total: 1_84_500, days: 5, terms: "15 days credit", validFor: -2, note: "The price held until two days ago." },
    ],
  },
  {
    id: "sample-5", number: "PR-SAMPLE-0005", title: "Safety shoes for the shop floor", team: "Production", by: "Rakesh Patil",
    email: "rakesh@example.in", needIn: 3, status: "submitted", submittedAgo: 2,
    reason: "The new shift starts next week. The safety audit needs shoes for every worker on the floor.",
    items: [{ item: "Safety shoes, steel toe", detail: "Sizes 6 to 11", unit: "pair", quantity: 25, price: 1_450 }],
    quotes: [
      { vendor: "Karam Safety Store", total: 38_350, days: 4, terms: "Pay on delivery", validFor: 15 },
      { vendor: "Udyog Safety Wear", total: 36_250, days: 6, terms: "30 days credit", validFor: 30 },
    ],
  },
  {
    id: "sample-4", number: "PR-SAMPLE-0004", title: "Whiteboard and markers for the meeting room", team: "Admin", by: "Farah Khan",
    email: "farah@example.in", needIn: 14, status: "draft", reason: "",
    items: [
      { item: "Magnetic whiteboard", detail: "6 x 4 ft", unit: "nos", quantity: 1, price: 6_500 },
      { item: "Whiteboard markers", unit: "box", quantity: 3, price: 420 },
    ],
    quotes: [],
  },
  {
    id: "sample-3", number: "PR-SAMPLE-0003", title: "Yearly service contract for the air compressor", team: "Maintenance",
    by: "Vikram Shetty", email: "vikram@example.in", needIn: 6, status: "approved", submittedAgo: 7,
    decided: { ago: 4, by: "Priya Menon", po: "PO-SAMPLE-0002" },
    reason: "The current contract ends this month. A breakdown stops the paint line.",
    items: [{ item: "Annual maintenance contract", detail: "4 visits, parts at cost", unit: "year", quantity: 1, price: 60_000 }],
    quotes: [
      { vendor: "Airtech Services", total: 64_900, days: 2, terms: "Quarterly billing", validFor: 25, chosen: true },
      { vendor: "Compressor Care India", total: 71_980, days: 5, terms: "Full advance", validFor: 25 },
    ],
  },
  {
    id: "sample-2", number: "PR-SAMPLE-0002", title: "Office chairs for the second floor", team: "Admin", by: "Farah Khan",
    email: "farah@example.in", needIn: 20, status: "rejected", submittedAgo: 9,
    decided: { ago: 6, by: "Priya Menon", reason: "Wait until the new office lease is signed. Ask again next month." },
    reason: "Twelve chairs are broken or missing.",
    items: [{ item: "Ergonomic office chair", unit: "nos", quantity: 12, price: 8_900 }],
    quotes: [{ vendor: "Comfort Seating Co.", total: 1_24_600, days: 10, terms: "50% advance", validFor: 10 }],
  },
  {
    id: "sample-1", number: "PR-SAMPLE-0001", title: "Printer toner for the accounts team", team: "Accounts", by: "Suresh Iyer",
    email: "suresh@example.in", needIn: -8, status: "received", submittedAgo: 16,
    decided: { ago: 15, by: "Priya Menon", po: "PO-SAMPLE-0001" }, receivedAgo: 11,
    reason: "Month-end printing.",
    items: [{ item: "Toner cartridge", detail: "Model 88A", unit: "nos", quantity: 6, price: 2_150 }],
    quotes: [{ vendor: "Office Point Supplies", total: 12_690, days: 2, terms: "Pay on delivery", validFor: 5, chosen: true }],
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

/** The form of each sample, with dates that count from `today`. Its lines have no record id. */
export function sampleForms(today: string): RequestForm[] {
  return SAMPLES.map((s) => {
    const chosen = s.quotes.find((q) => q.chosen);
    return {
      id: s.id, number: s.number, title: s.title, team: s.team, requestedBy: s.by, requesterEmail: s.email,
      neededBy: addDays(today, s.needIn), reason: s.reason, status: s.status,
      submittedOn: s.submittedAgo === undefined ? "" : addDays(today, -s.submittedAgo),
      vendor: s.decided?.po && chosen ? chosen.vendor : "",
      amount: s.decided?.po && chosen ? chosen.total * 100 : 0,
      poNumber: s.decided?.po ?? "",
      decidedBy: s.decided?.by ?? "",
      decidedOn: s.decided ? addDays(today, -s.decided.ago) : "",
      rejectionReason: s.decided?.reason ?? "",
      receivedOn: s.receivedAgo === undefined ? "" : addDays(today, -s.receivedAgo),
      items: s.items.map((i) => ({
        key: newKey(), item: i.item, detail: i.detail ?? "", unit: i.unit ?? "", quantity: String(i.quantity), price: String(i.price),
      })),
      quotes: s.quotes.map((q) => ({
        key: newKey(), vendor: q.vendor, contact: q.contact ?? "", total: String(q.total),
        deliveryDays: q.days === undefined ? "" : String(q.days), terms: q.terms ?? "",
        validUntil: q.validFor === undefined ? "" : addDays(today, q.validFor), note: q.note ?? "", chosen: !!q.chosen,
      })),
    };
  });
}

/** The list rows of the samples, newest first, each marked as a sample. */
export function sampleRows(forms: readonly RequestForm[], today: string): RequestRow[] {
  return forms.map((f) => rowOf(f, today, true));
}
