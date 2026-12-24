/**
 * The sample surveys of the first open. The screen shows them only while the app holds no survey of its own, and marks each
 * one "Sample". They live in this file, never in the store. A change of a sample changes this page only.
 *
 * They show each state: in progress, planned for today, late, with no surveyor, in review, sent back, and accepted with an open
 * problem. The sites, the customers, the phones and the colleagues are made up, and each email ends in `example.in`. No sample
 * holds a photo or a paper, because a sample has no record to hold one.
 *
 * "Plan one like this" copies the checklist and what to find out. It takes no site and no person, because those are made up.
 *
 * Each day counts from today, so a sample never reads as old.
 */
import { CHECKLISTS, addDays, isoDay, isoTime, type Answer, type LineKind, type Status } from "./surveying";
import { newKey, rowOf, viewerEmail, type Check, type Line, type Reading, type SurveyForm, type SurveyRow, type Viewer } from "./data";

type Who = "me" | "rohan" | "meera";
/** An answer of a sample: the answer, its note, and how the problem was solved. */
type Given = readonly [Answer, string?, string?];

interface Sample {
  code: string;
  site: string;
  customer: string;
  address: string;
  contact: string;
  phone: string;
  brief: string;
  surveyor?: Who;
  /** Days from today. */
  day: number;
  status: Status;
  list: string;
  answers?: readonly Given[];
  /** The label, the value, the unit, and the value before a correction. */
  readings?: readonly (readonly [string, number, string, string?])[];
  reason?: string;
  notes?: string;
  /** The steps after "planned", the oldest first. */
  steps?: readonly LineKind[];
}

const PEOPLE = { rohan: { name: "Rohan Mehta", email: "rohan@example.in" }, meera: { name: "Meera Nair", email: "meera@example.in" } };
const OK: Given = ["ok"];

const SAMPLES: readonly Sample[] = [
  {
    code: "S-7K3QD", site: "Roof of plant 2", customer: "Lotus Packaging", address: "Plot 14, MIDC Phase 2\nChakan, Pune 410501", contact: "Farah Shaikh", phone: "+91 98000 10101",
    brief: "Can the roof carry 40 kW of solar panels? Where can the cables go down?", surveyor: "me", day: 0, status: "in progress", list: "solar", notes: "Ask for the gate pass at gate 2.",
    answers: [["ok", "Metal sheet, 6 years old"], OK, ["problem", "A tree on the south side gives shade after 3 in the afternoon."], OK],
    readings: [["Length of the roof", 42.5, "m"], ["Width of the roof", 18.2, "m", "17.8 m"]], steps: ["started"],
  },
  {
    code: "S-9M2RX", site: "Showroom on FC Road", customer: "Sunrise Tiles", address: "Shop 3, FC Road\nPune 411005", contact: "Imran Pathan", phone: "+91 98000 10102",
    brief: "Is the shop ready for the new display racks?", surveyor: "me", day: 0, status: "planned", list: "fitout",
  },
  {
    code: "S-4H8TB", site: "Tower at Hinjawadi", customer: "Bluebird Networks", address: "Survey 122, Hinjawadi Phase 3\nPune 411057", contact: "Joseph D'Souza", phone: "+91 98000 10103",
    brief: "Is there space for one more antenna at 30 metres?", surveyor: "rohan", day: -2, status: "planned", list: "telecom",
  },
  {
    code: "S-6P5WN", site: "Warehouse 6", customer: "Harbor Logistics", address: "Bhosari, Pune 411026", contact: "Anita Desai", phone: "+91 98000 10104",
    brief: "Can a 20 tonne truck turn in the yard?", day: 2, status: "planned", list: "general",
  },
  {
    code: "S-3T9KC", site: "Cold store at Hadapsar", customer: "Kaveri Agro Foods", address: "Hadapsar Industrial Estate\nPune 411013", contact: "Suresh Gowda", phone: "+91 98000 10105",
    brief: "Is the floor strong and dry enough for the new racks?", surveyor: "rohan", day: -1, status: "in review", list: "general",
    answers: [OK, OK, OK, OK, ["problem", "The floor is wet near the door. Water comes from the drain."], OK, OK, ["not applicable"], ["ok", "7 in the morning to 9 in the evening"]],
    readings: [["Free height under the beam", 5.4, "m"], ["Slope of the floor", 1.5, "%"]], steps: ["started", "finished"],
  },
  {
    code: "S-8H4NE", site: "Clinic on the first floor", customer: "Apex Dental Clinic", address: "Baner Road, Pune 411045", contact: "Neha Joshi", phone: "+91 98000 10106",
    brief: "Where can the new compressor stand?", surveyor: "me", day: -1, status: "sent back", list: "fitout", reason: "Measure the balcony too, and check the load of the main board.",
    answers: [OK, OK, OK, OK, ["ok", "Three phase, 15 kW"], OK, OK, OK, OK], readings: [["Width of the lift door", 0.9, "m"]], steps: ["started", "finished", "sent back"],
  },
  {
    code: "S-5B7VG", site: "School block B", customer: "Meadow Public School", address: "Kothrud, Pune 411038", contact: "Priya Kulkarni", phone: "+91 98000 10107",
    brief: "Can block B carry solar panels?", surveyor: "meera", day: -6, status: "accepted", list: "solar",
    answers: [OK, OK, OK, ["problem", "The ladder is broken.", "A new ladder is fixed to the wall."], OK, OK, OK, ["problem", "No spare breaker in the main board."], OK, OK],
    readings: [["Free area", 210, "sq m"], ["Earth resistance", 3.2, "ohm"]], steps: ["started", "finished", "accepted"],
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

const HOUR = 3_600_000;
const AFTER: Partial<Record<LineKind, Status>> = { started: "in progress", finished: "in review", "sent back": "sent back", accepted: "accepted" };

/** The form of each sample, with days that count from `now`. */
export function sampleForms(now: number, me: Viewer | null): SurveyForm[] {
  const mine = viewerEmail(me);
  const today = isoDay(now);
  const who = (w: Who) => (w === "me" ? { name: me?.name || mine || "You", email: mine } : PEOPLE[w]);
  return SAMPLES.map((s) => {
    const id = `${SAMPLE_PREFIX}${s.code}`;
    const surveyor = s.surveyor ? who(s.surveyor) : { name: "", email: "" };
    const day = addDays(today, s.day);
    const kinds: readonly LineKind[] = ["planned", ...(s.steps ?? [])];
    // Each step comes some hours after the one before it, and the last one an hour ago.
    const at = (i: number) => isoTime(now - (s.status === "accepted" ? 60 : 1) * HOUR - (kinds.length - 1 - i) * 3 * HOUR);
    const lines: Line[] = kinds.map((kind, i) => {
      const by = kind === "started" || kind === "finished" ? surveyor : PEOPLE.meera;
      return {
        key: newKey(), id: `sample-line-${s.code}-${i}`, position: i + 1, kind, status: AFTER[kind] ?? "planned", day: kind === "planned" ? day : "", dayBefore: "",
        surveyorName: kind === "planned" ? surveyor.name : "", note: kind === "sent back" ? s.reason ?? "" : "", before: "", author: by.name, authorEmail: by.email, savedAt: at(i),
      };
    }).reverse();
    const worked = at(Math.min(1, kinds.length - 1));
    const checks: Check[] = CHECKLISTS.find((c) => c.id === s.list)!.items.map((label, i) => {
      const [answer = "", note = "", solvedNote = ""] = s.answers?.[i] ?? [];
      return { id: `${id}-item-${i}`, position: i + 1, label, answer, note, by: answer ? surveyor.name : "", byEmail: answer ? surveyor.email : "", at: answer ? worked : "", solvedNote,
        solvedBy: solvedNote ? PEOPLE.meera.name : "", solvedAt: solvedNote ? at(kinds.length - 1) : "" };
    });
    const readings: Reading[] = (s.readings ?? []).map(([label, value, unit, was = ""], i) => ({
      id: `${id}-size-${i}`, position: i + 1, label, value, unit, by: surveyor.name, byEmail: surveyor.email, at: worked, was, fixedBy: was ? surveyor.name : "", fixedAt: was ? worked : "" }));
    const form: SurveyForm = {
      id, code: s.code, site: s.site, address: s.address, customer: s.customer, contact: s.contact, phone: s.phone, surveyor: surveyor.email, surveyorName: surveyor.name, day, status: s.status,
      reason: s.reason ?? "", startedAt: lines.find((l) => l.kind === "started")?.savedAt ?? "", finishedAt: lines.find((l) => l.kind === "finished")?.savedAt ?? "",
      reviewedAt: s.status === "accepted" ? lines[0].savedAt : "", reviewedBy: s.status === "accepted" ? PEOPLE.meera.name : "", lineCount: lines.length, lastLineAt: lines[0].savedAt,
      items: 0, openItems: 0, openProblems: 0, brief: s.brief, notes: s.notes ?? "", files: [], addedBy: PEOPLE.meera.name, addedByEmail: PEOPLE.meera.email, checks, readings, photos: [],
      last: { checks: checks.length, readings: readings.length, photos: 0 }, lines,
    };
    const { items, openItems, openProblems } = rowOf(form);
    return { ...form, items, openItems, openProblems };
  });
}

/** The list rows of the samples, each marked as a sample. */
export function sampleRows(forms: readonly SurveyForm[]): SurveyRow[] {
  return forms.map((f) => rowOf(f, true));
}
