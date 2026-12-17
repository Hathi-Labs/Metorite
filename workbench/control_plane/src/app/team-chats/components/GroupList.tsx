"use client";

/** The groups, newest first (TC-4). A group that an admin does not read is muted. */

import Link from "next/link";

import Icon from "@/components/Icon";
import { OverflowTip } from "@/components/ui/OverflowTip";

import type { TeamChat } from "../lib/api";
import { messageCount, shortDate } from "../lib/words";
import { groupHref } from "./GroupPane";

export default function GroupList({ chats, openId }: { chats: readonly TeamChat[]; openId: string | null }) {
  return (
    <ul className="divide-y divide-border">
      {chats.map((chat) => {
        const open = chat.id === openId;
        return (
          <li key={chat.id}>
            <Link
              href={groupHref(chat.id)}
              scroll={false}
              aria-current={open ? "page" : undefined}
              className={`flex flex-col gap-0.5 px-4 py-3 transition-colors cc-link ${
                open ? "bg-primary/10" : "hover:bg-secondary/50"
              }`}
            >
              <span className="flex items-baseline justify-between gap-2">
                <span
                  className={`flex min-w-0 items-center gap-1.5 text-sm font-medium ${
                    chat.can_read ? "text-foreground" : "text-muted-foreground"
                  }`}
                >
                  {chat.can_read ? null : <Icon name="Lock" size={12} className="shrink-0" aria-hidden />}
                  <OverflowTip text={chat.title} className="min-w-0 truncate" />
                </span>
                {chat.last_at ? (
                  <span className="shrink-0 text-[11px] text-muted-foreground">{shortDate(chat.last_at)}</span>
                ) : null}
              </span>
              <span className="text-xs text-muted-foreground">
                {chat.can_read ? messageCount(chat.message_count) : "You are not on the list for this group"}
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
