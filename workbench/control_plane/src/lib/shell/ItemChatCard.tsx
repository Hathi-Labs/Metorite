"use client";

/**
 * NDG-4 (`proactive_reach.md` §19.1): the item, drawn in its own chat under the
 * first message. It is the My Day card (`FeedCard`), from the same feed read and
 * with the same acts. So an act here closes the item on My Day, and an act there
 * closes it here. The title and the acts open the source.
 *
 * The chat finds its card by the id of the first message (`FeedCard.chatRow`).
 * An item that closes while the chat is open leaves one line. An item that is
 * not in the feed draws nothing: the server says who closed it, at the next open.
 */
import { useContext, useState } from "react";

import Icon from "@/components/Icon";
import { PillNavigateContext } from "@/components/ui/EntityPill";

import { actRows, cardHidden, ITEM_ROW } from "./feed";
import { type Feed, FeedCard, useFeed } from "./FeedCard";

export const ITEM_CLOSED = "This item is closed.";

/**
 * Whether a message is the first message of the chat of an item. The id only picks a card of the
 * member's own feed, so a row that somebody else wrote shows nothing of another member. */
export const isItemRow = (messageId: string): boolean => ITEM_ROW.test(messageId);

/** The card, or the line. Pure of the read, so a test hands it a feed. */
export function ItemChatCardView({ rowId, feed }: { rowId: string; feed: Feed }) {
  const before = useContext(PillNavigateContext);
  const [closed, setClosed] = useState(false);
  const card = feed.answer?.cards.find((c) => c.chatRow === rowId);
  const off = !!card && (feed.hidden.has(card.signal_id) || cardHidden(card, feed.marked));
  // Undo brings the card back, and the line goes.
  if (card && off !== closed) setClosed(off);
  const show = !!card && !off;
  const line = off || (closed && !card);
  if (!show && !line) return null;
  return (
    // `data-feed` is the scope of `moveFocusAfterLeave`: after an act by key,
    // the focus goes from the card that leaves to the line that takes its place.
    <div data-feed="">
      <p
        role="status"
        tabIndex={-1}
        data-leave-focus=""
        data-item-chat-closed={line ? "" : undefined}
        className="my-2 flex items-center gap-1.5 rounded-sm text-xs text-muted-foreground outline-none empty:my-0 focus-visible:ring-2 focus-visible:ring-ring"
      >
        {line ? (
          <>
            <Icon name="Check" size={13} className="shrink-0" />
            {ITEM_CLOSED}
          </>
        ) : null}
      </p>
      {show ? (
        <div
          data-item-chat-card=""
          className="my-2 max-w-md"
          // On a phone the chat covers the page, so it folds before a link opens the source.
          onClickCapture={(e) => {
            const href = (e.target as Element).closest?.("a[href]")?.getAttribute("href");
            if (href) before?.(href);
          }}
        >
          <FeedCard
            card={card}
            nowMs={null}
            marked={feed.marked}
            error={card.acts.flatMap(actRows).map((r) => feed.errors[r]).find(Boolean)}
            onAct={(a, from) => feed.act(card, a, from)}
          />
        </div>
      ) : null}
    </div>
  );
}

/** `visible`: a chat that nobody sees reads no feed. */
export default function ItemChatCard({ rowId, visible }: { rowId: string; visible: boolean }) {
  const feed = useFeed(visible);
  return <ItemChatCardView rowId={rowId} feed={feed} />;
}
