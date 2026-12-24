"use client";

/**
 * The Daily brief (TC-9c, `team_chats.md` §7.13.3): the day of my groups at a
 * glance, above the list. It reads counts and the open items of the day, and
 * never the text of a message (D271). "Summarize with Mira" opens a NEW chat,
 * so the read never closes the chat that is on the screen for a share
 * (D-TCH-8). The server decides who reads. A member who reads no group, and an
 * admin who is not named, get no brief.
 */

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import Badge, { type BadgeTone } from "@/components/ui/Badge";
import { OverflowTip } from "@/components/ui/OverflowTip";
import { SkeletonRows } from "@/components/ui/Skeleton";
import Tabs from "@/components/Tabs";
import { openAssistant } from "@/lib/shell/assistant";

import { asTeamChatError, isAbort, readDay } from "../lib/api";
import {
  BRIEF_DAYS,
  dayWindow,
  openItems,
  openLine,
  peopleLine,
  quietLine,
  splitBrief,
  toBrief,
  summarizeText,
  type BriefAnswer,
  type BriefDay,
  type BriefGroup,
} from "../lib/brief";
import { useLate } from "../lib/useLate";
import { messageCount, timeOf, insightHeading, type InsightKind } from "../lib/words";
import { groupHref } from "./GroupPane";

const TONES: Readonly<Record<InsightKind, BadgeTone>> = {
  decision: "success",
  promise: "info",
  question: "warning",
  problem: "destructive",
};

function Row({ group }: { group: BriefGroup }) {
  const open = openItems(group);
  return (
    <li className="px-4 py-3">
      <Link
        href={groupHref(group.id)}
        scroll={false}
        className="flex flex-col gap-0.5 rounded-md cc-link hover:text-primary"
      >
        <span className="flex items-baseline justify-between gap-2">
          <OverflowTip text={group.title} className="min-w-0 truncate text-sm font-medium text-foreground" />
          {group.last_at ? (
            <span className="shrink-0 text-[11px] text-muted-foreground">Last at {timeOf(group.last_at)}</span>
          ) : null}
        </span>
        <span className="text-xs text-muted-foreground">
          {messageCount(group.message_count)}, {peopleLine(group.people_count)}
          {open.length ? `, ${openLine(open.length)}` : ""}
        </span>
      </Link>
      {open.length ? (
        <ul className="mt-1.5 flex flex-col gap-1">
          {open.map((item) => (
            <li key={item.id} className="flex flex-wrap items-baseline gap-1.5">
              <Badge tone={TONES[item.kind]} size="md">
                {insightHeading(item.kind, item.state)}
              </Badge>
              {item.sure ? null : <Badge size="md">Maybe</Badge>}
              <Link
                href={groupHref(group.id, item.message_id)}
                scroll={false}
                className="min-w-0 text-xs text-foreground [overflow-wrap:anywhere] hover:underline"
              >
                {item.label}
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export default function DailyBrief({ first = "today" }: { first?: BriefDay }) {
  const [day, setDay] = useState<BriefDay>(first);
  const [answer, setAnswer] = useState<BriefAnswer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const late = useLate(loading);

  /** The number of the newest read. An older answer never replaces a newer one. */
  const newest = useRef(0);

  const read = useCallback(
    (which: BriefDay, signal?: AbortSignal) => {
      const { start, end } = dayWindow(which);
      const mine = ++newest.current;
      setLoading(true);
      setError(null);
      readDay(start, end, signal).then(
        (found) => {
          if (mine !== newest.current) return;
          setAnswer(toBrief(found));
          setLoading(false);
        },
        (err) => {
          if (isAbort(err) || mine !== newest.current) return;
          setAnswer(null);
          setError(asTeamChatError(err).message);
          setLoading(false);
        },
      );
    },
    [],
  );

  useEffect(() => {
    const stop = new AbortController();
    // The read sets the loading mark, and a new day starts a new read.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    read(day, stop.signal);
    return () => stop.abort();
  }, [day, read]);

  const { busy, quiet } = splitBrief(answer?.groups ?? []);
  const none = answer !== null && answer.groups.length === 0;

  return (
    <section aria-label="Daily brief" className="shrink-0 border-b border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-2">
        <div className="flex min-w-0 items-center gap-3">
          <h2 className="text-sm font-semibold text-foreground">Daily brief</h2>
          <Tabs
            variant="segmented"
            chrome="inline"
            tabs={BRIEF_DAYS.map((d) => ({ id: d.id, label: d.label }))}
            activeTab={day}
            onTabChange={(id) => {
              if (id === day) return;
              // The rows of the other day leave at once, so they never sit under the wrong tab.
              setAnswer(null);
              setDay(id as BriefDay);
            }}
          />
        </div>
        <Button
          variant="secondary"
          size="sm"
          icon="Sparkles"
          onClick={() => openAssistant({ text: summarizeText(day), fresh: true })}
        >
          Summarize with Mira
        </Button>
      </div>

      <div
        role="region"
        aria-label={`Daily brief for ${day}`}
        aria-busy={loading}
        className="max-h-[40vh] overflow-y-auto"
      >
        {error ? (
          <div role="alert" className="flex items-center gap-3 px-4 py-3 text-sm text-muted-foreground">
            <span className="min-w-0 flex-1">{error}</span>
            <Button variant="secondary" size="sm" loading={loading} onClick={() => read(day)}>
              Try again
            </Button>
          </div>
        ) : !answer ? (
          <div className="px-4 py-3">{late ? <SkeletonRows count={2} label="Loading the brief" /> : <div className="h-10" />}</div>
        ) : none ? (
          <p className="px-4 py-3 text-sm text-muted-foreground">No groups to show.</p>
        ) : (
          <ul className="divide-y divide-border">
            {busy.map((g) => (
              <Row key={g.id} group={g} />
            ))}
            {quiet.length ? (
              <li className="px-4 py-2 text-xs text-muted-foreground">{quietLine(quiet.length)}</li>
            ) : null}
          </ul>
        )}
      </div>
    </section>
  );
}
