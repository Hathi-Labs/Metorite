/**
 * The sample shipments of the first open. The screen shows them only while the app holds no shipment of its own, and marks
 * each one "Sample". They live in this file, never in the store. A change of a sample changes this page only.
 *
 * They show each state: on its way, due today, late, with a problem, at customs, and delivered. The customers, the carriers,
 * the places and the colleagues are made up, and each email ends in `example.in`. No sample holds a file, because a sample
 * has no record to hold one.
 *
 * "Book one like this" copies a sample into a new shipment of the member (`copyOfSample`). It takes no reference, no
 * customer, no carrier, no tracking number and no due date, because those are made up or belong to one shipment.
 *
 * Each day counts from now, so a sample never reads as old.
 */
import { isoDay, isoTime, type EventKind, type Stage } from "./shipping";
import { newKey, newShipment, rowOf, viewerEmail, type EditForm, type Line, type ShipForm, type ShipRow, type Viewer } from "./data";

interface SampleLine {
  kind: EventKind;
  stage: Stage;
  /** Hours before now. */
  ago: number;
  /** A made-up colleague, or the member who views the page. */
  by: "me" | "asha" | "rohan";
  place?: string;
  note?: string;
  receiver?: string;
  /** Days from today to the new delivery day of an update, and to the one before it. */
  due?: number;
  dueBefore?: number;
}

interface Sample {
  reference: string;
  customer: string;
  carrier: string;
  tracking: string;
  origin: string;
  destination: string;
  packages: number;
  weight: number | null;
  /** Days from today to the due day. Below 0 is past. */
  due: number;
  problem?: string;
  notes?: string;
  /** The newest first. The first one gives the stage. */
  lines: SampleLine[];
}

const PEOPLE = { asha: { name: "Asha Kulkarni", email: "asha@example.in" }, rohan: { name: "Rohan Mehta", email: "rohan@example.in" } };

const SAMPLES: readonly Sample[] = [
  {
    reference: "SO-2041", customer: "Lotus Packaging", carrier: "Bluewing Cargo", tracking: "BWC778120", origin: "Pune", destination: "Nagpur", packages: 3, weight: 42.5, due: -2,
    lines: [
      { kind: "moved", stage: "in transit", ago: 70, by: "asha", place: "Aurangabad hub", note: "Loaded on the night truck" },
      { kind: "moved", stage: "picked up", ago: 92, by: "rohan", place: "Pune" },
      { kind: "booked", stage: "booked", ago: 98, by: "me" },
    ],
  },
  {
    reference: "SO-2044", customer: "Sunrise Tiles", carrier: "Deccan Roadlines", tracking: "DR-55091", origin: "Morbi", destination: "Pune", packages: 24, weight: 960, due: 1,
    problem: "Two boxes are broken. The driver sent photos.", notes: "Unload at gate 2.",
    lines: [
      { kind: "problem", stage: "in transit", ago: 5, by: "rohan", note: "Two boxes are broken. The driver sent photos." },
      { kind: "updated", stage: "in transit", ago: 8, by: "asha", place: "Vapi", due: 1, dueBefore: 0, note: "The road is closed for a day" },
      { kind: "moved", stage: "in transit", ago: 26, by: "asha", place: "Valsad" },
      { kind: "moved", stage: "picked up", ago: 47, by: "asha", place: "Morbi" },
      { kind: "booked", stage: "booked", ago: 52, by: "asha" },
    ],
  },
  {
    reference: "SO-2046", customer: "Apex Dental Clinic", carrier: "Bluewing Cargo", tracking: "BWC778342", origin: "Pune", destination: "Mumbai", packages: 1, weight: 3.2, due: 0,
    lines: [
      { kind: "moved", stage: "out for delivery", ago: 2, by: "me", place: "Mumbai, Andheri hub" },
      { kind: "moved", stage: "in transit", ago: 15, by: "rohan", place: "Lonavala" },
      { kind: "moved", stage: "picked up", ago: 21, by: "rohan", place: "Pune" },
      { kind: "booked", stage: "booked", ago: 28, by: "asha" },
    ],
  },
  {
    reference: "EXP-118", customer: "Meadow Organics", carrier: "Seaway Freight", tracking: "SWF-90417", origin: "Pune", destination: "Dubai", packages: 40, weight: 1250, due: 5,
    notes: "The customs papers are with the agent.",
    lines: [
      { kind: "moved", stage: "customs", ago: 20, by: "asha", place: "Nhava Sheva port" },
      { kind: "moved", stage: "in transit", ago: 44, by: "asha", place: "Panvel" },
      { kind: "moved", stage: "picked up", ago: 68, by: "me", place: "Pune" },
      { kind: "booked", stage: "booked", ago: 76, by: "me" },
    ],
  },
  {
    reference: "SO-2049", customer: "Kaveri Agro Foods", carrier: "Deccan Roadlines", tracking: "", origin: "Pune", destination: "Hubballi", packages: 6, weight: 118, due: 3,
    lines: [{ kind: "booked", stage: "booked", ago: 3, by: "me" }],
  },
  {
    reference: "SO-2032", customer: "Harbor Logistics", carrier: "Bluewing Cargo", tracking: "BWC776904", origin: "Pune", destination: "Surat", packages: 2, weight: 18, due: -1,
    lines: [
      { kind: "delivered", stage: "delivered", ago: 27, by: "rohan", receiver: "Farah Shaikh", note: "Left at the front desk" },
      { kind: "moved", stage: "out for delivery", ago: 33, by: "rohan", place: "Surat hub" },
      { kind: "moved", stage: "in transit", ago: 57, by: "asha", place: "Nashik" },
      { kind: "moved", stage: "picked up", ago: 70, by: "asha", place: "Pune" },
      { kind: "booked", stage: "booked", ago: 75, by: "asha" },
    ],
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

const HOUR = 3_600_000;

/** The form of each sample, with days that count from `now`. */
export function sampleForms(now: number, me: Viewer | null): ShipForm[] {
  const mine = viewerEmail(me);
  const dayOf = (days?: number) => (days === undefined ? "" : isoDay(now + days * 24 * HOUR));
  return SAMPLES.map((s) => {
    const lines: Line[] = s.lines.map((l, i) => {
      const who = l.by === "me" ? { name: me?.name || mine || "You", email: mine } : PEOPLE[l.by];
      const at = isoTime(now - l.ago * HOUR);
      return {
        key: newKey(), id: ["sample-line", s.reference, i].join("-"), position: s.lines.length - i, kind: l.kind, stage: l.stage, happenedAt: at, place: l.place ?? "",
        due: dayOf(l.due), dueBefore: dayOf(l.dueBefore),
        receiver: l.receiver ?? "", note: l.note ?? "", author: who.name, authorEmail: who.email, savedAt: at,
      };
    });
    const done = lines.find((l) => l.kind === "delivered");
    const first = lines[lines.length - 1];
    return {
      id: [SAMPLE_PREFIX, s.reference].join(""), reference: s.reference, customer: s.customer, carrier: s.carrier, tracking: s.tracking, origin: s.origin,
      destination: s.destination, packages: s.packages, weight: s.weight, due: dayOf(s.due), stage: lines[0].stage,
      lastPlace: lines.find((l) => l.place)?.place ?? "", problem: s.problem ?? "", problemAt: s.problem ? lines[0].happenedAt : "",
      receiver: done?.receiver ?? "", deliveredAt: done?.happenedAt ?? "", eventCount: lines.length, lastEventAt: lines[0].savedAt, notes: s.notes ?? "",
      proof: [], earlierProof: [], files: [], addedBy: first.author, addedByEmail: first.authorEmail, lines,
    };
  });
}

/** The list rows of the samples, each marked as a sample. */
export function sampleRows(forms: readonly ShipForm[]): ShipRow[] {
  return forms.map((f) => rowOf(f, true));
}

/** The boxes of a new shipment of the member, from a sample: the route, the packages and the weight. */
export function copyOfSample(sample: ShipForm): EditForm {
  return {
    ...newShipment(), origin: sample.origin, destination: sample.destination, packages: String(sample.packages ?? 1), weight: sample.weight === null ? "" : String(sample.weight),
  };
}
