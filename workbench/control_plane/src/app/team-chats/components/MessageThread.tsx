"use client";

/**
 * The messages of one group (TC-4, `team_chats.md` §7.5).
 *
 * It opens at the newest message, or at the message of a link. It reads older
 * pages while the person scrolls up, and the message on the screen does not
 * move. The rules are in `lib/thread.ts`.
 *
 * Privacy: the messages live in the state of this component and nowhere else.
 * A group that the person may not read any more unmounts it (`onGone`), and
 * the messages go with it.
 */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import ShowMore from "@/components/ui/ShowMore";
import { Skeleton } from "@/components/ui/Skeleton";
import { useFlash } from "@/components/useFlash";
import { categoricalAccent } from "@/lib/categorical";
import {
  attachStickToBottom,
  distanceFromBottom,
  isNearBottom,
  nearAfterScroll,
} from "@/lib/stickToBottom";

import { asTeamChatError, closesGroup, isAbort, readMessages, type ChatMessage, type TeamChat } from "../lib/api";
import {
  addNewer,
  addOlder,
  heldScrollTop,
  messageView,
  nearEnd,
  nearTop,
  threadItems,
  threadOf,
  type Thread,
} from "../lib/thread";
import { holeLine } from "../lib/connect";
import type { FileLoader } from "../lib/files";
import { splitLinks } from "../lib/links";
import { errorWords, timeOf } from "../lib/words";
import { useLate } from "../lib/useLate";
import MessageFile, { type FileWorld } from "./MessageFile";

/** The message to open at, or null for the newest. `n` makes each ask new. */
export interface Target {
  id: string | null;
  n: number;
}

type Way = "older" | "newer";
type Edge = "idle" | "busy" | "failed";

/** What the next layout does with the scroll position. */
type Landing =
  | { kind: "end" }
  | { kind: "hold"; scrollHeight: number }
  | { kind: "message"; id: string };

export default function MessageThread({
  chat,
  target,
  loader,
  shown: onTop,
  onNewest,
  onGone,
}: {
  chat: Pick<TeamChat, "id" | "title">;
  target: Target;
  /** The bytes of the files of this group. */
  loader: FileLoader;
  /** False while another tab or the results stand over the messages. No photo loads then. */
  shown: boolean;
  /** Open the newest messages. The parent clears the link from the address. */
  onNewest: () => void;
  /** The person may not read this group any more. */
  onGone: () => void;
}) {
  const [thread, setThread] = useState<Thread | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [edges, setEdges] = useState<Record<Way, Edge>>({ older: "idle", newer: "idle" });
  const [farUp, setFarUp] = useState(false);
  const [attempt, setAttempt] = useState(0);

  const box = useRef<HTMLDivElement>(null);
  const landing = useRef<Landing | null>(null);
  /** The thread on the screen, for the handlers that run between renders. */
  const shown = useRef<Thread | null>(null);
  /** Each new set of messages gets a number, so a page of an old set goes nowhere. */
  const set = useRef(0);
  const edge = useRef<Record<Way, Edge>>({ older: "idle", newer: "idle" });
  const gone = useRef(onGone);
  /** The person reads the newest message, so it stays in view (`lib/stickToBottom.ts`). */
  const atEnd = useRef(true);
  const lastTop = useRef(0);
  /** When the person last opened or folded a long message by hand. It keeps its place. */
  const toggledAt = useRef(-Infinity);
  const { flash, attach } = useFlash();
  const late = useLate(thread === null && failure === null);

  useEffect(() => {
    gone.current = onGone;
  });

  const files: FileWorld = { chatId: chat.id, loader, root: box, shown: onTop };

  const setEdge = useCallback((way: Way, value: Edge) => {
    edge.current = { ...edge.current, [way]: value };
    setEdges(edge.current);
  }, []);

  /** Put one message in the middle of the box, and mark it for a moment. */
  const showMessage = useCallback(
    (id: string) => {
      const el = box.current;
      const row = el?.querySelector<HTMLElement>(`[data-message="${CSS.escape(id)}"]`);
      if (!el || !row) return false;
      const a = el.getBoundingClientRect();
      const b = row.getBoundingClientRect();
      el.scrollTop += b.top - a.top - Math.max(0, (a.height - b.height) / 2);
      flash(id);
      return true;
    },
    [flash],
  );

  // ── Open the newest page, or the page around a message ───────────────────
  useEffect(() => {
    const ctl = new AbortController();
    const wanted = target.id;
    if (wanted !== null && shown.current?.messages.some((m) => m.id === wanted)) {
      showMessage(wanted);
      return;
    }
    const open = (id: string | null) =>
      readMessages(chat.id, id === null ? null : { around: id }, ctl.signal).then((page) => {
        set.current += 1;
        landing.current = id === null ? { kind: "end" } : { kind: "message", id };
        edge.current = { older: "idle", newer: "idle" };
        setEdges(edge.current);
        setFailure(null);
        setThread(threadOf(page));
      });
    open(wanted)
      .catch((err: unknown) => {
        // The message of a link went away. Say so, and open the newest ones.
        if (wanted === null || isAbort(err) || asTeamChatError(err).code !== "no_message") throw err;
        setNotice(errorWords("no_message"));
        return open(null);
      })
      .catch((err: unknown) => {
        if (isAbort(err)) return;
        const error = asTeamChatError(err);
        if (closesGroup(error)) gone.current();
        else setFailure(error.message);
      });
    return () => ctl.abort();
  }, [chat.id, target, attempt, showMessage]);

  // ── The next page, up or down ────────────────────────────────────────────
  const readMore = useCallback(
    async (way: Way) => {
      const now = shown.current;
      if (!now || edge.current[way] === "busy") return;
      const from = way === "older" ? now.messages[0] : now.messages[now.messages.length - 1];
      if (!from || !(way === "older" ? now.hasOlder : now.hasNewer)) return;
      const mine = set.current;
      setEdge(way, "busy");
      try {
        const page = await readMessages(
          chat.id,
          way === "older" ? { before: from.id } : { after: from.id },
        );
        if (mine !== set.current) return;
        if (way === "older" && box.current) {
          landing.current = { kind: "hold", scrollHeight: box.current.scrollHeight };
        }
        setThread((cur) => cur && (way === "older" ? addOlder(cur, page) : addNewer(cur, page)));
        setEdge(way, "idle");
      } catch (err) {
        if (mine !== set.current) return;
        const error = asTeamChatError(err);
        if (closesGroup(error)) gone.current();
        else if (error.code === "no_message" && way === "older") {
          // The oldest message on the screen is erased, and so are the ones before it.
          setThread((cur) => cur && { ...cur, hasOlder: false });
          setEdge(way, "idle");
        } else setEdge(way, "failed");
      }
    },
    [chat.id, setEdge],
  );

  /** Read the next page when an edge is near. A failed edge waits for "Try again". */
  const checkEdges = useCallback(() => {
    const el = box.current;
    const now = shown.current;
    if (!el || !now) return;
    if (now.hasOlder && edge.current.older === "idle" && nearTop(el)) void readMore("older");
    if (now.hasNewer && edge.current.newer === "idle" && nearEnd(el)) void readMore("newer");
    setFarUp(distanceFromBottom(el) > el.clientHeight);
  }, [readMore]);

  const onScroll = () => {
    const el = box.current;
    if (el) {
      atEnd.current = nearAfterScroll(atEnd.current, lastTop.current, el);
      lastTop.current = el.scrollTop;
    }
    checkEdges();
  };

  // The shell adds room for its Ask bar after the page opens, and a window
  // changes its size. The newest message stays in view then.
  const open = thread !== null;
  useEffect(() => {
    const el = box.current;
    if (!open || !el?.firstElementChild) return;
    return attachStickToBottom(el, el.firstElementChild, {
      getNearBottom: () => atEnd.current && shown.current?.hasNewer === false,
      setNearBottom: (near) => {
        atEnd.current = near;
      },
      lastManualToggleAt: () => toggledAt.current,
    });
  }, [open]);

  useLayoutEffect(() => {
    shown.current = thread;
    const el = box.current;
    const land = landing.current;
    landing.current = null;
    if (!el || !thread) return;
    if (land?.kind === "end") el.scrollTop = el.scrollHeight;
    else if (land?.kind === "message") showMessage(land.id);
    else if (land?.kind === "hold") {
      el.scrollTop = heldScrollTop(
        { scrollTop: el.scrollTop, scrollHeight: land.scrollHeight },
        el.scrollHeight,
      );
    }
    atEnd.current = isNearBottom(el);
    lastTop.current = el.scrollTop;
    checkEdges();
  }, [thread, showMessage, checkEdges]);

  const items = useMemo(() => threadItems(thread?.messages ?? [], undefined, thread?.holes), [thread]);

  if (failure !== null && thread === null) {
    return (
      <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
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
  if (thread === null) return <ThreadSkeleton show={late} />;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      {notice || failure ? (
        <div
          role="status"
          className="flex shrink-0 items-center gap-2 border-b border-border px-4 py-1.5 text-xs text-muted-foreground"
        >
          <span className="min-w-0 flex-1">{notice ?? failure}</span>
          <Button
            variant="ghost"
            size="icon-xs"
            icon="X"
            aria-label="Close this message"
            onClick={() => {
              setNotice(null);
              setFailure(null);
            }}
          />
        </div>
      ) : null}
      <div
        ref={box}
        onScroll={onScroll}
        tabIndex={0}
        role="region"
        aria-label={`Messages of ${chat.title}`}
        // The older pages go on top by hand, so the browser must not also hold the place.
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 [overflow-anchor:none] outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring"
      >
        <div
          className="mx-auto flex min-h-full max-w-3xl flex-col justify-end gap-3 py-4"
          onClickCapture={(e) => {
            if ((e.target as Element).closest("[data-show-more] button")) toggledAt.current = performance.now();
          }}
        >
          {thread.hasOlder ? <EdgeRow state={edges.older} onRetry={() => void readMore("older")} /> : null}
          {items.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">No messages here yet.</p>
          ) : null}
          {items.map((item) => {
            if (item.kind === "day") return <DayLine key={item.key} label={item.label} />;
            if (item.kind === "hole") return <HoleLine key={item.key} words={holeLine(item.hole, undefined, item.times)} />;
            if (item.kind === "note") {
              return (
                <div key={item.key} ref={attach(item.message.id)} data-message={item.message.id} className="rounded-md">
                  <p className="px-6 text-center text-[11px] text-muted-foreground [overflow-wrap:anywhere]">
                    {item.message.body}
                  </p>
                </div>
              );
            }
            return (
              <div key={item.key} className="flex flex-col gap-1">
                <p className={`truncate text-xs font-medium ${categoricalAccent(item.sender).text}`}>
                  {item.sender}
                </p>
                {item.messages.map((m) => (
                  <div key={m.id} ref={attach(m.id)} data-message={m.id} className="rounded-lg">
                    <Bubble message={m} files={files} />
                  </div>
                ))}
              </div>
            );
          })}
          {thread.hasNewer ? <EdgeRow state={edges.newer} onRetry={() => void readMore("newer")} /> : null}
        </div>
        {thread.hasNewer || farUp ? (
          // In the box, so it stands above the room that the box leaves for the Ask bar.
          <div className="pointer-events-none sticky bottom-3 flex h-0 items-end justify-center">
            {/* The button lets the ground through, so over a white photo it needs a ground of its own. */}
            <span className="pointer-events-auto flex rounded-full bg-card shadow-md">
              <Button
                variant="secondary"
                size="sm"
                icon="ArrowDown"
                onClick={() => {
                  if (thread.hasNewer) onNewest();
                  else if (box.current) box.current.scrollTop = box.current.scrollHeight;
                }}
              >
                Newest messages
              </Button>
            </span>
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** A text longer than this folds, with "Show all". */
const LONG_TEXT = 1_200;

function Bubble({ message, files }: { message: ChatMessage; files: FileWorld }) {
  const view = messageView(message);
  const file = message.kind === "media" ? message.file : null;
  const text = view.text ? (
    <span className="whitespace-pre-wrap text-sm text-foreground [overflow-wrap:anywhere]">
      {splitLinks(view.text).map((part, i) =>
        part.kind === "link" ? (
          <a
            key={i}
            href={part.href}
            target="_blank"
            rel="noopener noreferrer nofollow"
            className="cc-link break-all text-primary underline underline-offset-2"
          >
            {part.text}
          </a>
        ) : (
          part.text
        ),
      )}
    </span>
  ) : null;
  return (
    <div className="flow-root w-fit max-w-[88%] rounded-lg bg-muted px-3 py-1.5 sm:max-w-[75%]">
      {file ? (
        <MessageFile world={files} message={message} file={file} />
      ) : view.quiet ? (
        <span className="inline-flex max-w-full items-center gap-1.5 text-xs text-muted-foreground">
          {view.icon ? <Icon name={view.icon} size={14} className="shrink-0" aria-hidden /> : null}
          <span className="min-w-0 italic [overflow-wrap:anywhere]">{view.quiet}</span>
        </span>
      ) : null}
      {(file || view.quiet) && text ? <br /> : null}
      {view.text.length > LONG_TEXT ? <ShowMore>{text}</ShowMore> : text}
      <span className="float-right ml-3 mt-1 whitespace-nowrap text-[10px] text-muted-foreground">
        {message.edited ? "Edited, " : ""}
        {timeOf(message.sent_at)}
      </span>
    </div>
  );
}

function DayLine({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-3 pt-2 text-[11px] text-muted-foreground">
      <span className="h-px flex-1 bg-border" aria-hidden />
      <span>{label}</span>
      <span className="h-px flex-1 bg-border" aria-hidden />
    </div>
  );
}

/** Where messages may be missing. It says so quietly, in the place of the messages. */
function HoleLine({ words }: { words: string }) {
  return (
    <p className="flex items-center justify-center gap-1.5 px-6 text-center text-[11px] text-muted-foreground">
      <Icon name="CircleAlert" size={14} className="shrink-0" aria-hidden />
      <span className="min-w-0">{words}</span>
    </p>
  );
}

/** The row at an edge that has more messages. One height, so nothing moves. */
function EdgeRow({ state, onRetry }: { state: Edge; onRetry: () => void }) {
  return (
    <div className="flex h-8 shrink-0 items-center justify-center text-xs text-muted-foreground" role="status">
      {state === "failed" ? (
        <>
          <span className="mr-2">These messages did not load.</span>
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </>
      ) : state === "busy" ? (
        <Icon name="Loader2" size={14} className="animate-spin" aria-label="Loading messages" />
      ) : null}
    </div>
  );
}

/** The shape of a group that loads. It shows after a short wait only (M2). */
function ThreadSkeleton({ show }: { show: boolean }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col justify-end overflow-hidden px-4 py-4" role="status" aria-busy="true">
      <span className="sr-only">Loading messages</span>
      {show ? (
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-3">
          {["w-2/3", "w-1/3", "w-1/2", "w-3/5", "w-2/5"].map((w) => (
            <div key={w} className="flex flex-col gap-1.5">
              <Skeleton className="h-3 w-20" />
              <Skeleton className={`h-9 ${w}`} />
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
