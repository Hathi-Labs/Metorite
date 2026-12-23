/**
 * The sample parts of the first open. The screen shows them only while the app holds no part of its own, and marks
 * each one "Sample". They live in this file, never in the store. A receipt, a use, a count or an order of a sample
 * changes this page only.
 *
 * They show each state: in stock, low, out, on order and late. The suppliers, the jobs and the colleagues are made up,
 * and each email ends in `example.in`. No sample holds a photo or a file, because a sample has no record to hold one.
 *
 * "Add this part to my list" copies a sample into a new part of the member (`copyOfSample`). It takes no supplier, no
 * cost, no stock and no history, because those are made up.
 *
 * Each day counts from now, so a sample never reads as old.
 */
import { isoDay, isoTime, minus, type MoveKind, type Unit } from "./parts";
import { newKey, newPart, rowOf, viewerEmail, type EditForm, type Move, type PartForm, type PartRow, type Viewer } from "./data";

interface SampleMove {
  kind: MoveKind;
  /** The signed difference of the stock. */
  change: number;
  reason: string;
  /** Days before now. */
  ago: number;
  /** A made-up colleague, or the member who views the page. */
  by: "me" | "asha" | "rohan";
}

interface Sample {
  number: string;
  name: string;
  bin: string;
  supplier: string;
  unit: Unit;
  /** The cost of one unit, in paise. */
  cost: number;
  onHand: number;
  reorderAt: number;
  orderQty: number;
  /** The open order: how many, days since the order, and days to the expected day (below 0 is late). */
  order?: { quantity: number; ago: number; due: number };
  notes?: string;
  /** The newest first. */
  moves: SampleMove[];
}

const PEOPLE = { asha: { name: "Asha Kulkarni", email: "asha@example.in" }, rohan: { name: "Rohan Mehta", email: "rohan@example.in" } };

const SAMPLES: readonly Sample[] = [
  {
    number: "BRG-6204", name: "Ball bearing 6204", bin: "A1-03", supplier: "Kaveri Bearings", unit: "piece", cost: 18500, onHand: 14, reorderAt: 6, orderQty: 20,
    notes: "Fits the pump motor and the small conveyor.",
    moves: [
      { kind: "out", change: -2, reason: "Job 1184, pump motor at Lotus Packaging", ago: 1, by: "me" },
      { kind: "in", change: 10, reason: "Bill KB-771", ago: 6, by: "asha" },
      { kind: "count", change: -1, reason: "Monthly count", ago: 20, by: "rohan" },
    ],
  },
  {
    number: "BLT-A42", name: "V-belt A42", bin: "A2-01", supplier: "Kaveri Bearings", unit: "piece", cost: 24000, onHand: 3, reorderAt: 5, orderQty: 10,
    moves: [
      { kind: "out", change: -1, reason: "Job 1179, blower at Sunrise Tiles", ago: 2, by: "asha" },
      { kind: "out", change: -2, reason: "Job 1171, blower at Meadow Organics", ago: 9, by: "me" },
    ],
  },
  {
    number: "SEAL-25-40", name: "Oil seal 25 x 40 x 7", bin: "B1-07", supplier: "Deccan Seals", unit: "piece", cost: 6500, onHand: 0, reorderAt: 4, orderQty: 25,
    moves: [
      { kind: "out", change: -3, reason: "Job 1182, gearbox at Harbor Logistics", ago: 3, by: "rohan" },
      { kind: "in", change: 3, reason: "Bill DS-204", ago: 31, by: "asha" },
    ],
  },
  {
    number: "CTR-32A", name: "Contactor 32 A", bin: "C1-02", supplier: "Volt House", unit: "piece", cost: 142000, onHand: 1, reorderAt: 2, orderQty: 4,
    order: { quantity: 4, ago: 2, due: 5 },
    moves: [{ kind: "out", change: -1, reason: "Job 1180, panel at Apex Dental Clinic", ago: 4, by: "me" }],
  },
  {
    number: "FLT-OIL-10", name: "Oil filter 10 micron", bin: "B2-04", supplier: "Deccan Seals", unit: "piece", cost: 52000, onHand: 0, reorderAt: 3, orderQty: 12,
    order: { quantity: 12, ago: 12, due: -4 },
    moves: [{ kind: "out", change: -2, reason: "Job 1175, compressor at Kaveri Agro Foods", ago: 11, by: "rohan" }],
  },
  {
    number: "OIL-VG46", name: "Hydraulic oil VG 46", bin: "D1", supplier: "Volt House", unit: "litre", cost: 21000, onHand: 37.5, reorderAt: 20, orderQty: 50,
    moves: [
      { kind: "out", change: -12.5, reason: "Job 1183, press at Sunrise Tiles", ago: 1, by: "asha" },
      { kind: "in", change: 50, reason: "Bill VH-118", ago: 14, by: "asha" },
    ],
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

const DAY = 86_400_000;

/** The form of each sample, with days that count from `now`. */
export function sampleForms(now: number, me: Viewer | null): PartForm[] {
  const mine = viewerEmail(me);
  return SAMPLES.map((s) => {
    let after = s.onHand;
    const moves: Move[] = s.moves.map((m, i) => {
      const who = m.by === "me" ? { name: me?.name || mine || "You", email: mine } : PEOPLE[m.by];
      const line: Move = {
        key: newKey(), id: ["sample-move", s.number, i].join("-"), position: s.moves.length - i, kind: m.kind, change: m.change, after, reason: m.reason, author: who.name,
        authorEmail: who.email, movedAt: isoTime(now - m.ago * DAY),
      };
      after = minus(after, m.change);
      return line;
    });
    return {
      id: [SAMPLE_PREFIX, s.number].join(""), number: s.number, name: s.name, bin: s.bin, supplier: s.supplier, unit: s.unit, unitCost: s.cost,
      onHand: s.onHand, reorderAt: s.reorderAt, orderQty: s.orderQty,
      orderedQty: s.order?.quantity ?? null, orderedOn: s.order ? isoDay(now - s.order.ago * DAY) : "", expectedOn: s.order ? isoDay(now + s.order.due * DAY) : "",
      moveCount: moves.length, lastMoveAt: moves[0].movedAt, notes: s.notes ?? "", photo: null, files: [],
      addedBy: PEOPLE.asha.name, addedByEmail: PEOPLE.asha.email, moves,
    };
  });
}

/** The list rows of the samples, each marked as a sample. */
export function sampleRows(forms: readonly PartForm[]): PartRow[] {
  return forms.map((f) => rowOf(f, true));
}

/** The boxes of a new part of the member, from a sample. It takes no supplier, no cost, no stock and no history. */
export function copyOfSample(sample: PartForm): EditForm {
  return {
    ...newPart(sample.number), name: sample.name, bin: sample.bin, unit: sample.unit, reorderAt: String(sample.reorderAt ?? ""),
    orderQty: String(sample.orderQty ?? ""),
  };
}
