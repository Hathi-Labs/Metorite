/**
 * The sample tickets of the first open. The screen shows them only while the app holds no ticket of its own, and
 * marks each one "Sample". They live in this file, never in the store. A reply, a note, or a change of the owner,
 * the priority or the status of a sample changes this page only.
 *
 * Three samples are owned by the member who views the page, so Mine shows how a ticket moves. The others are
 * owned by made-up colleagues, or by nobody. The customers and the colleagues are made up, and each email ends in
 * `example.in`. No sample holds a file, because a sample has no record to hold one.
 *
 * "Save as a new ticket" copies the subject, the channel and the priority of a sample into a new ticket of the
 * member. It never copies a customer, a contact, a person, a reply or the words of a customer (`copyOfSample`).
 *
 * Each time counts from now, so a sample never reads as old.
 */
import { isoTime, type Channel, type Priority, type ReplyKind, type TicketStatus } from "./desk";
import { newKey, newTicket, rowOf, viewerEmail, type TicketForm, type TicketRow, type Viewer } from "./data";

/** A colleague of the samples. `me` is the member who views the page. */
type Who = "me" | { name: string; email: string };

interface SampleReply {
  kind: ReplyKind;
  /** Hours before now. */
  ago: number;
  by: Who;
  body: string;
}

interface Sample {
  n: number;
  subject: string;
  customer: string;
  contact: string;
  channel: Channel;
  priority: Priority;
  owner: Who | null;
  status: TicketStatus;
  /** Hours from now: below 0 is past. Null for no due time. */
  dueIn: number | null;
  /** Hours before now. */
  openedAgo: number;
  solvedAgo?: number;
  description: string;
  replies: SampleReply[];
}

const ASHA = { name: "Asha Kulkarni", email: "asha@example.in" };
const ROHAN = { name: "Rohan Mehta", email: "rohan@example.in" };

const SAMPLES: readonly Sample[] = [
  {
    n: 8, subject: "Invoice shows the wrong GST number", customer: "Kaveri Agro Foods", contact: "accounts@kaveri.example.in",
    channel: "mail", priority: "urgent", owner: "me", status: "open", dueIn: -3, openedAgo: 20,
    description: "Our GST number on invoice INV-2291 is wrong. Our auditor needs the right invoice by Friday.",
    replies: [
      { kind: "reply", ago: 18, by: "me", body: "Thank you. We see the old number on the invoice. We will send a corrected invoice today." },
      { kind: "note", ago: 17, by: ASHA, body: "Finance changed the GST master last week. Check the other invoices of this customer too." },
    ],
  },
  {
    n: 7, subject: "Cannot sign in to the order portal", customer: "Lotus Packaging", contact: "ravi@lotus.example.in",
    channel: "whatsapp", priority: "high", owner: "me", status: "waiting", dueIn: 5, openedAgo: 6,
    description: "The sign-in page says that the account is locked. We did not lock it.",
    replies: [{ kind: "reply", ago: 4, by: "me", body: "Please send a screenshot of the message that you see after the sign-in." }],
  },
  {
    n: 6, subject: "Delivery came with two cartons short", customer: "Apex Dental Clinic", contact: "store@apexdental.example.in",
    channel: "phone", priority: "high", owner: null, status: "new", dueIn: -1, openedAgo: 9,
    description: "The order of 12 cartons came with 10. The driver signed for 12.", replies: [],
  },
  {
    n: 5, subject: "Change the delivery address of order 4471", customer: "Sunrise Tiles", contact: "purchase@sunrise.example.in",
    channel: "mail", priority: "normal", owner: ASHA, status: "open", dueIn: 20, openedAgo: 3,
    description: "Please deliver order 4471 to our new store in Hubli, not to the head office.",
    replies: [{ kind: "note", ago: 2, by: ASHA, body: "Asked dispatch if the truck left. Waiting for their answer." }],
  },
  {
    n: 4, subject: "Price list for next quarter", customer: "Meadow Organics", contact: "buyer@meadow.example.in",
    channel: "web", priority: "low", owner: "me", status: "new", dueIn: 46, openedAgo: 1,
    description: "Please send the price list that starts in January.", replies: [],
  },
  {
    n: 3, subject: "Refund for the cancelled order", customer: "Harbor Logistics", contact: "ops@harbor.example.in",
    channel: "mail", priority: "normal", owner: ROHAN, status: "waiting", dueIn: -26, openedAgo: 70,
    description: "We cancelled order 4402 on the same day. The refund is not in our account yet.",
    replies: [
      { kind: "reply", ago: 60, by: ROHAN, body: "The refund went out on Monday. Please check with your bank, and send the statement if it is not there." },
    ],
  },
  {
    n: 2, subject: "Training for the new store staff", customer: "Sunrise Tiles", contact: "hr@sunrise.example.in",
    channel: "phone", priority: "normal", owner: ASHA, status: "solved", dueIn: -48, openedAgo: 120, solvedAgo: 50,
    description: "Five new people join the Hubli store next week.",
    replies: [
      { kind: "reply", ago: 100, by: ASHA, body: "We can train them on Tuesday at 11. The session takes two hours." },
      { kind: "customer", ago: 80, by: ASHA, body: "Tuesday at 11 suits us. Thank you." },
    ],
  },
  {
    n: 1, subject: "Wrong colour of tiles in the last order", customer: "Kaveri Agro Foods", contact: "admin@kaveri.example.in",
    channel: "mail", priority: "high", owner: ROHAN, status: "solved", dueIn: -100, openedAgo: 200, solvedAgo: 140,
    description: "We ordered grey tiles and got beige ones.",
    replies: [{ kind: "reply", ago: 150, by: ROHAN, body: "The grey tiles go out today, and the driver takes the beige ones back." }],
  },
];

/** The sample `id`s start with this, so no code mistakes one for a record. */
export const SAMPLE_PREFIX = "sample-";

export function isSampleId(id: string | undefined): boolean {
  return !!id && id.startsWith(SAMPLE_PREFIX);
}

const HOUR = 3_600_000;

/** The form of each sample, with times that count from `now`. A sample of `me` takes the name and email of the viewer. */
export function sampleForms(now: number, me: Viewer | null): TicketForm[] {
  const mine = viewerEmail(me);
  const person = (who: Who) => (who === "me" ? { name: me?.name || mine || "You", email: mine } : who);
  const at = (hoursAgo: number) => isoTime(now - hoursAgo * HOUR);
  return SAMPLES.map((s) => {
    const owner = s.owner ? person(s.owner) : null;
    const replies = s.replies.map((r, i) => ({
      key: newKey(), id: `sample-reply-${s.n}-${i + 1}`, kind: r.kind, body: r.body,
      author: person(r.by).name, authorEmail: person(r.by).email, writtenAt: at(r.ago), position: i + 1,
    }));
    return {
      id: `${SAMPLE_PREFIX}${s.n}`, number: `TKT-SAMPLE-000${s.n}`, subject: s.subject, customer: s.customer, contactEmail: s.contact,
      channel: s.channel, priority: s.priority, owner: owner?.email ?? "", ownerName: owner?.email ? owner.name : "",
      due: s.dueIn === null ? "" : isoTime(now + s.dueIn * HOUR), status: s.status, description: s.description,
      openedBy: ASHA.name, openedByEmail: ASHA.email, openedAt: at(s.openedAgo), solvedAt: s.solvedAgo === undefined ? "" : at(s.solvedAgo),
      storedReplyCount: replies.length, lastReplyAt: replies.length ? replies[replies.length - 1].writtenAt : "",
      replies, files: [],
    };
  });
}

/** The list rows of the samples, each marked as a sample. */
export function sampleRows(forms: readonly TicketForm[]): TicketRow[] {
  return forms.map((f) => rowOf(f, true));
}

/**
 * A new ticket of the member from a sample: the next real number, owned by the member, with the subject, the
 * channel and the priority of the sample. It takes no customer, no contact, no person, no reply and no words of a
 * customer, because those are made up. So the member types the real customer before the save.
 */
export function copyOfSample(sample: TicketForm, existing: readonly string[], now: number, me: Viewer | null): TicketForm {
  return { ...newTicket(existing, now, me), subject: sample.subject, channel: sample.channel, priority: sample.priority };
}
