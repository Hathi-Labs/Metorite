"use client";

/**
 * One group (TC-4): its header, the search inside it, and its two tabs. One is
 * its messages, and the other is what happened in it (TC-5b). The tab is in the
 * address, so Back closes it. A person who is not on the list sees no tab.
 *
 * On a phone the header is the app's one bar, with the way back to the list.
 */

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { OverflowTip } from "@/components/ui/OverflowTip";

import type { TeamChat } from "../lib/api";
import { SILENT_LINES } from "../lib/answers";
import { whatIsKept, whoReads } from "../lib/words";
import GroupMenu, { type GroupAct } from "./GroupMenu";
import MessageThread, { type Target } from "./MessageThread";
import SearchResults, { MIN_WORDS } from "./SearchResults";
import WhatHappened from "./WhatHappened";

export const groupHref = (chatId: string, messageId?: string | null) =>
  messageId ? `/team-chats/${chatId}?message=${messageId}` : `/team-chats/${chatId}`;

const happenedHref = (chatId: string) => `/team-chats/${chatId}?view=happened`;

const TABS = [
  { id: "happened", label: "What happened" },
  { id: "messages", label: "Messages" },
];
const PANEL = "team-chat-panel";

const BACK = { href: "/team-chats", label: "Back to the groups" };

/** The line under the name: what is kept, and who reads it (an admin sees that). */
function aboutLine(chat: TeamChat, me: string): string {
  const people = chat.readers?.filter((r) => r.active);
  return people ? `${whatIsKept(chat)} ${whoReads(people, me)}` : whatIsKept(chat);
}

export default function GroupPane({
  chat,
  me,
  isMobile,
  messageId,
  happened,
  onAct,
  onGone,
}: {
  chat: TeamChat;
  /** The email of the person. */
  me: string;
  isMobile: boolean;
  /** The message of the address, or null. */
  messageId: string | null;
  /** The tab "What happened" of the address. */
  happened: boolean;
  /** An act of the menu, or undefined for a person who is no admin. */
  onAct?: (act: GroupAct) => void;
  onGone: () => void;
}) {
  const router = useRouter();
  const [target, setTarget] = useState<Target>({ id: messageId, n: 0 });
  // The address can change while the group stays: a link to another message, or Back.
  const [seen, setSeen] = useState(messageId);
  // The other tab has no message in its address, and the messages keep their place under it.
  if (!happened && seen !== messageId) {
    setSeen(messageId);
    if (messageId !== target.id) setTarget({ id: messageId, n: target.n + 1 });
  }
  const go = (id: string | null) => {
    setTarget((t) => ({ id, n: t.n + 1 }));
    router.replace(groupHref(chat.id, id), { scroll: false });
  };

  /** Open the messages at the message of an item. Back comes back to the items. */
  const openItem = (id: string) => {
    setTarget((t) => ({ id, n: t.n + 1 }));
    router.push(groupHref(chat.id, id), { scroll: false });
  };
  // The items stay under the messages once they were open, so they keep their place too.
  const [wasHappened, setWasHappened] = useState(happened);
  if (happened && !wasHappened) setWasHappened(true);

  const [search, setSearch] = useState<{ words: string; results: boolean } | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const words = search?.words.trim().replace(/\s+/g, " ") ?? "";
  const showResults = search !== null && search.results && words.length > 0;

  const tools = (
    <>
      {chat.can_read ? (
        <Button
          variant="ghost"
          size="icon-sm"
          icon="Search"
          selected={search !== null}
          aria-label="Search this group"
          title="Search this group"
          onClick={() => setSearch((s) => (s ? null : { words: "", results: true }))}
        />
      ) : null}
      {onAct && chat.answers && !isMobile ? (
        <Button
          variant="ghost"
          size="sm"
          icon="Sparkles"
          title="Choose what Mira answers in this group"
          onClick={() => onAct("answers")}
        >
          {chat.answers === "off" ? "Mira's answers: off" : "Mira's answers: on"}
        </Button>
      ) : null}
      {onAct ? <GroupMenu onAct={onAct} answers={chat.answers !== undefined} /> : null}
    </>
  );

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      {isMobile ? (
        <>
          <AppTopBar compact back={BACK} title={chat.title} tools={tools} />
          <p className="shrink-0 border-b border-border px-4 py-2 text-xs text-muted-foreground">
            {aboutLine(chat, me)}
          </p>
        </>
      ) : (
        <header className="flex shrink-0 items-center gap-3 border-b border-border px-4 py-2">
          <div className="min-w-0 flex-1">
            <h2 className="min-w-0 text-sm font-medium text-foreground">
              <OverflowTip text={chat.title} className="block truncate" />
            </h2>
            <p className="text-xs text-muted-foreground">{aboutLine(chat, me)}</p>
          </div>
          <div className="flex shrink-0 items-center gap-1">{tools}</div>
        </header>
      )}

      {onAct && chat.answers && chat.answers !== "off" && chat.answers !== "on" ? (
        <div role="status" className="flex shrink-0 items-center gap-2 border-b border-border bg-warning/10 px-4 py-2">
          <Icon name="AlertTriangle" size={14} className="shrink-0 text-warning" aria-hidden />
          <p className="min-w-0 flex-1 text-xs text-foreground">{SILENT_LINES[chat.answers]}</p>
          {chat.answers === "waiting" || chat.answers === "paused" ? (
            <Button variant="secondary" size="sm" onClick={() => onAct("answers")}>
              {chat.answers === "waiting" ? "See who" : "Open"}
            </Button>
          ) : null}
        </div>
      ) : null}

      {chat.can_read ? (
        <Tabs
          variant="underline"
          tabs={TABS}
          activeTab={happened ? "happened" : "messages"}
          panelId={PANEL}
          onTabChange={(id) => {
            setSearch(null);
            if (happened === (id === "happened")) return;
            router.push(id === "happened" ? happenedHref(chat.id) : groupHref(chat.id, seen), { scroll: false });
          }}
        />
      ) : null}

      {search && chat.can_read ? (
        <div className="flex shrink-0 items-center gap-2 border-b border-border px-4 py-2">
          <Input
            ref={field}
            icon="Search"
            className="min-w-0 flex-1"
            placeholder="Search this group"
            aria-label="Search this group"
            autoComplete="off"
            autoFocus
            maxLength={200}
            value={search.words}
            onChange={(e) => setSearch({ words: e.target.value, results: true })}
            onKeyDown={(e) => {
              if (e.key === "Escape") setSearch(null);
            }}
          />
          {!search.results && words.length >= MIN_WORDS ? (
            <Button
              variant="secondary"
              size="sm"
              icon="ArrowLeft"
              onClick={() => setSearch({ words: search.words, results: true })}
            >
              Results
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="icon-sm"
            icon="X"
            aria-label="Close the search"
            onClick={() => setSearch(null)}
          />
        </div>
      ) : null}

      {chat.can_read ? (
        <div
          id={PANEL}
          role="tabpanel"
          aria-labelledby={`${PANEL}-tab-${happened ? "happened" : "messages"}`}
          className="relative flex min-h-0 flex-1 flex-col"
        >
          {/* The messages stay under the results and the other tab, so they keep their place. */}
          <div className={`flex min-h-0 flex-1 flex-col ${showResults || happened ? "invisible" : ""}`}>
            <MessageThread chat={chat} target={target} onNewest={() => go(null)} onGone={onGone} />
          </div>
          {wasHappened ? (
            <div className={`absolute inset-0 overflow-y-auto ${showResults || !happened ? "invisible" : ""}`}>
              <div className="mx-auto flex min-h-full max-w-3xl flex-col">
                <WhatHappened
                  chatId={chat.id}
                  shown={happened}
                  hrefOf={(id) => groupHref(chat.id, id)}
                  onPick={openItem}
                  onGone={onGone}
                />
              </div>
            </div>
          ) : null}
          {showResults ? (
            <div className="absolute inset-0 overflow-y-auto">
              <div className="mx-auto max-w-3xl">
                <SearchResults
                  chatId={chat.id}
                  words={words}
                  onGone={onGone}
                  onPick={(id) => {
                    setSearch((s) => s && { ...s, results: false });
                    go(id);
                  }}
                />
              </div>
            </div>
          ) : null}
        </div>
      ) : (
        <EmptyState
          icon="Lock"
          message="You are not on the list for this group."
          hint="Only the people on its list can read it."
          action={
            onAct ? { label: "Change who can read it", onClick: () => onAct("people") } : undefined
          }
        />
      )}
    </div>
  );
}

/** A group of the address that the person cannot read, or that is not here. */
export function NoGroup({ isMobile }: { isMobile: boolean }) {
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      {isMobile ? <AppTopBar compact back={BACK} title="Team chats" /> : null}
      <EmptyState
        icon="Lock"
        message="You cannot read this group."
        hint="It is not here any more, or you are not on its list. Ask an admin to add you."
      />
    </div>
  );
}
