"use client";

/**
 * The tab "Files": all photos and files of one group (FILES-4b,
 * `team_chats.md` §7.15.8 items 8 to 10), by day, newest first.
 *
 * It stays under the messages once it was open, so Back finds its filter and
 * its place. The parts of a file are the ones of a message (`MessageFile.tsx`).
 */

import { useEffect, useRef, useState } from "react";

import { ControlLink } from "@/components/ControlLink";
import { EmptyState } from "@/components/EmptyState";
import FilterPills from "@/components/FilterPills";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";

import { asTeamChatError, closesGroup, isAbort, readFiles, type FilePage, type ListedFile } from "../lib/api";
import {
  FILTERS,
  addPage,
  endLine,
  fileDays,
  freshPage,
  fromLine,
  messageOf,
  type FileLoader,
  type FilterId,
} from "../lib/files";
import { useLate } from "../lib/useLate";
import MessageFile, { type FileWorld } from "./MessageFile";

export default function GroupFiles({
  chatId,
  loader,
  first,
  shown,
  filesOn,
  hrefOf,
  onPick,
  onGone,
}: {
  chatId: string;
  loader: FileLoader;
  /** The first page of All, which the pane read when the group opened. */
  first: FilePage | null;
  shown: boolean;
  /** The person is an admin, and Metorite keeps the files of an export. */
  filesOn: boolean;
  hrefOf: (messageId: string) => string;
  onPick: (messageId: string) => void;
  /** The person may not read this group any more. */
  onGone: () => void;
}) {
  const [filter, setFilter] = useState<FilterId>("all");
  const [page, setPage] = useState<FilePage | null>(first);
  const [failure, setFailure] = useState<string | null>(null);
  const [older, setOlder] = useState<"idle" | "busy" | "failed">("idle");
  const [attempt, setAttempt] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  /** The filter on the screen, for a page that comes back late. */
  const now = useRef(filter);
  const late = useLate(shown && page === null && failure === null);
  const kind = FILTERS.find((f) => f.id === filter)!.kind;

  useEffect(() => {
    now.current = filter;
    if (!shown) return;
    const ctl = new AbortController();
    readFiles(chatId, kind, null, ctl.signal)
      .then((found) => {
        setPage((cur) => freshPage(cur, found));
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
  }, [chatId, shown, filter, kind, attempt]);

  const readOlder = async () => {
    const last = page?.files.at(-1);
    if (!last || older === "busy") return;
    setOlder("busy");
    try {
      const found = await readFiles(chatId, kind, last.id);
      if (now.current !== filter) return;
      setPage((cur) => cur && addPage(cur, found));
      setOlder("idle");
    } catch (err) {
      const error = asTeamChatError(err);
      if (closesGroup(error)) onGone();
      else if (now.current !== filter) return;
      else if (error.code === "no_file") {
        // The last file of the list went, so no page starts after it. Read the list again.
        setPage(null);
        setOlder("idle");
        setAttempt((n) => n + 1);
        box.current?.scrollTo(0, 0);
      } else setOlder("failed");
    }
  };

  const world: FileWorld = { chatId, loader, root: box, shown };
  const goTo = (f: ListedFile) => (
    <ControlLink
      href={hrefOf(f.message_id)}
      onActivate={() => onPick(f.message_id)}
      aria-label={`Go to the message of ${fromLine(messageOf(f))}`}
      className="shrink-0 rounded-sm text-xs text-primary underline-offset-2 hover:underline"
    >
      Go to the message
    </ControlLink>
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <FilterPills
        label="Kinds of files"
        items={FILTERS.map(({ id, label }) => ({ id, label }))}
        activeId={filter}
        onChange={(id) => {
          if (id === filter) return;
          setFilter(id as FilterId);
          setPage(null);
          setFailure(null);
          setOlder("idle");
          box.current?.scrollTo(0, 0);
        }}
      />
      <div ref={box} className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <div className="mx-auto max-w-3xl px-4 pb-4">
          {failure !== null && page === null ? (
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
          ) : page === null ? (
            late ? <SkeletonRows className="py-4" count={4} label="Loading files" /> : null
          ) : page.files.length === 0 ? (
            <EmptyState
              icon="Files"
              message={filter === "all" ? "No files here yet." : "No files of this kind."}
              hint={filter === "all" ? endLine(filesOn) : undefined}
            />
          ) : (
            <>
              {fileDays(page.files).map((day) => (
                <section key={day.key} aria-label={day.label} className="pt-4">
                  <h3 className="pb-2 text-xs font-medium text-muted-foreground">{day.label}</h3>
                  {day.photos.length ? (
                    <ul className="grid grid-cols-2 gap-3 pb-3 sm:grid-cols-3">
                      {day.photos.map((f) => (
                        <li key={f.id} className="min-w-0">
                          <MessageFile world={world} message={messageOf(f)} file={f} fill />
                          <p className="[overflow-wrap:anywhere] pt-1 text-xs text-muted-foreground">{fromLine(messageOf(f))}</p>
                          {goTo(f)}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {day.rows.length ? (
                    <ul className="divide-y divide-border">
                      {day.rows.map((f) => (
                        <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                          <div className="min-w-0 max-w-full flex-1 basis-60">
                            <MessageFile world={world} message={messageOf(f)} file={f} />
                            <p className="[overflow-wrap:anywhere] pt-1 text-xs text-muted-foreground">{fromLine(messageOf(f))}</p>
                          </div>
                          {goTo(f)}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </section>
              ))}
              {page.more ? (
                <div className="flex flex-col items-center gap-1 pt-4">
                  {older === "failed" ? (
                    <p role="alert" className="text-xs text-destructive">
                      These files did not load.
                    </p>
                  ) : null}
                  <Button variant="secondary" size="sm" loading={older === "busy"} onClick={() => void readOlder()}>
                    {older === "failed" ? "Try again" : "Older files"}
                  </Button>
                </div>
              ) : filter === "all" ? (
                <p className="pt-6 text-center text-xs text-muted-foreground">{endLine(filesOn)}</p>
              ) : null}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
