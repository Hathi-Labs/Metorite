/**
 * The sample quotes of the first open. The screen shows them only while the app holds no quote of its own, and
 * marks each one "Sample". They live in this file, never in the store: no write ever sends them.
 *
 * Each date counts from today, so a sample never reads as old.
 */
import { addDays, type QuoteStatus } from "./quote";
import { formTotals, newKey, type QuoteForm, type QuoteRow } from "./data";

interface SampleLine {
  item: string;
  detail?: string;
  unit?: string;
  quantity: number;
  price: number;
  discount?: number;
}

interface Sample {
  id: string;
  number: string;
  customer: string;
  company: string;
  email: string;
  phone: string;
  address: string;
  /** Days before today. */
  issuedAgo: number;
  status: QuoteStatus;
  discount?: number;
  tax: number;
  lines: SampleLine[];
}

const SAMPLES: readonly Sample[] = [
  {
    id: "sample-3", number: "Q-SAMPLE-0003", customer: "Meera Iyer", company: "Sahyadri Foods", email: "meera@sahyadrifoods.in",
    phone: "+919845067890", address: "Plot 14, MIDC Chakan\nPune 410501, Maharashtra", issuedAgo: 2, status: "sent", tax: 18,
    lines: [
      { item: "Cold room panels", detail: "100 mm PUF, cam-lock", unit: "sq m", quantity: 48, price: 2_850 },
      { item: "Refrigeration unit", detail: "5 HP, R404A", unit: "nos", quantity: 1, price: 1_85_000, discount: 5 },
      { item: "Installation and commissioning", unit: "lot", quantity: 1, price: 45_000 },
    ],
  },
  {
    id: "sample-2", number: "Q-SAMPLE-0002", customer: "Imran Sheikh", company: "Deccan Tools", email: "imran@deccantools.in",
    phone: "+919790011223", address: "21 Anna Salai\nChennai 600002, Tamil Nadu", issuedAgo: 9, status: "accepted", discount: 3, tax: 18,
    lines: [
      { item: "Spindle overhaul", detail: "VMC 850, bearings and seals", unit: "job", quantity: 1, price: 68_000 },
      { item: "Ball screw", detail: "X axis, 32 mm", unit: "nos", quantity: 2, price: 21_500 },
      { item: "Service engineer", unit: "day", quantity: 3, price: 6_500 },
    ],
  },
  {
    id: "sample-1", number: "Q-SAMPLE-0001", customer: "Ravi Kulkarni", company: "Bluebird Logistics", email: "ravi@bluebird.in",
    phone: "+919822012345", address: "48 Linking Road\nMumbai 400050, Maharashtra", issuedAgo: 0, status: "draft", tax: 18,
    lines: [
      { item: "Pallet racking bay", detail: "3 levels, 1,000 kg a level", unit: "bay", quantity: 24, price: 14_200, discount: 8 },
      { item: "Racking installation", unit: "bay", quantity: 24, price: 1_100 },
    ],
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

/** The editor form of a sample. Its lines have no record id. */
export function sampleForm(id: string, today: string): QuoteForm | null {
  const s = SAMPLES.find((x) => x.id === id);
  if (!s) return null;
  const issuedOn = addDays(today, -s.issuedAgo);
  return {
    id: s.id, number: s.number, customer: s.customer, company: s.company, email: s.email, phone: s.phone, address: s.address,
    issuedOn, validUntil: addDays(issuedOn, 30), status: s.status, discount: s.discount ? String(s.discount) : "",
    tax: String(s.tax), terms: "Prices are valid until the date above. Payment is due in 30 days from the invoice.",
    lines: s.lines.map((l) => ({
      key: newKey(), item: l.item, detail: l.detail ?? "", unit: l.unit ?? "", quantity: String(l.quantity),
      price: String(l.price), discount: l.discount ? String(l.discount) : "",
    })),
  };
}

/** The list rows of the samples, newest first, each marked as a sample. */
export function sampleRows(today: string): QuoteRow[] {
  return SAMPLES.map((s) => {
    const form = sampleForm(s.id, today) as QuoteForm;
    return {
      id: s.id, number: s.number, customer: s.customer, company: s.company, email: s.email, issuedOn: form.issuedOn,
      validUntil: form.validUntil, status: s.status, total: formTotals(form).total, sample: true,
    };
  });
}
