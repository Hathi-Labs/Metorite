/**
 * The sample openings and candidates of the first open. The screen shows them only while the app holds no opening and
 * no candidate, and marks each one "Sample". They live in this file, never in the store. A step, a note, an offer or a
 * rejection of a sample changes this page only.
 *
 * Each person and each email is made up, and each email ends in `example.in`. No sample holds a phone number or a file.
 * "Copy to a new opening" takes the title, the team and the seats of a sample opening. No candidate is ever copied.
 *
 * Each time counts from now, so a sample never reads as old.
 */
import { isoDay, isoTime, type OpeningStatus, type Recommendation, type Source, type Stage } from "./hiring";
import { newKey, newOpening, viewerEmail, type CandidateForm, type Note, type OpeningForm, type Viewer } from "./data";

const DAY = 24 * 3_600_000;

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

interface SampleOpening { n: number; title: string; team: string; location: string; status: OpeningStatus; seats: number; dueIn: number }

const OPENINGS: readonly SampleOpening[] = [
  { n: 1, title: "Sales executive", team: "Sales", location: "Pune", status: "open", seats: 2, dueIn: 21 },
  { n: 2, title: "Accounts assistant", team: "Finance", location: "Bengaluru", status: "open", seats: 1, dueIn: 9 },
  { n: 3, title: "Warehouse supervisor", team: "Operations", location: "Hubli", status: "on hold", seats: 1, dueIn: 45 },
];

interface SampleNote { ago: number; by: string; score: number; say: Recommendation; body: string }
interface Sample {
  n: number;
  name: string;
  opening: number;
  source: Source;
  /** `me` is the member who views the page. */
  owner: "me" | "asha" | null;
  stage: Stage;
  /** Days in the stage. */
  days: number;
  notes?: SampleNote[];
  offer?: { rupees: number; joinsIn: number };
  reason?: string;
}

const ASHA = { name: "Asha Kulkarni", email: "asha@example.in" };

const SAMPLES: readonly Sample[] = [
  { n: 1, name: "Neha Joshi", opening: 1, source: "job board", owner: "me", stage: "applied", days: 8 },
  { n: 2, name: "Farhan Ali", opening: 2, source: "website", owner: null, stage: "applied", days: 1 },
  { n: 3, name: "Kiran Patil", opening: 1, source: "referral", owner: "asha", stage: "screen", days: 2 },
  {
    n: 4, name: "Divya Nair", opening: 1, source: "referral", owner: "me", stage: "interview", days: 4,
    notes: [
      { ago: 3, by: "Asha Kulkarni", score: 4, say: "yes", body: "Knows the dealer market in Pune. Ask about targets in the next round." },
      { ago: 1, by: "Rohan Mehta", score: 5, say: "strong yes", body: "Handled a hard price question well. Can start after a notice of 30 days." },
    ],
  },
  {
    n: 5, name: "Suresh Rao", opening: 3, source: "agency", owner: "asha", stage: "interview", days: 14,
    notes: [{ ago: 12, by: "Rohan Mehta", score: 3, say: "no", body: "Good with stock counts. Has not led a team before." }],
  },
  {
    n: 6, name: "Pooja Shetty", opening: 2, source: "job board", owner: "me", stage: "offer", days: 2,
    notes: [{ ago: 6, by: "Asha Kulkarni", score: 4, say: "yes", body: "Quick and exact with the bank entries of the test." }],
    offer: { rupees: 420_000, joinsIn: 20 },
  },
  {
    n: 7, name: "Arjun Desai", opening: 1, source: "website", owner: "asha", stage: "hired", days: 5,
    notes: [{ ago: 20, by: "Rohan Mehta", score: 5, say: "strong yes", body: "Sold the same kind of product for four years." }],
    offer: { rupees: 560_000, joinsIn: 10 },
  },
  {
    n: 8, name: "Manoj Kumar", opening: 1, source: "walk-in", owner: "me", stage: "rejected", days: 3,
    notes: [{ ago: 4, by: "Asha Kulkarni", score: 2, say: "no", body: "Wants a role with no travel. This one has three days of travel in a week." }],
    reason: "The role needs travel, and the candidate wants none.",
  },
];

export function sampleOpenings(now: number): OpeningForm[] {
  return OPENINGS.map((o) => ({
    id: `${SAMPLE_PREFIX}opening-${o.n}`, title: o.title, team: o.team, location: o.location, status: o.status, seats: String(o.seats),
    targetDate: isoDay(now + o.dueIn * DAY), files: [],
  }));
}

/** The form of each sample candidate. A sample of `me` takes the name and the email of the viewer. */
export function sampleCandidates(now: number, me: Viewer | null): CandidateForm[] {
  const mine = viewerEmail(me);
  const person = (who: Sample["owner"]) => (who === "asha" ? ASHA : who === "me" && mine ? { name: me?.name || mine, email: mine } : { name: "", email: "" });
  return SAMPLES.map((s) => {
    const base = { key: "", interviewer: "", score: null, recommendation: "" as const, amount: null, joiningDate: "", body: "", author: ASHA.name, authorEmail: ASHA.email };
    const joins = s.offer ? isoDay(now + s.offer.joinsIn * DAY) : "";
    const notes: Note[] = (s.notes ?? []).map((n) => ({
      ...base, kind: "interview", day: isoDay(now - n.ago * DAY), interviewer: n.by, score: n.score, recommendation: n.say, body: n.body,
      author: n.by, writtenAt: isoTime(now - n.ago * DAY),
    }));
    const decided = { day: isoDay(now - s.days * DAY), writtenAt: isoTime(now - s.days * DAY) };
    if (s.offer) notes.push({ ...base, ...decided, kind: "offer", amount: s.offer.rupees * 100, joiningDate: joins });
    if (s.reason) notes.push({ ...base, ...decided, kind: "rejection", body: s.reason });
    return {
      id: `${SAMPLE_PREFIX}${s.n}`, name: s.name, email: `${s.name.split(" ")[0].toLowerCase()}@example.in`, phone: "",
      opening: `${SAMPLE_PREFIX}opening-${s.opening}`, source: s.source, owner: person(s.owner).email, ownerName: person(s.owner).name,
      stage: s.stage, stageSince: isoTime(now - s.days * DAY - 3_600_000), joiningDate: joins,
      addedBy: ASHA.name, addedByEmail: ASHA.email, addedAt: isoTime(now - (s.days + 10) * DAY),
      notes: notes.map((n, i) => ({ ...n, key: newKey(), id: `sample-note-${s.n}-${i + 1}` })), files: [],
    };
  });
}

/** A new opening of the member from a sample: the title, the team and the seats. The place and the day are the member's own. */
export function copyOfOpening(sample: OpeningForm): OpeningForm {
  return { ...newOpening(), title: sample.title, team: sample.team, seats: sample.seats };
}
