import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader,
  CardTitle, DataTable, EmptyState, Progress, Skeleton, StatTile, useMe,
} from "@cc/ui/blocks";
import type { Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  SAMPLE_PEOPLE, isSample, leaveOf, isRequest, personData, personOf, requestData, sampleLeave, type LeaveRow, type PersonRow,
} from "./data";
import { FIRST_SAVE_TEXT, LOOK_FAILED, findLost, sendOnce, type LostWrites } from "./lost";
import { PersonForm, RequestForm, type PersonDraft, type RequestDraft } from "./forms";
import {
  addDays, balanceOf, clashes as findClashes, clashesWith, dayText, daysText, isActive, kindOf, monthDays, monthTitle, rangeText,
  statusOf, workingDays, type LeaveStatus,
} from "./leave";
import { Agenda, Legend, Roster } from "./roster";

/** The rows of a list action, page by page: the door serves at most 100 rows a call. */
async function readAll(door: StudioDataDoor, action: string): Promise<Row[]> {
  const out: Row[] = [];
  for (let page = 0; page < 20; page += 1) {
    const rows = await door.read({ action, args: { limit: 100, offset: page * 100 } });
    out.push(...rows);
    if (rows.length < 100) break;
  }
  return out;
}

/** The result of the last action, shown at the top of the page. A screen sits in a frame as tall as its content, so a
 * toast or a dialog of the frame can draw out of sight: each result, each form and each detail stays in the page. */
type Notice = { tone: "success" | "error"; title: string; text?: string };

/**
 * The changes that one page of a live app can send. Each change waits for the member to approve its own card, and
 * the frame of a screen takes at most 5 of them for each page load. The app counts them, so it can warn before the
 * last one and never offer a change that cannot go.
 */
export const CHANGES_PER_PAGE = 5;

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  return /declined/i.test(message ?? "")
    ? { tone: "error", title: `${what} is not saved`, text: "You declined the change. Do it again when you are ready." }
    : { tone: "error", title: `${what} is not saved`, text: `${message ?? "The change did not go through."} Try again.` };
}

const localDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** The fields that name one leave request. The first one has an index. */
const REQUEST_KEYS = ["starts_on", "ends_on", "kind", "teammate"];

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const today = localDay(new Date());

  const [people, setPeople] = useState<PersonRow[] | null>(null);
  const [leaves, setLeaves] = useState<LeaveRow[]>([]);
  const [failed, setFailed] = useState<string | null>(null);
  const [page, setPage] = useState("calendar");
  const [month, setMonth] = useState({ year: Number(today.slice(0, 4)), month: Number(today.slice(5, 7)) - 1 });
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [sampleLeaves, setSampleLeaves] = useState<LeaveRow[] | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [editing, setEditing] = useState<PersonRow | null | "new">(null);
  const [openLeave, setOpenLeave] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [slow, setSlow] = useState(false);
  const [changes, setChanges] = useState(0);
  // The test door of the Studio IDE writes to memory at once, with no card and no limit.
  const left = door.sample ? Number.POSITIVE_INFINITY : CHANGES_PER_PAGE - changes;
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  // The number of the last request form and of the last person form that opened. Both can be open at once, and a press of
  // the button of an open form changes nothing, so each form keeps its own number until it closes.
  const requestRun = useRef(0);
  const personRun = useRef(0);
  const run = (action: string, args: Record<string, unknown>) => {
    const request = action.startsWith("object:leave.");
    return sendOnce(door, lost.current, String(args.id ?? (request ? `request-${requestRun.current}` : `person-${personRun.current}`)), { action, args }, request ? REQUEST_KEYS : ["name", "email", "team"],
      (request ? leaves : people ?? []).map((r) => r.id), () => { if (!door.sample) setChanges((n) => n + 1); });
  };
  // The data of a request whose answer was lost. When the list shows it, it is no clash with itself, so "Send request" can look for it.
  const [lostRequest, setLostRequest] = useState<Record<string, unknown> | null>(null);
  const openRequest = () => { if (!requesting) { requestRun.current += 1; setLostRequest(null); } setRequesting(true); };
  const startPerson = () => { if (editing !== "new") personRun.current += 1; setEditing("new"); };
  /** Say that a change may not be stored, and show the lists as they are now. */
  const unsure = async (what: string, text?: string) => {
    const read = await load();
    setNotice({ tone: "error", title: `${what} may not be saved`,
      text: text ?? (read ? "The connection dropped. The list shows what is stored now. Decide again if it still waits."
        : "The connection dropped, and the page could not read the list again. Reload the page before you decide again.") });
  };

  // A success notice closes after 6 s. An error stays until the next action.
  useEffect(() => {
    if (notice?.tone !== "success") return;
    const t = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);
  // A write on the live app waits for the member to approve its card, under the app. After a moment the page says so.
  useEffect(() => {
    if (!busy || door.sample) {
      setSlow(false);
      return;
    }
    const t = setTimeout(() => setSlow(true), 1200);
    return () => clearTimeout(t);
  }, [busy, door]);

  const load = useCallback(async () => {
    try {
      const [p, l] = await Promise.all([readAll(door, "object:teammate.list"), readAll(door, "object:leave.list")]);
      setPeople(p.map((r) => personOf(r as Record<string, unknown>)).sort((a, b) => a.name.localeCompare(b.name)));
      setLeaves(l.map((r) => leaveOf(r as Record<string, unknown>)));
      setFailed(null);
      return true;
    } catch (e) {
      setFailed(e instanceof Error && e.message ? e.message : "The leave did not load.");
      setPeople((p) => p ?? []);
      return false;
    }
  }, [door]);
  useEffect(() => {
    void load();
  }, [load]);

  // The samples show while the app holds no person and no leave. A change to a sample stays on this page.
  const showSamples = people !== null && !failed && people.length === 0 && leaves.length === 0 && !samplesHidden;
  const allPeople = showSamples ? [...SAMPLE_PEOPLE] : people ?? [];
  const allLeaves = showSamples ? sampleLeaves ?? sampleLeave(today) : leaves;
  const name = (id: string) => allPeople.find((p) => p.id === id)?.name ?? "Someone who left";

  const days = useMemo(() => monthDays(month.year, month.month), [month]);
  const monthClashes = useMemo(() => findClashes(allLeaves, allPeople, days[0], days[days.length - 1]), [allLeaves, allPeople, days]);
  const inMonth = allLeaves.filter((l) => l.startsOn <= days[days.length - 1] && l.endsOn >= days[0]);
  const waiting = allLeaves.filter((l) => l.status === "requested").sort((a, b) => a.startsOn.localeCompare(b.startsOn));
  const year = Number(today.slice(0, 4));
  const awayToday = allLeaves.filter((l) => l.status === "approved" && l.startsOn <= today && l.endsOn >= today);

  // ── the writes ─────────────────────────────────────────────────────────────
  const decide = async (leave: LeaveRow, status: LeaveStatus) => {
    if (left <= 0 && !isSample(leave.id)) return;
    const words = { approved: "approved", declined: "declined", cancelled: "cancelled", requested: "sent" }[status];
    const decidedBy = me?.name || me?.email || "";
    setOpenLeave(null);
    if (isSample(leave.id)) {
      setSampleLeaves(allLeaves.map((l) => (l.id === leave.id ? { ...l, status, decidedBy } : l)));
      setNotice({ tone: "success", title: `The sample leave of ${name(leave.person)} is ${words}`, text: "Nothing is saved, because this is the sample team." });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      const res = await run("object:leave.update", { id: leave.id, data: { status, decided_by: decidedBy || null } });
      if (res.unsure) return await unsure("The decision");
      if (!res.ok) {
        setNotice(notSaved(res.message, "The decision"));
        return;
      }
      setNotice({ tone: "success", title: `The leave of ${name(leave.person)} is ${words}` });
      await load();
    } finally {
      setBusy(false);
    }
  };

  const sendRequest = async (draft: RequestDraft) => {
    if (isSample(draft.person)) {
      const id = `sample-new-${allLeaves.length + 1}`;
      setSampleLeaves([...allLeaves, { id, person: draft.person, kind: draft.kind, startsOn: draft.startsOn, endsOn: draft.endsOn, status: "requested", reason: draft.reason, decidedBy: "" }]);
      setRequesting(false);
      setNotice({ tone: "success", title: `The sample request of ${name(draft.person)} is added`, text: "Nothing is saved. Add your own people to start." });
      return;
    }
    if (left <= 0) return;
    setBusy(true);
    setNotice(null);
    try {
      const at = `request-${requestRun.current}`;
      const res = await run("object:leave.create", { data: requestData(draft) });
      if (res.unsure) {
        const mark = lost.current.get(at);
        // The first look can fail and the lists still load. Look once more then, so the words never deny what the calendar shows.
        const read = res.message !== LOOK_FAILED && await load();
        const id = read && mark?.data ? await findLost(door, mark, REQUEST_KEYS).catch(() => null) : null;
        if (!id) {
          // The member can have closed this form and opened a new one by now. The new form knows no lost request.
          if (at === `request-${requestRun.current}`) setLostRequest(mark?.data ?? null);
          return await unsure("The request", res.message);
        }
        lost.current.delete(at);
        res.ok = true;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, "The request"));
        return;
      }
      if (at === `request-${requestRun.current}`) setRequesting(false);
      setNotice(res.edited ? { tone: "error", title: "Check the request", text: FIRST_SAVE_TEXT } : { tone: "success", title: `The request of ${name(draft.person)} is sent`, text: `${rangeText(draft.startsOn, draft.endsOn)}. It waits on the Requests page.` });
      await load();
    } finally {
      setBusy(false);
    }
  };

  const savePerson = async (draft: PersonDraft) => {
    const person = editing && editing !== "new" ? editing : null;
    if (left <= 0) return;
    setBusy(true);
    setNotice(null);
    try {
      const res = person
        ? await run("object:teammate.update", { id: person.id, data: personData(draft, true) })
        : await run("object:teammate.create", { data: personData(draft, false) });
      if (res.unsure) return await unsure(draft.name.trim() || "The person", res.message);
      if (!res.ok) {
        setNotice(notSaved(res.message, draft.name.trim() || "The person"));
        return;
      }
      setEditing(null);
      setNotice(res.edited ? { tone: "error", title: "Check the person", text: FIRST_SAVE_TEXT } : { tone: "success", title: person ? `${draft.name.trim()} is saved` : `${draft.name.trim()} is added` });
      await load();
    } finally {
      setBusy(false);
    }
  };

  // ── the pages ──────────────────────────────────────────────────────────────
  const sampleBanner = showSamples ? (
    <Alert icon="Sparkles">
      <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
        <div className="min-w-0">
          <AlertTitle>This is a sample team</AlertTitle>
          <AlertDescription>Approve, decline and request leave to see how the planner works. Nothing here is saved, and your first person takes their place.</AlertDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(true)}>Hide the sample</Button>
          <Button variant="secondary" size="sm" icon="UserPlus" onClick={startPerson}>Add a person</Button>
        </div>
      </div>
    </Alert>
  ) : null;

  const failedBanner = failed ? (
    <Alert variant="destructive" icon="TriangleAlert">
      <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <AlertTitle>The leave did not load</AlertTitle>
          <AlertDescription>{failed} Check the connection, then try again.</AlertDescription>
        </div>
        <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
      </div>
    </Alert>
  ) : null;

  const noPeople = allPeople.length === 0 && !failed ? (
    <EmptyState icon="Users" title="No people yet"
      description="Add the people of your team and their leave days a year. Then request leave for them and approve it here."
      action={
        <div className="flex flex-wrap justify-center gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the sample team</Button>
          <Button variant="primary" size="sm" icon="UserPlus" onClick={startPerson}>Add a person</Button>
        </div>
      } />
  ) : null;

  // ── the top of each page: the result of the last action, the open form and the open leave ──────────────
  const open = allLeaves.find((l) => l.id === openLeave) ?? null;
  const openPerson = open ? allPeople.find((p) => p.id === open.person) : undefined;
  const top = (
    <>
      {slow ? (
        <p role="status" className="text-sm text-muted-foreground">Approve the change in the card under the app. Nothing is saved until you do.</p>
      ) : null}
      {left <= 1 ? (
        <Alert icon="Info">
          <div className="min-w-0">
            <AlertTitle>{left <= 0 ? "This page has sent its 5 changes" : "One more change fits on this page"}</AlertTitle>
            <AlertDescription>
              {left <= 0
                ? "Reload the page to make more changes. A reload drops a form that is not sent, so note it first."
                : "Each change waits for your approval, and a page sends 5 at most. After the next one, reload the page to go on."}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}
      {notice ? (
        <Alert variant={notice.tone === "error" ? "destructive" : "default"} icon={notice.tone === "error" ? "TriangleAlert" : "CircleCheck"}>
          <div className="flex min-w-0 flex-1 items-start justify-between gap-2">
            <div className="min-w-0">
              <AlertTitle>{notice.title}</AlertTitle>
              {notice.text ? <AlertDescription>{notice.text}</AlertDescription> : null}
            </div>
            <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close the message" onClick={() => setNotice(null)} />
          </div>
        </Alert>
      ) : null}
      <RequestForm open={requesting} people={allPeople} leaves={allLeaves.filter((l) => !isRequest(l, lostRequest))} today={today} sending={busy}
        initial={{ startsOn: nextWorkingDay(today), endsOn: nextWorkingDay(today) }}
        onClose={() => setRequesting(false)} onSend={(d) => void sendRequest(d)} />
      <PersonForm open={editing !== null} person={editing === "new" ? null : editing} saving={busy}
        teams={[...new Set(allPeople.map((p) => p.team ?? "").filter(Boolean))]}
        onClose={() => setEditing(null)} onSave={(d) => void savePerson(d)} />
      {open ? (
        <Card role="region" aria-label={`The leave of ${name(open.person)}`}>
          <CardHeader>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <CardTitle>{name(open.person)}</CardTitle>
                <CardDescription className="mt-1">{kindOf(open.kind).label} · {rangeText(open.startsOn, open.endsOn)}</CardDescription>
              </div>
              <Badge variant={statusOf(open.status).badge}>{statusOf(open.status).label}</Badge>
            </div>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm @[48rem]:grid-cols-4">
              <div><dt className="text-xs text-muted-foreground">Team</dt><dd className="text-foreground">{openPerson?.team || "-"}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Working days</dt><dd className="tabular-nums text-foreground">{workingDays(open.startsOn, open.endsOn).length}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Reason</dt><dd className="break-words text-foreground">{open.reason || "-"}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Decided by</dt><dd className="text-foreground">{open.decidedBy || "-"}</dd></div>
            </dl>
            {clashesWith(open, allLeaves, allPeople).length && isActive(open) ? (
              <p className="mt-3 text-xs text-destructive">
                Clash: {clashesWith(open, allLeaves, allPeople).map((c) => `${name(c.person)} is away on ${daysText(c.days)} of these`).join(", ")}.
              </p>
            ) : null}
          </CardContent>
          <CardFooter className="flex flex-wrap justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpenLeave(null)}>Close</Button>
            {open.status === "requested" ? (
              <>
                <Button variant="secondary" disabled={busy || left <= 0} onClick={() => void decide(open, "declined")}>Decline</Button>
                <Button variant="primary" icon="Check" disabled={busy || left <= 0} onClick={() => void decide(open, "approved")}>Approve</Button>
              </>
            ) : open.status === "approved" && open.endsOn >= today ? (
              <Button variant="destructive" disabled={busy || left <= 0} onClick={() => void decide(open, "cancelled")}>Cancel this leave</Button>
            ) : null}
          </CardFooter>
        </Card>
      ) : null}
    </>
  );

  const step = (n: number) => setMonth((m) => {
    const d = new Date(Date.UTC(m.year, m.month + n, 1));
    return { year: d.getUTCFullYear(), month: d.getUTCMonth() };
  });
  const thisMonth = month.year === year && month.month === Number(today.slice(5, 7)) - 1;

  const calendarPage = people === null ? (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the leave">
      <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-72" />
    </div>
  ) : (
    <div className="flex flex-col gap-4">
      {top}
      {failedBanner}
      {sampleBanner}
      {noPeople ?? (
        <>
          <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">
            <StatTile label="Away today" icon="Plane" value={awayToday.length}
              hint={awayToday.length ? awayToday.map((l) => name(l.person).split(" ")[0]).join(", ") : "Everyone is in"} />
            <StatTile label="Waiting for a decision" icon="Inbox" value={waiting.length}
              hint={waiting.length ? `Oldest from ${dayText(waiting[0].startsOn)}` : "Nothing to decide"} />
            <StatTile label={`Clash days in ${monthTitle(month.year, month.month).split(" ")[0]}`} icon="TriangleAlert"
              value={new Set(monthClashes.map((c) => c.day)).size} good={false}
              hint={monthClashes.length ? `In ${[...new Set(monthClashes.map((c) => c.team))].join(", ")}` : "No team is short"} />
            <StatTile label="People" icon="Users" value={allPeople.length}
              hint={`${new Set(allPeople.map((p) => p.team).filter(Boolean)).size} teams`} />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-1">
              <Button variant="ghost" size="icon-sm" icon="ChevronLeft" aria-label="The month before" onClick={() => step(-1)} />
              <h3 className="min-w-36 text-center text-base font-semibold text-foreground" aria-live="polite">{monthTitle(month.year, month.month)}</h3>
              <Button variant="ghost" size="icon-sm" icon="ChevronRight" aria-label="The month after" onClick={() => step(1)} />
              {!thisMonth ? (
                <Button variant="ghost" size="sm" onClick={() => setMonth({ year, month: Number(today.slice(5, 7)) - 1 })}>This month</Button>
              ) : null}
            </div>
            <Legend />
          </div>

          {inMonth.some(isActive) ? (
            <>
              <div className="hidden @[56rem]:block">
                <Roster days={days} people={allPeople} leaves={inMonth} clashes={monthClashes} today={today} onOpen={(l) => setOpenLeave(l.id)} />
              </div>
              <div className="@[56rem]:hidden">
                <Agenda people={allPeople} leaves={inMonth} clashes={monthClashes} onOpen={(l) => setOpenLeave(l.id)} />
              </div>
            </>
          ) : (
            <EmptyState icon="CalendarCheck" title={`Nobody is away in ${monthTitle(month.year, month.month)}`}
              description="Leave that is approved, or that waits for a decision, shows here."
              action={<Button variant="secondary" size="sm" icon="Plus" onClick={openRequest}>Request leave</Button>} />
          )}

          {monthClashes.length ? (
            <Card>
              <CardContent className="flex flex-col gap-2 pt-4">
                <p className="text-sm font-medium text-foreground">Clashes in {monthTitle(month.year, month.month)}</p>
                <ul className="flex flex-col gap-1 text-sm">
                  {groupClashes(monthClashes).map((g) => (
                    <li key={`${g.team}-${g.from}`} className="flex flex-wrap items-baseline gap-x-2 text-muted-foreground">
                      <span className="font-medium text-destructive">{rangeText(g.from, g.to)}</span>
                      <span>{g.team}: {g.people.map(name).join(" and ")} are away together.</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </>
      )}
    </div>
  );

  const decided = allLeaves.filter((l) => l.status !== "requested").sort((a, b) => b.startsOn.localeCompare(a.startsOn));
  const requestsPage = (
    <div className="flex flex-col gap-4">
      {top}
      {failedBanner}
      {sampleBanner}
      {noPeople ?? (
        <>
          <section aria-label="Waiting for a decision" className="flex flex-col gap-3">
            <h3 className="text-sm font-medium text-foreground">Waiting for a decision ({waiting.length})</h3>
            {waiting.length === 0 ? (
              <EmptyState icon="CircleCheck" title="Nothing waits for a decision"
                description="A new request shows here, with the balance of the person and any clash in the team." />
            ) : (
              <ul className="grid gap-3 @[64rem]:grid-cols-2">
                {waiting.map((l) => requestCard(l))}
              </ul>
            )}
          </section>
          {decided.length ? (
            <section aria-label="Decided" className="flex flex-col gap-3">
              <h3 className="text-sm font-medium text-foreground">Decided</h3>
              <div className="@[64rem]:hidden">
                <Agenda people={allPeople} leaves={decided} clashes={[]} onOpen={(l) => setOpenLeave(l.id)} all />
              </div>
              <div className="hidden @[64rem]:block">
              <DataTable
                pageSize={10}
                filterable={false}
                onRowClick={(row) => setOpenLeave(String(row.id))}
                columns={[
                  {
                    key: "person", header: "Person",
                    // The keyboard way into the row: the click of a table row reaches no key.
                    cell: ({ row }: { row: LeaveRow }) => (
                      <button type="button" className="rounded-sm text-left text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        onClick={(e) => { e.stopPropagation(); setOpenLeave(row.id); }}>
                        {name(row.person)}
                      </button>
                    ),
                  },
                  { key: "startsOn", header: "Dates", nowrap: true, cell: ({ row }: { row: LeaveRow }) => rangeText(row.startsOn, row.endsOn) },
                  { key: "kind", header: "Type", cell: ({ row }: { row: LeaveRow }) => kindOf(row.kind).label },
                  { key: "days", header: "Days", align: "right", cell: ({ row }: { row: LeaveRow }) => workingDays(row.startsOn, row.endsOn).length },
                  { key: "status", header: "Status", cell: ({ row }: { row: LeaveRow }) => <Badge variant={statusOf(row.status).badge}>{statusOf(row.status).label}</Badge> },
                  { key: "decidedBy", header: "Decided by", cell: ({ row }: { row: LeaveRow }) => row.decidedBy || "-" },
                ]}
                data={decided as unknown as Row[]}
              />
              </div>
            </section>
          ) : null}
        </>
      )}
    </div>
  );

  /** One request that waits: its dates, the balance after it, each clash, and the two decisions. */
  function requestCard(leave: LeaveRow) {
    const person = allPeople.find((p) => p.id === leave.person);
    const n = workingDays(leave.startsOn, leave.endsOn).length;
    const balance = person ? balanceOf(person, allLeaves, Number(leave.startsOn.slice(0, 4)), today) : null;
    const counts = kindOf(leave.kind).counts;
    const after = balance ? balance.left - n : 0;
    const clash = clashesWith(leave, allLeaves, allPeople);
    return (
      <li key={leave.id} className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-foreground">{name(leave.person)}</p>
            <p className="text-xs text-muted-foreground">{person?.team || "No team"} · {kindOf(leave.kind).label}</p>
          </div>
          <Badge variant="warning">Waiting</Badge>
        </div>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="text-base font-medium tabular-nums text-foreground">{rangeText(leave.startsOn, leave.endsOn)}</span>
          <span className="text-sm text-muted-foreground">{daysText(n)}</span>
        </div>
        {leave.reason ? <p className="text-sm text-muted-foreground">{leave.reason}</p> : null}
        <div className="flex flex-col gap-1 text-xs">
          {counts && balance ? (
            <span className={after < 0 ? "text-destructive" : "text-muted-foreground"}>
              {after < 0 ? `Goes ${-after} ${-after === 1 ? "day" : "days"} over the allowance.` : `Leaves ${after} of ${balance.allowance} days for ${leave.startsOn.slice(0, 4)}.`}
            </span>
          ) : (
            <span className="text-muted-foreground">{kindOf(leave.kind).label} does not use the allowance.</span>
          )}
          {clash.length ? (
            <span className="text-destructive">Clash: {clash.map((c) => `${name(c.person)} is away on ${daysText(c.days)} of these`).join(", ")}.</span>
          ) : null}
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" size="sm" disabled={busy || left <= 0} onClick={() => void decide(leave, "declined")}>Decline</Button>
          <Button variant="primary" size="sm" icon="Check" disabled={busy || left <= 0} onClick={() => void decide(leave, "approved")}>Approve</Button>
        </div>
      </li>
    );
  }

  const balances = allPeople.map((p) => ({ ...p, ...balanceOf(p, allLeaves, year, today) }));
  const balancesPage = (
    <div className="flex flex-col gap-4">
      {top}
      {failedBanner}
      {sampleBanner}
      {noPeople ?? (
        <>
          <p className="text-sm text-muted-foreground">
            Balances for {year}, in working days. Annual and casual leave use the allowance. Waiting days are not taken yet.
          </p>
          <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label="Balances">
            {balances.map((row) => (
              <li key={row.id}>
                <button type="button" disabled={isSample(row.id)} onClick={() => { const p = allPeople.find((x) => x.id === row.id); if (p) setEditing(p); }}
                  className="flex w-full flex-col gap-2 px-3 py-3 text-left enabled:hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
                  <span className="flex w-full items-start justify-between gap-3">
                    <span className="flex min-w-0 flex-col">
                      <span className="truncate text-sm font-medium text-foreground">{row.name}</span>
                      <span className="truncate text-xs text-muted-foreground">{row.team || "No team"}</span>
                    </span>
                    <span className="shrink-0 text-right">
                      <span className={row.left < 0 ? "block text-sm font-medium tabular-nums text-destructive" : "block text-sm font-medium tabular-nums text-foreground"}>
                        {row.left < 0 ? `${-row.left} over` : `${row.left} left`}
                      </span>
                      <span className="block text-xs text-muted-foreground">of {row.allowance}{row.waiting ? `, ${row.waiting} waiting` : ""}</span>
                    </span>
                  </span>
                  <Progress aria-label={`${row.name} used ${row.taken + row.booked} of ${row.allowance} days`}
                    value={row.allowance ? Math.min(100, ((row.taken + row.booked) / row.allowance) * 100) : 0} />
                </button>
              </li>
            ))}
          </ul>
          <div className="hidden @[64rem]:block">
          <DataTable
            pageSize={15}
            filterable
            searchPlaceholder="Search people"
            onRowClick={(row) => { const p = allPeople.find((x) => x.id === row.id); if (p && !isSample(p.id)) setEditing(p); }}
            columns={[
              {
                key: "name", header: "Person",
                cell: ({ row }: { row: (typeof balances)[number] }) => (
                  <span className="flex min-w-0 flex-col">
                    {isSample(row.id) ? (
                      <span className="truncate text-foreground">{row.name}</span>
                    ) : (
                      // The keyboard way into the row: the click of a table row reaches no key.
                      <button type="button" className="rounded-sm text-left text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label={`Edit ${row.name}`}
                        onClick={(e) => { e.stopPropagation(); const p = allPeople.find((x) => x.id === row.id); if (p) setEditing(p); }}>
                        {row.name}
                      </button>
                    )}
                    {row.team ? <span className="truncate text-xs text-muted-foreground">{row.team}</span> : null}
                  </span>
                ),
              },
              { key: "allowance", header: "A year", align: "right" },
              { key: "taken", header: "Taken", align: "right" },
              { key: "booked", header: "Booked", align: "right" },
              { key: "waiting", header: "Waiting", align: "right", cell: ({ row }: { row: (typeof balances)[number] }) => row.waiting || "-" },
              {
                key: "left", header: "Left", align: "right",
                cell: ({ row }: { row: (typeof balances)[number] }) => (
                  <span className="flex items-center justify-end gap-2">
                    <Progress className="hidden w-16 @[48rem]:block" aria-label={`${row.name} used ${row.taken + row.booked} of ${row.allowance} days`}
                      value={row.allowance ? Math.min(100, ((row.taken + row.booked) / row.allowance) * 100) : 0} />
                    <span className={row.left < 0 ? "tabular-nums font-medium text-destructive" : "tabular-nums text-foreground"}>{row.left}</span>
                  </span>
                ),
              },
            ]}
            data={balances as unknown as Row[]}
          />
          </div>
        </>
      )}
    </div>
  );

  return (
    <>
      <AppShell
        title="Team leave planner"
        nav={[
          { id: "calendar", label: "Calendar", icon: "CalendarDays" },
          { id: "requests", label: "Requests", icon: "Inbox", meta: waiting.length ? String(waiting.length) : undefined },
          { id: "balances", label: "Balances", icon: "Scale" },
        ]}
        active={page}
        onNavigate={(id) => { setPage(id); setOpenLeave(null); }}
        actions={
          <>
            {page === "balances" && allPeople.length ? (
              <Button variant="secondary" size="sm" icon="UserPlus" onClick={startPerson}>Add a person</Button>
            ) : null}
            <Button variant="primary" size="sm" icon="Plus" disabled={!allPeople.length} onClick={openRequest}>Request leave</Button>
          </>
        }
      >
        {() => (page === "requests" ? requestsPage : page === "balances" ? balancesPage : calendarPage)}
      </AppShell>

    </>
  );
}

/** The first working day after `day`: the default first day of a new request. */
function nextWorkingDay(day: string): string {
  let d = addDays(day, 1);
  while (workingDays(d, d).length === 0) d = addDays(d, 1);
  return d;
}

/** Clash days in a row, for one team and the same people, as one range. */
function groupClashes(list: { day: string; team: string; people: string[] }[]) {
  const out: { team: string; people: string[]; from: string; to: string }[] = [];
  for (const c of [...list].sort((a, b) => a.team.localeCompare(b.team) || a.day.localeCompare(b.day))) {
    const last = out[out.length - 1];
    const sameGroup = last && last.team === c.team && last.people.join() === c.people.join();
    const joined = sameGroup && workingDays(addDays(last.to, 1), c.day).length <= 1;
    if (joined) last.to = c.day;
    else out.push({ team: c.team, people: c.people, from: c.day, to: c.day });
  }
  return out.sort((a, b) => a.from.localeCompare(b.from));
}
