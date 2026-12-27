"use client";

/**
 * The capture box of My Day (CC-1, `my_day_command_centre.md`, task 1968).
 *
 * The box sits under the greeting. It holds no flow of its own. It is the
 * door to the ONE capture flow of the task store, which Quick Capture also
 * uses (`QuickCapture.tsx`, mounted once for the whole app in `FocusSession`,
 * which the split's review opens):
 *
 *  - Enter files the text to the Inbox through the store's `captureLine`.
 *    Every capture lands as INBOX (D170). The box clears, and a toast says so.
 *  - Shift+Enter, or the "AI split" button, opens Quick Capture on the AI
 *    split of the text. The member confirms the items there, and they file
 *    through the store's `captureMany`.
 *  - A line that names a clock time for today ("call the bank at 3 pm") also
 *    sets a REAL reminder at that time, through `createReminder` as Quick
 *    Capture's "Remind me" does (`captureTime.ts`). A time block would need a
 *    task with a schedule, and the Inbox holds captures only. The toast offers
 *    Undo, and Undo removes the Inbox item and drops the reminder.
 *  - "N to sort · Sort now" opens To sort in Projects, where the clarify
 *    pass runs. The count is the summary read of Projects (`my/summary`),
 *    on the same cache key.
 *
 * The task store is not loaded on My Day (a load reads every task of the
 * member). So the first act loads it, once, as `completeFromHome` does.
 */
import { useEffect, useRef, useState } from "react";

import { CaptureLine } from "@/app/tasks/components/CaptureLine";
import { CaptureRows } from "@/app/tasks/components/CaptureRows";
import { useTaskStore } from "@/app/tasks/lib/taskStore";
import { useCaptureLine } from "@/app/tasks/lib/useCaptureLine";
import { browserTimeZone } from "@/app/tasks/lib/utils";
import { projectsApi, projectsKey, type NodeSummary } from "@/app/projects/lib/api";
import { myWorkEnabled } from "@/app/projects/lib/myWorkFlag";
import { useAccess } from "@/components/AccessProvider";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { createReminder, createdWords, REMINDER_TITLE_MAX } from "@/lib/reminderWrite";
import { gridZone, instantIso } from "@/lib/reminderClock";
import { useCachedResource } from "@/lib/useCachedResource";

import { captureToast, namedTimeToday, skippedTimeReason, type NamedTime } from "./captureTime";
import { runReminderAct } from "./reminderOpen";
import { productName } from "@/lib/brand";
import { TASK_WORDS, VIEW_TITLES } from "@/app/tasks/lib/viewTitles";

const TOAST_KEY = "my-day-capture";
const LOAD_FAILED = `${productName()} could not load ${VIEW_TITLES.inbox}. Try again.`;

let loading: Promise<void> | null = null;
/** Load the task store once. A demo store (no gateway) writes nothing, so it fails loudly. */
async function ensureLive(): Promise<void> {
  if (useTaskStore.getState().backend !== "live") {
    loading ??= useTaskStore
      .getState()
      .hydrate()
      .finally(() => {
        loading = null;
      });
    await loading;
  }
  if (useTaskStore.getState().backend !== "live") throw new Error(LOAD_FAILED);
}

/** A capture still in flight holds a local id. Undo waits for the server's id. */
async function settledCaptureIds(): Promise<string[]> {
  for (let i = 0; i < 30; i++) {
    const ids = useTaskStore.getState().lastCaptureIds;
    if (ids.length === 0 || !ids.some((id) => id.startsWith("local-"))) return ids;
    await new Promise((r) => setTimeout(r, 100));
  }
  return useTaskStore.getState().lastCaptureIds;
}

export default function MyDayCapture({ className = "" }: { className?: string }) {
  const { access, loading: accessLoading } = useAccess();
  const toast = useToast();
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const myWork = myWorkEnabled();
  const allowed = !accessLoading && (access.is_admin || access.features.includes("projects"));
  // Same cache key as the Projects page and My tasks: one request.
  const summary = useCachedResource<NodeSummary>(allowed ? projectsKey("my/summary") : null, () =>
    projectsApi.mySummary(),
  );
  const inbox = summary.data?.by_disposition?.inbox;
  const refreshCount = summary.refresh;

  // The AI split files from inside Quick Capture. When its box closes with new
  // captures, this box clears and says so.
  const splitting = useRef<{ text: string; before: string[] } | null>(null);
  const undoRef = useRef<() => Promise<void>>(async () => {});

  async function undoCapture(reminderId?: string) {
    const ids = await settledCaptureIds();
    if (ids.length) useTaskStore.getState().undoLastCapture();
    let words = "";
    if (reminderId) {
      const got = await runReminderAct(reminderId, "drop");
      if (!got.ok) words = got.words;
    }
    refreshCount();
    if (words) toast.show({ key: TOAST_KEY, variant: "error", title: "The reminder stays", description: words });
    else toast.show({ key: TOAST_KEY, title: "Undone" });
  }
  useEffect(() => {
    undoRef.current = () => undoCapture();
  });

  useEffect(
    () =>
      useTaskStore.subscribe((s) => {
        const open = splitting.current;
        if (!open || s.quickCaptureOpen) return;
        splitting.current = null;
        const made = s.lastCaptureIds.filter((id) => !open.before.includes(id));
        if (!made.length) return;
        setValue((v) => (v.trim() === open.text ? "" : v));
        refreshCount();
        toast.show({
          key: TOAST_KEY,
          title: `Added ${made.length} ${made.length === 1 ? "item" : "items"} to ${VIEW_TITLES.inbox}`,
          action: { label: "Undo", onClick: () => void undoRef.current() },
          timeout: 8000,
        });
      }),
    [refreshCount, toast],
  );

  // PF-3 — the shared line under the box, once the server has it on.
  const boxRef = useRef<HTMLDivElement>(null);
  const goes = useCaptureLine({ text: value, setText: setValue, ready: ensureLive });
  /** PF-3b — the lines of a paste, one row for each. */
  const [pasted, setPasted] = useState<string[] | null>(null);
  /** Counts the captures, so a late answer never puts its Undo over a newer capture. */
  const turn = useRef(0);

  if (!allowed) return null;

  async function file() {
    const text = value.trim();
    if (!text || busy) return;
    goes.dropPaste();
    setBusy(true);
    setError("");
    const mine = ++turn.current;
    // PF-3 — the filing waits for these words, so each way out must say them.
    let say: (note?: string) => void = () => {};
    try {
      await ensureLive();
      // A filing speaks through its own toast, with the reminder in it.
      const area = goes.on && goes.line.project?.kind === "area" ? goes.line.project.name : null;
      const filed = goes.on
        ? goes.file({ note: new Promise<string | undefined>((done) => { say = done; }) })
        : null;
      if (!filed) useTaskStore.getState().captureLine(text, { targets: [] });
      const now = new Date();
      const named: NamedTime | null = text.length <= REMINDER_TITLE_MAX ? namedTimeToday(text, now) : null;
      let reminderId: string | undefined;
      let reminderFailed: string | undefined;
      // A line that looks timed but got no reminder says so in the toast.
      const reminderSkipped = named ? undefined : (skippedTimeReason(text) ?? undefined);
      if (named) {
        const zone = gridZone(browserTimeZone());
        const got = await createReminder({ title: text, kind: "action", fireAt: instantIso(named.ms, zone), tz: zone });
        if (!got.ok) reminderFailed = got.words;
        else if (got.already) reminderFailed = createdWords(got, { ms: named.ms }, zone);
        else reminderId = got.id;
      }
      setValue("");
      refreshCount();
      const words = captureToast({ reminder: reminderId ? named! : undefined, reminderFailed, reminderSkipped });
      say(words.description);
      // The box is free again now. The words come when the capture has answered.
      void Promise.resolve(filed ?? ("kept" as const)).then((how) => {
        if (how === "filing") return;
        if (mine !== turn.current) {
          // A newer capture has the toast and its Undo. A reminder that was
          // not set must still be said.
          if (words.description) toast.show({ key: `${TOAST_KEY}-late`, title: words.description });
          return;
        }
        if (how === "failed") {
          // The store says that the capture failed, so there is nothing to undo
          // here. A reminder can still be set.
          if (words.description) toast.show({ key: TOAST_KEY, title: words.description });
          return;
        }
        toast.show({
          key: TOAST_KEY,
          ...words,
          ...(how === "filed" && area ? { title: `Added to ${area}` } : {}),
          action: { label: "Undo", onClick: () => void undoCapture(reminderId) },
          timeout: 8000,
        });
      });
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : `${productName()} could not file it. Try again.`);
    } finally {
      say();
      setBusy(false);
    }
  }

  async function split() {
    const text = value.trim();
    if (!text || busy) return;
    goes.dropPaste();
    setBusy(true);
    setError("");
    try {
      await ensureLive();
      splitting.current = { text, before: useTaskStore.getState().lastCaptureIds };
      useTaskStore.getState().openQuickCapture("sweep", text, false, true);
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : LOAD_FAILED);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={className} data-testid="my-day-capture">
      <div className="flex flex-wrap items-center gap-2">
        {/* A phone gives the field its own row. From sm it shares the row. */}
        <div ref={boxRef} className="w-full sm:min-w-48 sm:flex-1 sm:basis-0">
          <Input
            icon="Plus"
            inputSize="lg"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onFocus={() => void ensureLive().catch(() => {})}
            onKeyDown={(e) => {
              if (goes.onTab(e)) return;
              if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
              e.preventDefault();
              if (e.shiftKey) void split();
              else void file();
            }}
            onPaste={(e) =>
              goes.onPaste(e, (lines) => {
                setPasted(lines);
                setValue("");
              })
            }
            readOnly={pasted !== null}
            placeholder="Capture a task, a note or a reminder…"
            aria-label={goes.on ? "Capture on My Day" : `Capture on My Day to ${VIEW_TITLES.inbox}`}
            aria-describedby="my-day-capture-hint"
            enterKeyHint="send"
            className="w-full"
          />
        </div>
        <Button
          variant="ghost"
          size="md"
          icon="Sparkles"
          onClick={() => void split()}
          disabled={!value.trim() || busy}
          aria-label="Split with AI"
        >
          AI split
        </Button>
        <Button
          variant="secondary"
          size="md"
          icon="Inbox"
          href={myWork ? "/projects?app=my-inbox" : "/tasks"}
          data-testid="my-day-clarify"
        >
          {typeof inbox === "number" ? `${inbox} ${TASK_WORDS.toSort} · ${TASK_WORDS.sortNow}` : `${VIEW_TITLES.inbox} · ${TASK_WORDS.sortNow}`}
        </Button>
      </div>
      {pasted ? (
        <CaptureRows
          lines={pasted}
          className="mt-1.5"
          onFiled={(n, how) => {
            turn.current += 1;
            refreshCount();
            if (how === "filing") return;
            toast.show({
              key: TOAST_KEY,
              title: `Added ${n} ${n === 1 ? "task" : "tasks"}`,
              action: { label: "Undo", onClick: () => void undoCapture() },
              timeout: 8000,
            });
          }}
          onClose={() => {
            setPasted(null);
            requestAnimationFrame(() => boxRef.current?.querySelector("input")?.focus());
          }}
        />
      ) : goes.show ? (
        <CaptureLine control={goes} onDone={() => boxRef.current?.querySelector("input")?.focus()} className="mt-1.5" />
      ) : null}
      <p id="my-day-capture-hint" className="mt-1.5 hidden px-1 text-[11px] text-muted-foreground sm:block">
        {goes.on ? (value.trim() ? "" : "↵ adds it · ") : `↵ adds it to ${VIEW_TITLES.inbox} · `}⇧↵ splits it with AI · a time such as “at 3 pm” also sets a reminder
      </p>
      {error ? (
        <p role="alert" className="mt-1.5 px-1 text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
