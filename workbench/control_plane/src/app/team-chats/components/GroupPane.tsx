"use client";

/**
 * One group (TC-4): its header, the search inside it, and its tabs: what
 * happened in it (TC-5b), its messages, and its files (FILES-4b) when it has
 * one. The tab is in the address, so Back closes it. A person who is not on the list sees no tab.
 *
 * On a phone the header is the app's one bar, with the way back to the list.
 */

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { OverflowTip } from "@/components/ui/OverflowTip";

import { readFiles, type FilePage, type TeamChat } from "../lib/api";
import { SILENT_LINES } from "../lib/answers";
import { FileLoader } from "../lib/files";
import { whatIsKept, whoReads } from "../lib/words";
import GroupFiles from "./GroupFiles";
import GroupMenu, { type GroupAct } from "./GroupMenu";
import MessageThread, { type Target } from "./MessageThread";
import SearchResults, { MIN_WORDS } from "./SearchResults";
import WhatHappened from "./WhatHappened";

export const groupHref = (chatId: string, messageId?: string | null) =>
  messageId ? `/team-chats/${chatId}?message=${messageId}` : `/team-chats/${chatId}`;

/** The tabs that the address can hold. The messages are the bare address. */
export type GroupView = "messages" | "happened" | "files";

const viewHref = (chatId: string, view: Exclude<GroupView, "messages">) => `/team-chats/${chatId}?view=${view}`;

const TABS = [
  { id: "happened", label: "What happened" },
  { id: "messages", label: "Messages" },
];
const FILES_TAB = { id: "files", label: "Files" };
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
  view,
  filesOn,
  onAct,
  onGone,
}: {
  chat: TeamChat;
  /** The email of the person. */
  me: string;
  isMobile: boolean;
  /** The message of the address, or null. */
  messageId: string | null;
  /** The tab of the address. */
  view: GroupView;
  /** An admin, where Metorite keeps the photos and the files. */
  filesOn: boolean;
  /** An act of the menu, or undefined for a person who is no admin. */
  onAct?: (act: GroupAct) => void;
  onGone: () => void;
}) {
  const router = useRouter();
  const happened = view === "happened";
  const inFiles = view === "files";
  const [target, setTarget] = useState<Target>({ id: messageId, n: 0 });
  // The address can change while the group stays: a link to another message, or Back.
  const [seen, setSeen] = useState(messageId);
  // The other tab has no message in its address, and the messages keep their place under it.
  if (view === "messages" && seen !== messageId) {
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

  const [wasFiles, setWasFiles] = useState(inFiles);
  if (inFiles && !wasFiles) setWasFiles(true);

  // The bytes of the files live here, and they go with the group.
  const [loader] = useState(() => new FileLoader(chat.id));
  const gone = useRef(onGone);
  useEffect(() => {
    gone.current = onGone;
  });
  useEffect(() => {
    loader.whenGone(() => gone.current());
    return () => loader.close();
  }, [loader]);
  // An admin who is taken off the readers keeps this pane, and no photo of it.
  useEffect(() => {
    if (!chat.can_read) loader.close();
  }, [loader, chat.can_read]);

  // One read when the group opens says if it has a file. A link to WhatsApp says
  // nothing about that: the files can be off for the company.
  const [firstFiles, setFirstFiles] = useState<FilePage | null>(null);
  const canRead = chat.can_read;
  useEffect(() => {
    if (!canRead) return;
    const ctl = new AbortController();
    // With no answer no tab shows. The messages say what is wrong.
    readFiles(chat.id, null, null, ctl.signal).then(setFirstFiles, () => undefined);
    return () => ctl.abort();
  }, [chat.id, canRead]);
  const hasFiles = inFiles || wasFiles || (firstFiles?.files.length ?? 0) > 0;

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
          tabs={hasFiles ? [...TABS, FILES_TAB] : TABS}
          activeTab={view}
          panelId={PANEL}
          onTabChange={(id) => {
            setSearch(null);
            if (id === view) return;
            const href = id === "happened" || id === "files" ? viewHref(chat.id, id) : groupHref(chat.id, seen);
            router.push(href, { scroll: false });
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
          aria-labelledby={`${PANEL}-tab-${view}`}
          className="relative flex min-h-0 flex-1 flex-col"
        >
          {/* The messages stay under the results and the other tab, so they keep their place. */}
          <div className={`flex min-h-0 flex-1 flex-col ${showResults || view !== "messages" ? "invisible" : ""}`}>
            <MessageThread
              chat={chat}
              target={target}
              loader={loader}
              shown={!showResults && view === "messages"}
              onNewest={() => go(null)}
              onGone={onGone}
            />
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
          {wasFiles ? (
            <div className={`absolute inset-0 flex flex-col ${showResults || !inFiles ? "invisible" : ""}`}>
              <GroupFiles
                chatId={chat.id}
                loader={loader}
                first={firstFiles}
                shown={inFiles && !showResults}
                filesOn={filesOn}
                hrefOf={(id) => groupHref(chat.id, id)}
                onPick={openItem}
                onGone={onGone}
              />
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
