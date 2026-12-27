"use client";

/**
 * The results of a search in one group (TC-4).
 *
 * The words live in the state of the pane. They go in the body of a POST, and
 * never in a URL, in a store of the browser or in a log (§7.5). An answer that
 * is older than the last words never shows (M17).
 */

import { useEffect, useState } from "react";

import { highlight } from "@/app/knowledge/lib/search";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";

import { asTeamChatError, closesGroup, isAbort, searchMessages, type ChatMessage, type FoundPage } from "../lib/api";
import { fileLabel } from "../lib/files";
import { NO_NAME, messageView, snippet } from "../lib/thread";
import { messageCount, shortDate, timeOf } from "../lib/words";
import { useLate } from "../lib/useLate";

/** The wait after the last key, in ms. */
const WAIT_MS = 300;
/** The fewest letters that start a search. */
export const MIN_WORDS = 2;

interface Answer {
  words: string;
  page: FoundPage;
}

export default function SearchResults({
  chatId,
  words,
  onPick,
  onGone,
}: {
  chatId: string;
  /** What the person typed, with no outer space. */
  words: string;
  onPick: (messageId: string) => void;
  onGone: () => void;
}) {
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [failure, setFailure] = useState<{ words: string; text: string } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [older, setOlder] = useState<"idle" | "busy" | "failed">("idle");

  const ready = words.length >= MIN_WORDS;
  const settled = answer?.words === words;
  const failed = failure?.words === words ? failure.text : null;
  const late = useLate(ready && !settled && !failed);

  useEffect(() => {
    if (!ready) return;
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      searchMessages(chatId, words, null, ctl.signal)
        .then((page) => {
          setAnswer({ words, page });
          setOlder("idle");
          setFailure(null);
        })
        .catch((err: unknown) => {
          if (isAbort(err)) return;
          const error = asTeamChatError(err);
          if (closesGroup(error)) onGone();
          else setFailure({ words, text: error.message });
        });
    }, WAIT_MS);
    return () => {
      clearTimeout(timer);
      ctl.abort();
    };
    // `onGone` is a new function in each render, and it must not start a search.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatId, words, ready, attempt]);

  async function readOlder(from: Answer) {
    const last = from.page.messages[from.page.messages.length - 1];
    if (!last || older === "busy") return;
    setOlder("busy");
    try {
      const page = await searchMessages(chatId, from.words, last.id);
      setAnswer((cur) =>
        cur?.words === from.words
          ? {
              words: cur.words,
              page: {
                messages: [
                  ...cur.page.messages,
                  ...page.messages.filter((m) => !cur.page.messages.some((h) => h.id === m.id)),
                ],
                read_back_to: page.read_back_to,
                more: page.more,
              },
            }
          : cur,
      );
      setOlder("idle");
    } catch (err) {
      const error = asTeamChatError(err);
      if (closesGroup(error)) onGone();
      else setOlder("failed");
    }
  }

  if (!ready) {
    return <p className="px-4 py-6 text-center text-sm text-muted-foreground">Type two letters or more.</p>;
  }
  if (failed) {
    return (
      <div role="alert" className="flex flex-col items-center gap-3 p-8 text-center">
        <p className="max-w-sm text-sm text-muted-foreground">{failed}</p>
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
  if (!answer) return late ? <SkeletonRows className="p-4" count={4} label="Searching" /> : null;

  const hits = answer.page.messages;
  const back = answer.page.read_back_to;
  return (
    <div className={settled ? undefined : "opacity-60"} aria-busy={!settled}>
      <p role="status" className="px-4 pt-3 text-xs text-muted-foreground">
        {hits.length === 0
          ? "No message has these words."
          : `${answer.page.more ? "The newest " : ""}${messageCount(hits.length)}.`}
        {back ? ` We read back to ${shortDate(back)}. Older messages are not in this search.` : ""}
      </p>
      <ul className="divide-y divide-border">
        {hits.map((m) => (
          <li key={m.id}>
            <Hit message={m} words={answer.words} onPick={() => onPick(m.id)} />
          </li>
        ))}
      </ul>
      {answer.page.more ? (
        <div className="flex flex-col items-center gap-1 p-4">
          {older === "failed" ? (
            <p role="alert" className="text-xs text-destructive">
              The older ones did not load.
            </p>
          ) : null}
          <Button
            variant="secondary"
            size="sm"
            loading={older === "busy"}
            onClick={() => void readOlder(answer)}
          >
            {older === "failed" ? "Try again" : "Show older ones"}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export function Hit({ message, words, onPick }: { message: ChatMessage; words: string; onPick: () => void }) {
  const view = messageView(message);
  const text = view.text
    ? snippet(view.text, words)
    : (view.quiet ?? (message.file ? fileLabel(message, message.file) : ""));
  return (
    <button
      type="button"
      onClick={onPick}
      className="w-full px-4 py-2.5 text-left transition-colors hover:bg-secondary/50"
    >
      <span className="flex items-baseline justify-between gap-3 text-xs">
        <span className="min-w-0 truncate font-medium text-muted-foreground">{message.sender ?? NO_NAME}</span>
        <span className="shrink-0 text-[11px] text-muted-foreground">
          {shortDate(message.sent_at)}, {timeOf(message.sent_at)}
        </span>
      </span>
      <span className="mt-0.5 block text-sm text-foreground [overflow-wrap:anywhere]">
        {highlight(text, words).map((part, i) =>
          part.match ? (
            <mark key={i} className="kb-search-mark">
              {part.text}
            </mark>
          ) : (
            <span key={i}>{part.text}</span>
          ),
        )}
      </span>
    </button>
  );
}
