/**
 * The sample visits of the first open. The screen shows them only while the app holds no visit of its own, and marks each
 * one "Sample". They live in this file, never in the store. A change of a sample changes this page only.
 *
 * They show each state: next, on the way, late, with no engineer, missed, done with follow-up work, and planned for the
 * week. The customers, the sites, the phones and the colleagues are made up, and each email ends in `example.in`. No sample
 * holds a photo, because a sample has no record to hold one.
 *
 * "Plan one like this" copies the work and the length of a sample. It takes no customer, no site, no contact and no
 * engineer, because those are made up.
 *
 * Each day counts from today, and each hour of today stays inside today, so a sample never reads as old.
 */
import { addDays, isoDay, isoTime, startOfDay, type LineKind, type Status } from "./visiting";
import { newKey, newVisit, rowOf, viewerEmail, type EditForm, type Line, type Viewer, type VisitForm, type VisitRow } from "./data";

type Who = "me" | "rohan" | "meera";

interface Sample {
  code: string;
  customer: string;
  address: string;
  contact: string;
  phone: string;
  job: string;
  engineer?: Who;
  /** Days from today, with the hour of the start. Or `ago`, in hours from now, for a visit of today. */
  day?: number;
  hour?: number;
  ago?: number;
  minutes: number;
  status: Status;
  why?: string;
  workDone?: string;
  partsUsed?: string;
  followUp?: string;
  acceptedBy?: string;
  notes?: string;
  /** The steps after "planned", the oldest first. */
  steps?: LineKind[];
}

const PEOPLE = { rohan: { name: "Rohan Mehta", email: "rohan@example.in" }, meera: { name: "Meera Nair", email: "meera@example.in" } };

const SAMPLES: readonly Sample[] = [
  {
    code: "V-7K3QD", customer: "Lotus Packaging", address: "Plot 14, MIDC Phase 2\nChakan, Pune 410501", contact: "Farah Shaikh", phone: "+91 98000 10101",
    job: "The sealing machine stops after ten minutes. Check the heater and the belt.", engineer: "me", ago: 0.4, minutes: 90, status: "on the way", notes: "Ask for the gate pass at gate 2.", steps: ["on the way"],
  },
  {
    code: "V-4M8XA", customer: "Sunrise Tiles", address: "Survey 88, Talegaon Road\nPune 410507", contact: "Imran Patel", phone: "+91 98000 10102",
    job: "Yearly service of the compressor.", engineer: "me", ago: -3, minutes: 60, status: "planned",
  },
  {
    code: "V-9P2HT", customer: "Apex Dental Clinic", address: "2nd floor, Karve Road\nPune 411004", contact: "Dr. Nisha Rao", phone: "+91 98000 10103",
    job: "Install the new water filter.", engineer: "rohan", ago: 3, minutes: 60, status: "planned",
  },
  {
    code: "V-6R5WB", customer: "Meadow Organics", address: "Gat 210, Shirwal\nSatara 412801", contact: "Kiran Jadhav", phone: "+91 98000 10104",
    job: "The cold room does not hold 4 degrees.", day: 1, hour: 11, minutes: 120, status: "planned",
  },
  {
    code: "V-3T9KC", customer: "Kaveri Agro Foods", address: "Hadapsar Industrial Estate\nPune 411013", contact: "Suresh Gowda", phone: "+91 98000 10105",
    job: "Replace the fan of the dryer.", engineer: "meera", day: -1, hour: 15, minutes: 60, status: "missed", why: "Nobody was at the site.", steps: ["on the way", "missed"],
  },
  {
    code: "V-8H4NE", customer: "Harbor Logistics", address: "Warehouse 6, Bhosari\nPune 411026", contact: "Anita Desai", phone: "+91 98000 10106",
    job: "The dock door does not close.", engineer: "me", day: -1, hour: 10, minutes: 90, status: "done", workDone: "Cleaned the rail and set the lower sensor again. The door closes now.",
    partsUsed: "1 door sensor", followUp: "Replace the worn rail on the left side. It takes two hours.", acceptedBy: "Anita Desai", steps: ["on the way", "on site", "done"],
  },
  {
    code: "V-5B7VG", customer: "Bluebird Hotels", address: "FC Road, Shivajinagar\nPune 411005", contact: "Joseph D'Souza", phone: "+91 98000 10107",
    job: "Yearly service of the two lifts.", engineer: "meera", day: 1, hour: 10, minutes: 180, status: "planned",
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

const HOUR = 3_600_000;
const QUARTER = 15 * 60_000;

/** A time of today that is `ago` hours before now, kept inside the day and on a quarter of an hour. */
function ofToday(now: number, ago: number): number {
  const day = isoDay(now);
  const first = startOfDay(day);
  const last = startOfDay(addDays(day, 1)) - 2 * QUARTER;
  return Math.floor(Math.min(Math.max(now - ago * HOUR, first), last) / QUARTER) * QUARTER;
}

/** The form of each sample, with days that count from `now`. */
export function sampleForms(now: number, me: Viewer | null): VisitForm[] {
  const mine = viewerEmail(me);
  const who = (w: Who) => (w === "me" ? { name: me?.name || mine || "You", email: mine } : PEOPLE[w]);
  return SAMPLES.map((s) => {
    const start = s.day === undefined ? ofToday(now, s.ago ?? 0) : startOfDay(addDays(isoDay(now), s.day)) + (s.hour ?? 9) * HOUR;
    const engineer = s.engineer ? who(s.engineer) : { name: "", email: "" };
    const kinds: LineKind[] = ["planned", ...(s.steps ?? [])];
    const lines: Line[] = kinds.map((kind, i) => {
      const by = kind === "planned" || !s.engineer ? PEOPLE.meera : engineer;
      // The plan is of the day before, and each step comes a little after the start, but never after now.
      const at = isoTime(kind === "planned" ? start - 26 * HOUR : Math.min(now, start - HOUR + (i * HOUR) / 2));
      return {
        key: newKey(), id: ["sample-line", s.code, i].join("-"), position: i + 1, kind, status: (kind === "planned" ? "planned" : kind) as Status, startsAt: kind === "planned" ? isoTime(start) : "", startsBefore: "",
        engineerName: "", note: kind === "missed" ? s.why ?? "" : "", before: "", author: by.name, authorEmail: by.email, savedAt: at,
      };
    }).reverse();
    return {
      id: [SAMPLE_PREFIX, s.code].join(""), code: s.code, customer: s.customer, engineer: engineer.email, engineerName: engineer.name, startsAt: isoTime(start), minutes: s.minutes,
      address: s.address, contact: s.contact, phone: s.phone, job: s.job, status: s.status, why: s.why ?? "", workDone: s.workDone ?? "", partsUsed: s.partsUsed ?? "",
      followUp: s.followUp ?? "", acceptedBy: s.acceptedBy ?? "", arrivedAt: lines.find((l) => l.kind === "on site")?.savedAt ?? "", closedAt: s.status === "done" ? lines[0].savedAt : "", follows: "", lineCount: lines.length,
      lastLineAt: lines[0].savedAt, notes: s.notes ?? "", photos: [], addedBy: PEOPLE.meera.name, addedByEmail: PEOPLE.meera.email, lines,
    };
  });
}

/** The list rows of the samples, each marked as a sample. */
export function sampleRows(forms: readonly VisitForm[]): VisitRow[] {
  return forms.map((f) => rowOf(f, true));
}

/** The boxes of a new visit of the member, from a sample: the work and the length. */
export function copyOfSample(sample: VisitForm, now: number): EditForm {
  return newVisit(now, { job: sample.job, minutes: sample.minutes });
}
