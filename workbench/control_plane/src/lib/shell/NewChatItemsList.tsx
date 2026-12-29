"use client";

/**
 * The list of open items in the empty state of a new chat (NDG-1,
 * `proactive_reach.md` §19.2). `newChatItems.ts` holds each rule, and this
 * file only draws. It reads nothing.
 */
import { useContext, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { PillNavigateContext } from "@/components/ui/EntityPill";

import { openAssistant } from "./assistant";
import { shellChatOn } from "./chatFlag";
import { feedAppIcon } from "./feed";
import type { NewChatItem, NewChatItems } from "./newChatItems";

// A finger gets a 44 px row with its reason. From `sm`, one line: the list
// shares a half screen with the greeting and the pills.
const ROW = "min-h-11 w-full min-w-0 rounded-lg px-2 py-1.5 text-left no-underline sm:min-h-8 sm:py-1";
const ROW_LAYOUT = "flex items-center gap-2.5";

function RowBody({ item }: { item: NewChatItem }) {
  return (
    <>
      <Icon name={feedAppIcon(item.app)} size={14} className="shrink-0 text-muted-foreground" />
      <span className="min-w-0 flex-1">
        <span data-ux="member" className="block truncate text-xs font-medium text-foreground">{item.title}</span>
        {item.why ? <span className="block truncate text-[11px] text-muted-foreground sm:hidden">{item.why}</span> : null}
      </span>
    </>
  );
}

function Row({ item, oneAssistant }: { item: NewChatItem; oneAssistant: boolean }) {
  // On a phone the dock gets out of the way first, as it does for a chat link.
  const before = useContext(PillNavigateContext);
  const shared = { variant: "ghost", size: "none", radius: "keep", layout: ROW_LAYOUT, className: ROW } as const;
  const chat = item.sessionId;
  // With the one assistant, a chat question opens where the member is, as the
  // "Open" of a finished run does (`RunSignals.tsx`). Else it is its own link.
  if (chat && oneAssistant) {
    return (
      <Button {...shared} onClick={() => openAssistant({ sessionId: chat })}>
        <RowBody item={item} />
      </Button>
    );
  }
  if (!item.href) {
    return (
      <div className={`${ROW} ${ROW_LAYOUT}`}>
        <RowBody item={item} />
      </div>
    );
  }
  return (
    <Button {...shared} href={item.href} onClick={() => before?.(item.href)}>
      <RowBody item={item} />
    </Button>
  );
}

export default function NewChatItemsList({ items }: { items: NewChatItems | null }) {
  const [oneAssistant] = useState(() => shellChatOn());
  if (!items) return null;
  return (
    <section
      aria-label="Needs you"
      data-new-chat-items=""
      className="w-full max-w-sm shrink-0 rounded-xl border border-border bg-card p-1 text-left animate-fade-in"
    >
      <h3 className="flex items-center justify-between px-2 py-1 text-[11px] font-semibold text-muted-foreground">
        <span>Needs you</span>
        <span data-new-chat-count="">{items.count}</span>
      </h3>
      <ul className="space-y-0.5">
        {items.rows.map((item) => (
          <li key={item.signalId}>
            <Row item={item} oneAssistant={oneAssistant} />
          </li>
        ))}
      </ul>
    </section>
  );
}
