"use client";

/**
 * The tab "What happened" of one group (TC-5b, `team_chats.md` §6.2 and §7.7).
 *
 * The newest message comes first, and each item opens the list at its message.
 * The label is the model's. The person, the time and the quote come from the
 * message. The items live in the state of this component and nowhere else. A
 * group that the person may not read any more unmounts it (`onGone`).
 */

import { useEffect, useState } from "react";

import { ControlLink } from "@/components/ControlLink";
import { EmptyState } from "@/components/EmptyState";
import Badge, { type BadgeTone } from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";

import { asTeamChatError, closesGroup, isAbort, readInsights, type Insight } from "../lib/api";
import { NO_NAME, quoteOf } from "../lib/thread";
import { useLate } from "../lib/useLate";
import { NOTHING_HAPPENED, insightHeading, shortDate, timeOf, type InsightKind } from "../lib/words";

const TONES: Readonly<Record<InsightKind, BadgeTone>> = {
  decision: "success",
  promise: "info",
  question: "warning",
  problem: "destructive",
};

export default function WhatHappened({
  chatId,
  shown,
  hrefOf,
  onPick,
  onGone,
}: {
  chatId: string;
  /** The tab is on the screen. Each time that it comes back, it reads again. */
  shown: boolean;
  hrefOf: (messageId: string) => string;
  onPick: (messageId: string) => void;
  /** The person may not read this group any more. */
  onGone: () => void;
}) {
  const [items, setItems] = useState<Insight[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const late = useLate(shown && items === null && failure === null);

  useEffect(() => {
    if (!shown) return;
    const ctl = new AbortController();
    readInsights(chatId, ctl.signal)
      .then((found) => {
        setItems(found);
        setFailure(null);
      })
      .catch((err: unknown) => {
        if (isAbort(err)) return;
        const error = asTeamChatError(err);
        if (closesGroup(error)) onGone();
        else setFailure(error.message);
      });
    return () => ctl.abort();
    // `onGone` is a new function in each render, and it must not start a read.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatId, shown, attempt]);

  if (failure !== null) {
    return (
      <div role="alert" className="flex flex-col items-center gap-3 p-8 text-center">
        <p className="max-w-sm text-sm text-muted-foreground">{failure}</p>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => {
            setFailure(null);
            setAttempt((n) => n + 1);
          }}
        >
          Try again
        </Button>
      </div>
    );
  }
  if (items === null) return late ? <SkeletonRows className="p-4" count={4} label="Loading what happened" /> : null;
  if (items.length === 0) return <EmptyState icon="MessagesSquare" message={NOTHING_HAPPENED} />;
  return (
    <ul className="divide-y divide-border">
      {items.map((item) => (
        <li key={item.id}>
          <Item item={item} href={hrefOf(item.message_id)} onPick={() => onPick(item.message_id)} />
        </li>
      ))}
    </ul>
  );
}

export function Item({ item, href, onPick }: { item: Insight; href: string; onPick: () => void }) {
  const closed = item.state === "closed";
  const quote = quoteOf(item.body);
  return (
    <ControlLink
      href={href}
      onActivate={onPick}
      className="block px-4 py-3 text-left transition-colors hover:bg-secondary/50"
    >
      <span className="flex flex-wrap items-center gap-1.5">
        <Badge tone={closed ? "neutral" : TONES[item.kind]} size="md">
          {insightHeading(item.kind, item.state)}
        </Badge>
        {item.sure ? null : <Badge size="md">Maybe</Badge>}
        {closed ? <Badge size="md">Closed</Badge> : null}
      </span>
      <span className="mt-1.5 flex items-baseline justify-between gap-3 text-xs text-muted-foreground">
        <span className="min-w-0 truncate font-medium">{item.sender ?? NO_NAME}</span>
        <span className="shrink-0 text-[11px]">
          {shortDate(item.sent_at)}, {timeOf(item.sent_at)}
        </span>
      </span>
      <span className="mt-0.5 block text-sm text-foreground [overflow-wrap:anywhere]">{item.label}</span>
      {quote ? (
        <span className="mt-0.5 line-clamp-2 text-xs text-muted-foreground [overflow-wrap:anywhere]">
          “{quote}”
        </span>
      ) : null}
    </ControlLink>
  );
}
