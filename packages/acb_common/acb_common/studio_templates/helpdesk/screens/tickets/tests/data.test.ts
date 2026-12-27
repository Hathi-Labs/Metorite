/**
 * The tests of the writes of a support ticket (`../data.ts`): what one save, one change and one reply send, what
 * stops them, whose ticket is whose, and when a read is stale. They import no test library: vitest's `it` and
 * `expect` fit the `TestKit`.
 */
import {
  MAX_FILES, NO_VIEWER, changedSince, createdId, filesOf, filesValue, formProblems, holdsReply, isMine, newTicket, nextPlace, ownSince, ownerChoices,
  ownerPlan, placeTaken, priorityPlan, replyPlan, settleReplies, replyProblem, repliesOf, savePlan, statusAfter, statusPlan, ticketFormOf, ticketRowOf,
  type FileItem, type ReplyForm, type TicketForm,
} from "../data";
import { isoTime } from "../desk";
import { copyOfSample, sampleForms, sampleRows } from "../samples";

/** The two calls of a test runner that these tests use. */
export interface TestKit {
  test(name: string, run: () => void): void;
  expect(value: unknown): { toBe(expected: unknown): void; toEqual(expected: unknown): void };
}

const NOW = Date.parse("2026-12-21T10:00:00Z");
const ASHA = { name: "Asha Kulkarni", email: "asha@example.in" };
const DEV = { name: "Dev Malhotra", email: "dev@example.in" };
const F1 = "file-1";

const file = (id: string | null, name = ""): FileItem => ({ key: ["f", id ?? name].join("-"), id, name, mime: "", size: 0 });
const reply = (n: number, extra: Partial<ReplyForm> = {}): ReplyForm => ({
  key: ["r", n].join("-"), id: ["l", n].join(""), kind: "reply", body: "We sent the invoice.", author: "Asha", authorEmail: ASHA.email,
  writtenAt: "2026-12-20T09:00:00Z", position: n, ...extra,
});
const ticket = (extra: Partial<TicketForm> = {}): TicketForm => ({
  ...newTicket(["TKT-2026-0004"], NOW, ASHA), subject: "Wrong GST number", customer: "Kaveri Agro Foods", ...extra,
});
const saved = (extra: Partial<TicketForm> = {}): TicketForm => ticket({ id: "t1", status: "open", openedAt: "2026-12-20T08:00:00Z", files: [file(F1)], ...extra });
const dataOf = (args: Record<string, unknown>) => args.data as Record<string, unknown>;
const by = (who: { name: string; email: string }) => ({ ...who, now: NOW });

export default function dataTests({ test, expect }: TestKit): void {
  test("a new ticket takes the next number, the member as the owner and as the one who logged it, and a due time", () => {
    const t = newTicket(["TKT-2026-0004"], NOW, ASHA);
    expect([t.number, t.owner, t.ownerName, t.openedBy, t.openedByEmail, t.status, t.channel, t.priority])
      .toEqual(["TKT-2026-0005", "asha@example.in", "Asha Kulkarni", "Asha Kulkarni", "asha@example.in", "new", "mail", "normal"]);
    expect(t.due).toBe("2026-12-22T10:00:00Z");
    // A viewer with no email owns nothing, so the new ticket names no owner.
    expect([newTicket([], NOW, null).owner, newTicket([], NOW, { name: "Asha" }).owner]).toEqual(["", ""]);
  });

  test("a create is one write of the ticket, new, with no empty value", () => {
    const plan = savePlan(ticket({ contactEmail: " Accounts@Kaveri.Example.in " }), NOW);
    expect(plan.action).toBe("object:ticket.create");
    expect(dataOf(plan.args)).toEqual({
      number: "TKT-2026-0005", subject: "Wrong GST number", customer: "Kaveri Agro Foods", contact_email: "accounts@kaveri.example.in",
      channel: "mail", priority: "normal", due: "2026-12-22T10:00:00Z", status: "new", owner: "asha@example.in", owner_name: "Asha Kulkarni",
      opened_by: "Asha Kulkarni", opened_by_email: "asha@example.in", opened_at: isoTime(NOW), reply_count: 0,
    });
  });

  test("an update writes each field of the editor and names the files, but never the status or the owner", () => {
    const plan = savePlan(saved({ subject: " New subject ", due: "", description: "" }), NOW);
    const args = plan.args as { id: string; data: Record<string, unknown> };
    expect([plan.action, args.id]).toEqual(["object:ticket.update", "t1"]);
    expect(args.data).toEqual({
      number: "TKT-2026-0005", subject: "New subject", customer: "Kaveri Agro Foods", contact_email: null, channel: "mail",
      priority: "normal", due: null, description: null, files: [{ id: F1 }],
    });
  });

  test("a change of owner is one write: a member, another member by email, or nobody", () => {
    const t = saved({ owner: "asha@example.in", ownerName: "Asha" });
    expect(ownerPlan(t, ASHA)).toBe(null);
    expect(ownerPlan(t, DEV)?.args).toEqual({ id: "t1", data: { owner: "dev@example.in", owner_name: "Dev Malhotra", files: [{ id: F1 }] } });
    expect(dataOf(ownerPlan(t, { email: " Ravi@Example.IN ", name: "" })?.args ?? {})).toEqual({ owner: "ravi@example.in", owner_name: "ravi@example.in", files: [{ id: F1 }] });
    expect(ownerPlan(t, null)?.args).toEqual({ id: "t1", data: { owner: null, owner_name: null, files: [{ id: F1 }] } });
    expect(ownerPlan(t, { email: "not an email", name: "X" })).toBe(null);
    expect(ownerPlan({ ...t, id: undefined }, DEV)).toBe(null);
  });

  test("a change of priority and of status is one write each, and solved keeps its time", () => {
    const t = saved();
    expect(priorityPlan(t, "normal")).toBe(null);
    expect(priorityPlan(t, "urgent")?.args).toEqual({ id: "t1", data: { priority: "urgent", files: [{ id: F1 }] } });
    expect(statusPlan(t, "open", NOW)).toBe(null);
    expect(statusPlan(t, "solved", NOW)?.args).toEqual({ id: "t1", data: { status: "solved", solved_at: isoTime(NOW), files: [{ id: F1 }] } });
    expect(dataOf(statusPlan({ ...t, status: "solved" }, "open", NOW)?.args ?? {})).toEqual({ status: "open", solved_at: null, files: [{ id: F1 }] });
  });

  test("a reply is one write: the new line, the count, the last time, the files, and the status only when it changes", () => {
    const t = saved({ status: "new", replies: [reply(1)] });
    const plan = replyPlan(t, "reply", "  Sent the corrected invoice.  ", by(DEV), [file("file-2", "screen.png"), file(null, "preview.png")]);
    expect(plan?.action).toBe("object:ticket.update");
    expect(dataOf(plan?.args ?? {})).toEqual({
      replies: [{ data: { kind: "reply", body: "Sent the corrected invoice.", author: "Dev Malhotra", author_email: "dev@example.in", written_at: isoTime(NOW), position: 2, slot: "t1:2" } }],
      reply_count: 2, last_reply_at: isoTime(NOW), files: [{ id: F1 }, { id: "file-2" }], status: "open", solved_at: null,
    });
    // A note changes no status.
    expect("status" in dataOf(replyPlan(t, "note", "Check the master.", by(DEV))?.args ?? {})).toBe(false);
  });

  test("a second try of one reply names the same place, so the store takes one of them", () => {
    // Mutation: name the time and not the place in `slot`.
    const t = saved({ replies: [reply(1)] });
    const slot = (form: TicketForm, now: number) => {
      const data = dataOf(replyPlan(form, "reply", "Done.", { ...DEV, now })?.args ?? {});
      return (data.replies as { data: { slot: string } }[])[0].data.slot;
    };
    expect([slot(t, NOW), slot(t, NOW + 60_000)]).toEqual(["t1:2", "t1:2"]);
    // The place goes past the last one, also when an earlier reply was taken out, and a reply with no place counts.
    expect(slot({ ...t, replies: [reply(1), reply(3)] }, NOW)).toBe("t1:4");
    expect(nextPlace(saved({ replies: [reply(0), reply(0)] }))).toBe(3);
    expect(nextPlace(saved())).toBe(1);
    // The stored count holds the place of a reply that this page cannot read.
    expect(nextPlace(saved({ replies: [reply(1)], storedReplyCount: 4 }))).toBe(5);
    expect([placeTaken("Another entry was added to this ticket at the same time."), placeTaken("You declined the change."), placeTaken(undefined)])
      .toEqual([true, false, false]);
  });

  test("the page knows a lost reply that landed later, and no other entry", () => {
    // Mutation: compare the text only.
    const t = saved({ replies: [reply(1)] });
    const plan = replyPlan(t, "reply", " Done. ", by(DEV), [file("file-2")])!;
    const landed = reply(2, { body: "Done.", author: DEV.name, authorEmail: DEV.email, writtenAt: isoTime(NOW) });
    const holds = (r: ReplyForm) => holdsReply({ ...t, replies: [reply(1), r] }, plan);
    expect([holds(landed), holds({ ...landed, authorEmail: ASHA.email }), holds({ ...landed, writtenAt: "2026-12-21T10:00:01Z" }),
      holds({ ...landed, body: "Done" }), holds({ ...landed, position: 3 }), holdsReply(t, plan), holdsReply(t, priorityPlan(t, "urgent")!)])
      .toEqual([true, false, false, false, false, false, false]);
    // Two tries of one reply differ in their time only, so the page keeps both. Mutation: keep the newest try only.
    const again = replyPlan(t, "reply", "Done.", { ...DEV, now: NOW + 5_000 })!;
    const after = { ...t, replies: [reply(1), landed] };
    expect(settleReplies(t, [plan, again])).toEqual({ landed: false, left: [plan, again] });
    expect([settleReplies(after, [plan, again]), settleReplies(after, [again])]).toEqual([{ landed: true, left: [] }, { landed: false, left: [] }]);
    // A file that the ticket holds already goes once.
    expect(filesValue([file(F1), file("file-2"), file(F1), file(null)])).toEqual([{ id: F1 }, { id: "file-2" }]);
  });

  test("a new entry of the member that the page did not hold is named, and no other one", () => {
    const before = saved({ replies: [reply(1)] });
    const after = (r: ReplyForm) => ({ ...before, replies: [reply(1), r] });
    expect([ownSince(before, after(reply(2)), ASHA.email), ownSince(before, after(reply(2, { authorEmail: DEV.email })), ASHA.email),
      ownSince(before, before, ASHA.email), ownSince(before, after(reply(2, { authorEmail: "" })), "")]).toEqual([true, false, false, false]);
  });

  test("a reply opens a new ticket, a message of the customer opens a waiting or solved one, and a note opens nothing", () => {
    expect([statusAfter("new", "reply"), statusAfter("open", "reply"), statusAfter("waiting", "reply")]).toEqual(["open", "open", "waiting"]);
    expect([statusAfter("waiting", "customer"), statusAfter("solved", "customer"), statusAfter("new", "customer")]).toEqual(["open", "open", "new"]);
    expect([statusAfter("new", "note"), statusAfter("solved", "note")]).toEqual(["new", "solved"]);
  });

  test("a reply needs text, a viewer with an email, a saved ticket and room for its files", () => {
    const t = saved();
    expect(replyProblem(" ")).toBe("Write the text first.");
    expect(replyProblem("x".repeat(20_001))).toBe("Keep it under 20000 characters. Split it in two.");
    expect(replyPlan(t, "reply", " ", by(DEV))).toBe(null);
    expect(replyPlan(t, "reply", "Done.", { name: "Dev", email: "", now: NOW })).toBe(null);
    expect(replyPlan(t, "reply", "Done.", { name: "Dev", email: "  ", now: NOW })).toBe(null);
    expect(replyPlan({ ...t, id: undefined }, "reply", "Done.", by(DEV))).toBe(null);
    const many = Array.from({ length: MAX_FILES }, (_, i) => file(["n", i].join("")));
    expect(replyPlan(t, "reply", "Done.", by(DEV), many)).toBe(null);
    expect(NO_VIEWER.startsWith("The app cannot tell who you are")).toBe(true);
  });

  test("a save stops on a missing subject, customer, channel or number, and on a bad contact email", () => {
    expect(formProblems(ticket({ subject: " ", customer: "", channel: "", number: "", contactEmail: "asha at kaveri" }))).toEqual({
      subject: "Give the ticket a short subject, such as Invoice shows the wrong GST number.",
      customer: "Enter the customer, a company or a person.",
      contactEmail: "Enter an email such as name@company.in, or leave it empty.",
      channel: "Choose the channel that the customer wrote on.",
      number: "Give the ticket a number.",
    });
    expect(formProblems(ticket())).toEqual({});
    expect(formProblems(ticket({ subject: "x".repeat(201) })).subject).toBe("Keep the subject under 200 characters.");
  });

  test("Mine fails closed: a viewer with no email owns no ticket, and an unowned ticket is nobody's", () => {
    expect(isMine({ owner: "asha@example.in" }, { email: " Asha@Example.in " })).toBe(true);
    expect(isMine({ owner: "asha@example.in" }, { email: "dev@example.in" })).toBe(false);
    expect(isMine({ owner: "" }, { email: "" })).toBe(false);
    expect(isMine({ owner: "" }, null)).toBe(false);
    expect(isMine({ owner: "asha@example.in" }, { name: "Asha" })).toBe(false);
  });

  test("the owner box offers the viewer first, then each owner of the list by name, once", () => {
    const rows = [{ owner: "dev@example.in", ownerName: "Dev" }, { owner: "", ownerName: "" }, { owner: "asha@example.in", ownerName: "Asha" },
      { owner: "ben@example.in", ownerName: "Ben" }, { owner: "dev@example.in", ownerName: "Dev" }];
    expect(ownerChoices(rows, ASHA).map((p) => p.email)).toEqual(["asha@example.in", "ben@example.in", "dev@example.in"]);
    // A viewer with no email is not offered.
    expect(ownerChoices(rows, { name: "Asha" }).map((p) => p.email)).toEqual(["asha@example.in", "ben@example.in", "dev@example.in"]);
    expect(ownerChoices([], null)).toEqual([]);
  });

  test("the owner box never offers a made-up person of a sample, so a new ticket or a copy cannot save one", () => {
    const rows = sampleRows(sampleForms(NOW, ASHA));
    expect(rows.some((r) => r.owner && r.owner !== ASHA.email)).toBe(true);
    expect(ownerChoices(rows, ASHA)).toEqual([{ email: "asha@example.in", name: "Asha Kulkarni" }]);
    expect(ownerChoices(rows, null)).toEqual([]);
    // A real row beside the samples is still offered.
    expect(ownerChoices([...rows, { owner: "ben@example.in", ownerName: "Ben" }], ASHA).map((p) => p.email)).toEqual(["asha@example.in", "ben@example.in"]);
  });

  test("a ticket that changed after the read is stale: each written field, a reply, a file", () => {
    const read = saved({ replies: [reply(1)], due: "2026-12-22T10:00:00Z", description: "Help", contactEmail: "a@kaveri.example.in" });
    // A second read gives new React keys. The same record is not stale.
    const again: TicketForm = { ...read, replies: read.replies.map((r) => ({ ...r, key: ["k", r.key].join("-") })), files: read.files.map((f) => ({ ...f, key: "x" })) };
    expect(changedSince(read, again)).toBe(false);
    const head: Partial<TicketForm>[] = [{ subject: "Other" }, { customer: "Other" }, { contactEmail: "b@kaveri.example.in" }, { channel: "phone" },
      { priority: "high" }, { owner: "dev@example.in" }, { ownerName: "Dev" }, { due: "" }, { status: "solved" }, { description: "" },
      { number: "TKT-2026-0099" }, { solvedAt: isoTime(NOW) }, { storedReplyCount: 9 }, { lastReplyAt: isoTime(NOW) }];
    for (const patch of head) expect(changedSince(read, { ...read, ...patch })).toBe(true);
    expect(changedSince(read, { ...read, replies: [...read.replies, reply(2)] })).toBe(true);
    expect(changedSince(read, { ...read, replies: [{ ...read.replies[0], body: "Edited" }] })).toBe(true);
    expect(changedSince(read, { ...read, files: [] })).toBe(true);
    expect(changedSince(read, { ...read, files: [...read.files, file("file-9")] })).toBe(true);
    expect(changedSince(read, null)).toBe(true);
  });

  test("a ticket reads back from the rows of the door", () => {
    const replies = repliesOf([
      { id: "l2", kind: "note", body: "Second", author: "Dev", author_email: "dev@example.in", written_at: "2026-12-20T10:00:00.000Z", position: 2 },
      { id: "l1", kind: "customer", body: "First", position: 1 },
      { id: "l3", kind: "fax", body: "Odd", position: 3 },
    ]);
    expect(replies.map((r) => [r.id, r.kind, r.body, r.writtenAt])).toEqual([
      ["l1", "customer", "First", ""], ["l2", "note", "Second", "2026-12-20T10:00:00Z"], ["l3", "reply", "Odd", ""],
    ]);
    expect(filesOf([{ id: F1 }, { name: "x" }, null]).map((f) => f.id)).toEqual([F1]);
    const form = ticketFormOf({ id: "t1", number: "TKT-1", subject: "S", owner: "Asha@Example.in", status: "waiting", priority: "urgent", channel: "fax",
      due: "2026-12-22T10:00:00.000Z", reply_count: 3, files: [{ id: F1 }] }, replies);
    expect([form.owner, form.status, form.priority, form.channel, form.due, form.storedReplyCount, form.replies.length, form.files.length])
      .toEqual(["asha@example.in", "waiting", "urgent", "", "2026-12-22T10:00:00Z", 3, 3, 1]);
    expect(ticketRowOf({ id: "t2", status: "lost" })).toEqual({
      id: "t2", number: "", subject: "", customer: "", contactEmail: "", channel: "", priority: "normal", owner: "", ownerName: "", due: "",
      status: "new", openedAt: "", solvedAt: "", replyCount: 0, lastReplyAt: "",
    });
  });

  test("a create answers its id in either shape", () => {
    expect(createdId({ id: "t1" })).toBe("t1");
    expect(createdId({ record: { id: "t2" } })).toBe("t2");
    expect(createdId(null)).toBe(null);
  });

  test("each sample is marked, holds each status, holds no file, and some are owned by the viewer", () => {
    const meera = { name: "Meera Shah", email: "meera@example.in" };
    const forms = sampleForms(NOW, meera);
    const rows = sampleRows(forms);
    expect(rows.every((r) => r.sample === true && r.number.startsWith("TKT-SAMPLE-"))).toBe(true);
    expect([...new Set(rows.map((r) => r.status))].sort()).toEqual(["new", "open", "solved", "waiting"]);
    expect(forms.every((f) => f.files.length === 0)).toBe(true);
    expect(rows.filter((r) => isMine(r, meera)).length).toBe(3);
    expect(rows.some((r) => !r.owner)).toBe(true);
    // A viewer with no email owns no sample.
    expect(sampleRows(sampleForms(NOW, null)).filter((r) => isMine(r, null)).length).toBe(0);
    expect(sampleRows(sampleForms(NOW, null)).some((r) => r.owner === "")).toBe(true);
    // Each made-up email ends in example.in.
    expect(forms.every((f) => [f.contactEmail, f.owner, ...f.replies.map((r) => r.authorEmail)].every((e) => !e || e.endsWith("example.in")))).toBe(true);
  });

  test("a copy of a sample takes the subject, the channel and the priority, and no made-up person or customer", () => {
    const sample = sampleForms(NOW, ASHA).find((f) => f.owner === "rohan@example.in") as TicketForm;
    const copy = copyOfSample(sample, ["TKT-2026-0002"], NOW, ASHA);
    expect([copy.id, copy.number, copy.subject, copy.channel, copy.priority, copy.status])
      .toEqual([undefined, "TKT-2026-0003", sample.subject, sample.channel, sample.priority, "new"]);
    expect([copy.customer, copy.contactEmail, copy.description, copy.owner, copy.openedByEmail, copy.replies.length, copy.files.length])
      .toEqual(["", "", "", "asha@example.in", "asha@example.in", 0, 0]);
    // So the copy cannot be saved until the member types the real customer.
    expect(formProblems(copy).customer).toBe("Enter the customer, a company or a person.");
    const plan = savePlan({ ...copy, customer: "Real Customer Ltd" }, NOW);
    expect([plan.action, dataOf(plan.args).owner, dataOf(plan.args).customer]).toEqual(["object:ticket.create", "asha@example.in", "Real Customer Ltd"]);
  });
}
