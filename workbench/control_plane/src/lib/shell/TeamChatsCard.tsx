"use client";

/**
 * "From your team chats" on My Day (TC-6, `team_chats.md` §6.3).
 *
 * Three items at most, from the groups that this member may read. Each item
 * shows the group, the person, the time and the words that the person wrote.
 * **Make a task** asks for the title first, because the title can travel with
 * the task. **Not needed** hides the item for this member only.
 *
 * It shows in both layouts of My Day, and it draws NOTHING while it loads,
 * with no item and after a fault. It has no count, and it adds nothing to the
 * count of the page (D-TCH-10). It is no kind of the feed.
 *
 * ⚠️ It reads with a plain fetch and no cache (`teamChatItems.ts`). It reads
 * again when the member comes back to the tab, so a person who is taken off a
 * group loses the words without a reload.
 *
 * Fence: `teamChatsCard.test.tsx`.
 */
import { useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";

import { HomeCard, moveFocusAfterLeave } from "./HomeCard";
import {
  MAX_TASK_TITLE,
  fetchTeamChatItems,
  itemLine,
  messageHref,
  sendNotNeeded,
  sendTask,
  type TeamChatItem,
} from "./teamChatItems";

const FAILED = "That did not work. Try again.";
const TITLE_ID = "team-chat-task-title";
/** A thumb needs 44 px, whatever the look gives a small button. */
const TOUCH = "max-sm:min-h-11 pointer-coarse:min-h-11";

/** A copy of a record with one key set, or with it taken out. */
function keyed(from: Readonly<Record<string, string>>, id: string, value: string | null) {
  const next = { ...from };
  if (value === null) delete next[id];
  else next[id] = value;
  return next;
}

/** The card as drawn. No hook, so a test can read it. */
export function TeamChatsView({
  items,
  made,
  errors,
  now,
  onTask,
  onNotNeeded,
  className = "",
}: {
  items: readonly TeamChatItem[];
  /** The task of each item that the member made one from, by the item. */
  made: Readonly<Record<string, string>>;
  errors: Readonly<Record<string, string>>;
  now: Date | null;
  onTask: (item: TeamChatItem) => void;
  onNotNeeded: (item: TeamChatItem, from: HTMLElement) => void;
  className?: string;
}) {
  if (items.length === 0) return null;
  return (
    <HomeCard title="From your team chats" icon="MessagesSquare" testId="team-chats-card" className={className}>
      <ul className="flex flex-col divide-y divide-border">
        {items.map((item) => {
          const line = itemLine(item, now?.getTime() ?? null);
          return (
            <li key={item.id} className="px-2 py-3 first:pt-1 last:pb-1">
              {/* The acts stand at the right on a wide page, as a feed row draws them. */}
              <div className="lg:flex lg:items-center lg:gap-6">
                <div className="min-w-0 flex-1">
                  <p className="break-words text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">{line.kind}</span>
                    {` · ${line.rest}`}
                  </p>
                  <p className="mt-1 break-words text-sm font-medium text-foreground">{item.label}</p>
                  {item.body ? (
                    <blockquote className="mt-1.5 border-l-2 border-border pl-2.5">
                      <p className="line-clamp-2 break-words text-sm text-muted-foreground">{item.body}</p>
                    </blockquote>
                  ) : null}
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-1 sm:gap-2 lg:mt-0 lg:shrink-0 lg:flex-nowrap">
                  {made[item.id] ? (
                    <Button
                      href={`/projects?task=${made[item.id]}`}
                      variant="secondary"
                      size="sm"
                      icon="Check"
                      className={TOUCH}
                      data-row-act=""
                    >
                      Task made
                    </Button>
                  ) : (
                    <>
                      <Button
                        variant="secondary"
                        size="sm"
                        icon="Plus"
                        className={TOUCH}
                        data-row-act=""
                        aria-label={`Make a task: ${item.label}`}
                        onClick={() => onTask(item)}
                      >
                        Make a task
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        className={TOUCH}
                        data-row-act=""
                        aria-label={`Not needed: ${item.label}`}
                        onClick={(e) => onNotNeeded(item, e.currentTarget)}
                      >
                        Not needed
                      </Button>
                    </>
                  )}
                  <Button
                    href={messageHref(item)}
                    variant="ghost"
                    size="sm"
                    className={TOUCH}
                    aria-label={`Open message: ${item.label}`}
                  >
                    {/* The short word keeps the three acts on one line of a phone. */}
                    Open<span className="max-sm:hidden">message</span>
                  </Button>
                </div>
              </div>
              {errors[item.id] ? (
                <p role="alert" className="mt-1 text-xs text-destructive">
                  {errors[item.id]}
                </p>
              ) : null}
            </li>
          );
        })}
      </ul>
    </HomeCard>
  );
}

/** The title of the task, which the member confirms. */
export function TaskForm({
  label,
  onMake,
  onCancel,
}: {
  label: string;
  /** False when it did not work. */
  onMake: (title: string) => Promise<boolean>;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState(label);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const clean = title.trim();
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        if (!clean || busy) return;
        setBusy(true);
        setFailed(false);
        const ok = await onMake(clean);
        setBusy(false);
        setFailed(!ok);
      }}
    >
      <div className="space-y-2 px-3 py-3">
        <label htmlFor={TITLE_ID} className="block text-xs font-medium text-foreground">
          What to do
        </label>
        <Input
          id={TITLE_ID}
          value={title}
          maxLength={MAX_TASK_TITLE}
          onChange={(e) => setTitle(e.target.value)}
          aria-describedby="team-chat-task-note"
          className="w-full"
        />
        <p id="team-chat-task-note" className="text-xs text-muted-foreground">
          Only you see this task.
        </p>
        {failed ? (
          <p role="alert" className="text-xs text-destructive">
            {FAILED}
          </p>
        ) : null}
      </div>
      <div className="flex items-center justify-end gap-2 border-t border-border px-3 py-2">
        <Button type="button" variant="secondary" size="sm" className={TOUCH} onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" size="sm" className={TOUCH} loading={busy} disabled={!clean}>
          Make the task
        </Button>
      </div>
    </form>
  );
}

export default function TeamChatsCard({ now, className = "" }: { now: Date | null; className?: string }) {
  const [items, setItems] = useState<readonly TeamChatItem[]>([]);
  // The items that are off the list, also when an older read still holds one.
  const [hidden, setHidden] = useState<Readonly<Record<string, string>>>({});
  const [made, setMade] = useState<Readonly<Record<string, string>>>({});
  const [errors, setErrors] = useState<Readonly<Record<string, string>>>({});
  // The item stays while the dialog closes, so its words do not jump.
  const [ask, setAsk] = useState<{ item: TeamChatItem; open: boolean } | null>(null);

  useEffect(() => {
    let last: AbortController | undefined;
    const read = async () => {
      last?.abort();
      const mine = (last = new AbortController());
      const found = await fetchTeamChatItems(mine.signal);
      if (!mine.signal.aborted) setItems(found);
    };
    const back = () => {
      if (document.visibilityState === "visible") void read();
    };
    void read();
    document.addEventListener("visibilitychange", back);
    return () => {
      last?.abort();
      document.removeEventListener("visibilitychange", back);
    };
  }, []);

  const hide = (id: string, off: boolean) => setHidden((h) => keyed(h, id, off ? "1" : null));
  const close = () => setAsk((a) => a && { ...a, open: false });

  const notNeeded = async (item: TeamChatItem, from: HTMLElement) => {
    moveFocusAfterLeave(from);
    setErrors((e) => keyed(e, item.id, null));
    hide(item.id, true);
    if ((await sendNotNeeded(item.id)) === "failed") {
      hide(item.id, false);
      setErrors((e) => keyed(e, item.id, FAILED));
    }
  };

  const make = async (item: TeamChatItem, title: string): Promise<boolean> => {
    const got = await sendTask(item.id, title);
    if (got === "failed") return false;
    if (got === "gone") hide(item.id, true);
    else setMade((m) => keyed(m, item.id, got.taskId));
    setErrors((e) => keyed(e, item.id, null));
    close();
    return true;
  };

  return (
    <>
      <TeamChatsView
        items={items.filter((i) => !hidden[i.id])}
        made={made}
        errors={errors}
        now={now}
        onTask={(item) => setAsk({ item, open: true })}
        onNotNeeded={(item, from) => void notNeeded(item, from)}
        className={className}
      />
      {ask ? (
        <Modal
          open={ask.open}
          onClose={close}
          title="Make a task"
          icon="SquareCheck"
          size="sm"
          initialFocus={() => document.getElementById(TITLE_ID) ?? true}
        >
          <TaskForm
            key={ask.item.id}
            label={ask.item.label}
            onMake={(title) => make(ask.item, title)}
            onCancel={close}
          />
        </Modal>
      ) : null}
    </>
  );
}
