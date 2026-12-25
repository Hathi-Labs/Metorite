"use client";

/**
 * The people of the linked groups (FO-71b part 5, done-when 6): who each one
 * is, for an admin. Mira stays silent while she does not know someone, so this
 * list is how an admin lets her answer.
 *
 * The name of a person is what that person wrote in WhatsApp. So the page
 * never takes it as a proof, and it suggests no match from it.
 */

import { useCallback, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { personDisplayName } from "@/lib/personName";
import { fetchDirectory } from "@/lib/rooms";

import {
  REMOVE_LINE,
  isUnknown,
  peopleLine,
  personLabel,
  personLine,
  unknownFirst,
} from "../lib/answers";
import {
  asTeamChatError,
  isAbort,
  markGuest,
  matchPerson,
  readGroupPeople,
  refreshGroupPeople,
  unmatchPerson,
  type GroupPerson,
  type PeopleOfGroup,
} from "../lib/api";

export interface People {
  groups: PeopleOfGroup[] | null;
  /** True when the first read got no: the page then draws no list. */
  closed: boolean;
  error: string | null;
  /** What runs now: the id of a person or of a group. */
  busy: string | null;
  act: (id: string, work: () => Promise<PeopleOfGroup[]>) => Promise<boolean>;
  again: () => void;
}

/** The people of every linked group, and one change at a time. */
export function useGroupPeople(): People {
  const [groups, setGroups] = useState<PeopleOfGroup[] | null>(null);
  const [closed, setClosed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    const stop = new AbortController();
    readGroupPeople(stop.signal).then(
      (found) => {
        setGroups(found);
        setError(null);
      },
      (err) => {
        if (isAbort(err)) return;
        const refused = asTeamChatError(err);
        if (refused.code === "off" || refused.code === "not_allowed") setClosed(true);
        else setError(refused.message);
      },
    );
    return () => stop.abort();
  }, [round]);
  const act = useCallback(async (id: string, work: () => Promise<PeopleOfGroup[]>) => {
    setBusy(id);
    setError(null);
    try {
      setGroups(await work());
      return true;
    } catch (err) {
      setError(asTeamChatError(err).message);
      return false;
    } finally {
      setBusy(null);
    }
  }, []);
  const again = useCallback(() => setRound((n) => n + 1), []);
  return { groups, closed, error, busy, act, again };
}

async function findMember(query: string): Promise<SearchHit[]> {
  const found = await fetchDirectory(query);
  return found
    .filter((d) => d.kind === "person")
    .map((d) => ({ id: d.subject, name: personDisplayName(d.displayName, d.subject), hint: d.subject }));
}

/** One person, and what an admin can say about them. */
export function PersonRow({ person, people, where }: { person: GroupPerson; people: People; where?: string }) {
  const [asking, setAsking] = useState<"member" | "guest" | null>(null);
  const label = personLabel(person);
  const busy = people.busy === person.id;
  const off = people.busy !== null;
  const send = (work: () => Promise<PeopleOfGroup[]>) =>
    void people.act(person.id, work).then((done) => done && setAsking(null));
  return (
    <li className="flex flex-col gap-2 px-3 py-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="flex min-w-40 flex-1 flex-col">
          <span className="truncate text-sm text-foreground" title={label}>
            {label}
          </span>
          <span className="text-xs text-muted-foreground [overflow-wrap:anywhere]">
            {where ? `${where} · ${personLine(person)}` : personLine(person)}
          </span>
        </div>
        {isUnknown(person) ? (
          asking === null ? (
            <div className="flex shrink-0 items-center gap-2">
              <Button type="button" variant="secondary" size="sm" disabled={off} aria-label={`${label} is in our company`} onClick={() => setAsking("member")}>
                In our company
              </Button>
              <Button type="button" variant="ghost" size="sm" disabled={off} aria-label={`${label} is a guest`} onClick={() => setAsking("guest")}>
                Guest
              </Button>
            </div>
          ) : null
        ) : person.guest && !person.member ? (
          <Button type="button" variant="ghost" size="sm" loading={busy} disabled={off} aria-label={`${label} is not a guest`} onClick={() => send(() => markGuest(person.id, false))}>
            Not a guest
          </Button>
        ) : person.how === "matched" ? (
          <Button type="button" variant="ghost" size="sm" loading={busy} disabled={off} aria-label={`Undo who ${label} is`} onClick={() => send(() => unmatchPerson(person.id))}>
            Undo
          </Button>
        ) : (
          <Badge tone="success" size="xs" icon="Check">
            Phone proved
          </Badge>
        )}
      </div>
      {asking === "member" ? (
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <SearchPicker
              label="People"
              placeholder="Who is this in your company?"
              aria-label={`Who is ${label} in your company?`}
              icon="User"
              search={findMember}
              searchEmpty
              autoFocus
              value={null}
              disabled={off}
              onChange={(hit) => {
                if (hit) send(() => matchPerson(person.id, hit.id));
              }}
              errorText={() => "We could not load the people of your company. Try again."}
              note="Check the phone. A person can write any name in WhatsApp."
            />
          </div>
          <Button type="button" variant="ghost" size="sm" disabled={off} onClick={() => setAsking(null)}>
            Cancel
          </Button>
        </div>
      ) : null}
      {asking === "guest" ? (
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-muted px-3 py-2">
          <p className="min-w-40 flex-1 text-xs text-foreground">
            Mira does not answer a guest. While a guest is here, she shares no projects and no records in this group.
          </p>
          <Button type="button" variant="ghost" size="sm" disabled={off} onClick={() => setAsking(null)}>
            Cancel
          </Button>
          <Button type="button" size="sm" loading={busy} disabled={off} onClick={() => send(() => markGuest(person.id, true))}>
            Yes, a guest
          </Button>
        </div>
      ) : null}
    </li>
  );
}

const LIST = "flex flex-col divide-y divide-border rounded-lg border border-border";

export function Line({ bad, words }: { bad: boolean; words: string }) {
  return (
    <p role="status" className={`flex items-start gap-2 rounded-lg px-3 py-2 text-sm text-foreground ${bad ? "bg-warning/10" : "bg-muted"}`}>
      <Icon name={bad ? "AlertTriangle" : "Users"} size={14} className={`mt-0.5 shrink-0 ${bad ? "text-warning" : "text-muted-foreground"}`} aria-hidden />
      {words}
    </p>
  );
}

function Failed({ people }: { people: People }) {
  if (!people.error) return null;
  return (
    <div className="flex items-center gap-2">
      <p role="alert" className="text-xs text-destructive">
        {people.error}
      </p>
      {people.groups === null ? (
        <Button type="button" variant="ghost" size="sm" onClick={people.again}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}

/** Everyone in one group, with the unknown people first. */
export function GroupPeople({ chatId, people }: { chatId: string; people: People }) {
  const group = people.groups?.find((g) => g.chat_id === chatId);
  const line = peopleLine(group);
  return (
    <section aria-label="People in this group" className="flex flex-col gap-3">
      {people.closed || (people.groups !== null && !group) ? (
        <p role="status" className="text-sm text-muted-foreground">
          {people.closed ? "You cannot see the people of this group now." : "This group is not linked to WhatsApp now."}
        </p>
      ) : null}
      {people.groups === null && !people.error && !people.closed ? <SkeletonRows count={3} label="Loading the people" /> : null}
      {line ? <Line {...line} /> : null}
      {group && group.people.length > 0 ? (
        <ul className={LIST}>
          {unknownFirst(group.people).map((p) => (
            <PersonRow key={p.id} person={p} people={people} />
          ))}
        </ul>
      ) : null}
      <Failed people={people} />
      {group ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <p className="min-w-40 flex-1 text-xs text-muted-foreground">{REMOVE_LINE}</p>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            icon="RefreshCw"
            loading={people.busy === chatId}
            disabled={people.busy !== null}
            onClick={() => void people.act(chatId, () => refreshGroupPeople(chatId))}
          >
            Check again
          </Button>
        </div>
      ) : null}
    </section>
  );
}

/** The people whom Mira does not know, in every linked group. Nothing shows when there are none. */
export function UnknownPeople() {
  const people = useGroupPeople();
  const rows = (people.groups ?? []).flatMap((g) => g.people.filter(isUnknown).map((p) => ({ group: g.title, p })));
  if (people.closed || (rows.length === 0 && !people.error)) return null;
  return (
    <section aria-label="People whom Mira does not know" className="flex flex-col gap-2">
      <h3 className="text-xs font-medium text-foreground">People whom Mira does not know</h3>
      {rows.length > 0 ? (
        <>
          <p className="text-xs text-muted-foreground">Mira answers in no group that holds one of these people. Say who each one is.</p>
          <ul className={LIST}>
            {rows.map(({ group, p }) => (
              <PersonRow key={p.id} person={p} people={people} where={group} />
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">{REMOVE_LINE}</p>
        </>
      ) : null}
      <Failed people={people} />
    </section>
  );
}
