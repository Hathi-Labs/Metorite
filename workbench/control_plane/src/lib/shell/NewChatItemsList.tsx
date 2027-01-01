"use client";

/**
 * The list of open items in the empty state of a new chat (NDG-1,
 * `proactive_reach.md` §19.2). `newChatItems.ts` holds each rule, and this
 * file draws the list. It holds no read: `useReadOnShow` only asks the chat's
 * own feed read again.
 */
import { useContext, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { PillNavigateContext } from "@/components/ui/EntityPill";
import { useOverflowTip } from "@/components/ui/OverflowTip";
import { useToast } from "@/components/ui/Toast";
import { isSecondPress } from "@/lib/repeatPress";

import { openAssistant } from "./assistant";
import { shellChatOn } from "./chatFlag";
import { feedAppIcon, GROUP_LABELS, tapIcon } from "./feed";
import { runAskAgain } from "./feedAskAgain";
import { openItemChat, useChatOpens } from "./itemChat";
import { newChatRowAct, type NewChatItem, type NewChatItems } from "./newChatItems";

// A finger gets a 44 px row with its reason. From `sm`, one line: the list
// shares a half screen with the greeting and the pills.
const ROW = "min-h-11 w-full min-w-0 rounded-lg px-2 py-1.5 text-left no-underline sm:min-h-8 sm:py-1";
const ROW_LAYOUT = "flex items-center gap-2.5";

/**
 * Read the feed again each time the list comes back on the screen, and each
 * time the page beside it changes. `over` is the page that the chat stands
 * over, or null while nobody can see the chat: the dock is closed, or only the
 * phone strip shows. The dock stays mounted in both, so with no read here the
 * list shows items that the member closed in another place.
 */
export function useReadOnShow(over: string | null, wanted: boolean, refresh: () => void): void {
  const was = useRef(over);
  useEffect(() => {
    if (over !== null && over !== was.current && wanted) refresh();
    was.current = over;
  }, [over, wanted, refresh]);
}

function RowBody({ item }: { item: NewChatItem }) {
  const { attachLabel, onPointerEnter, onPointerLeave, tip } = useOverflowTip(item.title);
  return (
    <>
      <Icon name={feedAppIcon(item.app)} size={14} className="shrink-0 text-muted-foreground" />
      <span className="min-w-0 flex-1">
        {/* A phone has no hover, so a long title takes two lines there. A wide row cuts it and has the tip. */}
        <span
          data-ux="member"
          ref={attachLabel}
          onPointerEnter={onPointerEnter}
          onPointerLeave={onPointerLeave}
          className="line-clamp-2 break-words text-xs font-medium text-foreground sm:block sm:truncate"
        >
          {item.title}
        </span>
        {tip}
        {/* The reason names the chat of a question, so two of them differ (WAIT-2). */}
        {item.why ? <span className={`block truncate text-xs text-muted-foreground ${item.sessionId ? "" : "sm:hidden"}`}>{item.why}</span> : null}
      </span>
    </>
  );
}

function Row({ item, oneAssistant }: { item: NewChatItem; oneAssistant: boolean }) {
  // On a phone the dock gets out of the way first, as it does for a chat link.
  const before = useContext(PillNavigateContext);
  const shared = { variant: "ghost", size: "none", radius: "keep", layout: ROW_LAYOUT, className: ROW } as const;
  const act = newChatRowAct(item, oneAssistant);
  const toast = useToast();
  const opens = useChatOpens(act && "item" in act ? act.item : "");
  if (act && "open" in act) {
    return (
      <Button {...shared} onClick={() => openAssistant({ sessionId: act.open })}>
        <RowBody item={item} />
      </Button>
    );
  }
  if (act && "item" in act) {
    return (
      <Button {...shared} data-new-chat-open-item="" loading={opens} onClick={() => void openItemChat(act.item, { toast: (spec) => void toast.show(spec) })}>
        <RowBody item={item} />
      </Button>
    );
  }
  if (!act) {
    return (
      <div className={`${ROW} ${ROW_LAYOUT}`}>
        <RowBody item={item} />
      </div>
    );
  }
  return (
    <Button {...shared} href={act.href} onClick={() => before?.(act.href)}>
      <RowBody item={item} />
    </Button>
  );
}

/** NDG-2: "Ask again" beside the row of a question that got too old. The row itself only opens the chat. */
function AskAgain({ of: { card, act } }: { of: NonNullable<NewChatItem["askAgain"]> }) {
  const toast = useToast();
  return (
    <Button
      variant="secondary"
      size="sm"
      icon={tapIcon(act)}
      className="mr-1 shrink-0"
      data-new-chat-ask-again=""
      aria-label={`${act.label}: ${card.chat ?? card.title}`}
      onClick={(e) => {
        if (isSecondPress(e)) return;
        // The chat of the question takes the place of this empty chat, so the list hides nothing itself.
        void runAskAgain(card, act, { overlay: () => {}, toast: (spec) => void toast.show(spec) });
      }}
    >
      {act.label}
    </Button>
  );
}

export default function NewChatItemsList({ items }: { items: NewChatItems | null }) {
  const [oneAssistant] = useState(() => shellChatOn());
  if (!items) return null;
  return (
    <section
      aria-label={GROUP_LABELS.needs_you}
      data-new-chat-items=""
      className="w-full max-w-sm shrink-0 rounded-xl border border-border bg-card p-1 text-left animate-fade-in"
    >
      <h3 className="flex items-center justify-between px-2 py-1 text-xs font-semibold text-muted-foreground">
        <span>{GROUP_LABELS.needs_you}</span>
        <span data-new-chat-count="">{items.count}</span>
      </h3>
      <ul className="space-y-0.5">
        {items.rows.map((item) => (
          <li key={item.signalId} className={item.askAgain ? "flex items-center" : undefined}>
            <Row item={item} oneAssistant={oneAssistant} />
            {item.askAgain ? <AskAgain of={item.askAgain} /> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
