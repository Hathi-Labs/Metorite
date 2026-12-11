"use client";

// CalendarView — the orchestrator for the timeboxing surface (Focus OS).
// Day/Week/Month grid + the Now/Next bar, the unscheduled rail, the AI planner
// panels and the daily rituals. This file owns state + the schedule mutations
// (all routed through the store's undoable applySchedule); the pieces live in
// ./calendar/* (TimeGrid, MonthGrid, UnscheduledRail, NowNextBar, PlanDayPanel,
// EndOfDayReview, ScheduleSheet, CalendarSettings) with shared geometry and
// formatters in ./calendar/shared. Focus Mode renders globally (FocusSession in
// AppShell). Specs: calendar_timeboxing.md, calendar_focus_os.md,
// calendar_ai_review.md.

import { usePhoneBar } from "@/lib/shell/phoneBarEvent";
import { useStartFocus } from "@/app/tasks/lib/focusStart";
import { AppTopBar } from "@/components/AppTopBar";
import Button from "@/components/ui/Button";
import { useViewMode } from "@/components/ViewModeProvider";
import Modal from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { useRouter } from "next/navigation";
import Icon from "@/components/Icon";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  apiGetDayState,
  apiSetDayState,
} from "@/app/tasks/lib/api";
import { useTaskStore } from "@/app/tasks/lib/taskStore";
import { MyTask } from "@/app/tasks/lib/types";
import {
  DEFAULT_BLOCK_MINS,
  startOfDay,
  addDays,
  sameDay,
  blocksForDay,
  firstFreeSlot,
  type Block,
} from "@/app/tasks/lib/scheduling";
import {
  dayKey,
  loadFocusPrefs,
  oneThingIdFor,
  saveFocusPrefs,
  toggleOneThing,
} from "@/app/tasks/lib/focusPrefs";
import {
  DAY_START_HOUR,
  DAY_END_HOUR,
  SOFT_CAPACITY_MINS,
  SNAP_MINS,
  HOUR_PX,
  addMonths,
  plannerCandidates,
  startOfMonthGrid,
  startOfWeek,
  useNow,
  type Mode,
  type OutcomeById,
} from "./components/shared";
import { StartupRitual } from "./components/StartupRitual";
import { NowNextBar } from "./components/NowNextBar";
import { EndOfDayReview } from "./components/EndOfDayReview";
import { ScheduleSheet } from "./components/ScheduleSheet";
import { PlanDayPanel } from "./components/PlanDayPanel";
import { CalendarSettings } from "./components/CalendarSettings";
import { CalendarConnectPrompt, CalendarConnectReturn } from "./components/CalendarConnections";
import type { ReturnNotice } from "./lib/calendarConnections";
import { TimeGrid } from "./components/TimeGrid";
import { MonthGrid } from "@/components/calendar/MonthGrid";
import { monthEventsForDay, openMonthEvent } from "./lib/gridAdapter";
import { UnscheduledRail } from "./components/UnscheduledRail";
import { CalendarDeepLink } from "./components/CalendarDeepLink";
import { scrollTopFor, type CalendarLink, type ClockTime } from "./lib/calendarLink";
import { ReminderFormModal, type ReminderFormValue } from "./components/ReminderFormModal";
import { RemindersPanel, RemindersSheetBody } from "./components/RemindersPanel";
import {
  createReminder,
  createdWords,
  moveBack,
  moveRefusal,
  moveReminder,
  gridZone,
  reminderChatPath,
  useReminders,
  wallInputs,
  whenText,
  type MoveBack,
  type ZonedTime,
} from "./lib/reminders";
import { calendarEventsOn } from "@/lib/shell/calendarEventsFlag";
import { ExternalSheet } from "./components/ExternalSheet";
import { NewInvites } from "./components/NewInvites";
import { useExternalEntries, visibleWindow } from "./lib/useExternalEntries";
import { NewEventModal } from "./components/NewEventModal";
import { useCreatedEvents } from "./lib/useCreatedEvents";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { changeConfirm, movePatch, movedView, type MeetingPatch } from "./lib/meetingChange";
import type { ExternalView } from "./lib/externalEntries";
import { defaultWhen } from "@/lib/reminderClock";
import { runReminderAct } from "@/lib/shell/reminderOpen";
import { ShellJob } from "@/lib/shell/doJob";
import { browserTimeZone } from "@/app/tasks/lib/utils";
import { dueDays } from "@/lib/taskCard";
import { zoneToSave } from "@/lib/shell/saveZone";
import { DESIGN_REFRESH } from "@/lib/designRefresh";

export function CalendarView() {
  const { isMobile } = useViewMode();
  const items = useTaskStore((s) => s.items);
  const projects = useTaskStore((s) => s.projects);
  const updateItem = useTaskStore((s) => s.updateItem);
  const applySchedule = useTaskStore((s) => s.applySchedule);
  const openSchedule = useTaskStore((s) => s.openSchedule);
  const requestDelete = useTaskStore((s) => s.requestDelete);
  const openFocus = useTaskStore((s) => s.openFocus);
  const quickDispose = useTaskStore((s) => s.quickDispose);
  const loadDone = useTaskStore((s) => s.loadDone);
  const settings = useTaskStore((s) => s.settings);
  const settingsLoaded = useTaskStore((s) => s.settingsLoaded);
  // ONE grid, like Google Calendar: it always renders the full 24 hours, so you
  // can view and schedule at any hour (no working-vs-24h toggle). The user's
  // WORKING HOURS aren't a wall — they're a soft zone: shaded on the grid, and
  // the default window the AI planner / auto-place fills. Direct manipulation
  // (tap a slot, drag, resize) works across all 24h.
  const workStart = settings.dayStartHour ?? DAY_START_HOUR;
  const workEnd = Math.max(workStart + 1, settings.dayEndHour ?? DAY_END_HOUR);
  const capacityTarget = settings.dailyCapacityMins ?? SOFT_CAPACITY_MINS;
  const energyWindows = settings.energyWindows ?? [];
  const updateSettings = useTaskStore((s) => s.updateSettings);
  const [mode, setMode] = useState<Mode>("day");
  const [anchor, setAnchor] = useState<Date>(() => startOfDay(new Date()));
  const [settingsOpen, setSettingsOpen] = useState(false);
  // CE-10c: what the calendar consent redirect said, shown in the settings sheet.
  const [connectNotice, setConnectNotice] = useState<ReturnNotice | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);
  const openConnectSettings = useCallback(() => setSettingsOpen(true), []);
  // The AI planner panel: "plan" fills free slots from unscheduled next actions;
  // "replan" reorganizes the rest of today's flexible blocks from now. null = shut.
  const [planMode, setPlanMode] = useState<null | "plan" | "replan">(null);
  const [reviewOpen, setReviewOpen] = useState(false);
  // Mobile / tap-to-schedule sheet. `at` set ⇒ a tapped slot (schedule at that
  // exact time); absent ⇒ opened from the FAB (auto-place into the first free
  // slot of `day`). The rail is desktop-only, so this is the phone path.
  const [sheet, setSheet] = useState<{ day: Date; at?: Date } | null>(null);

  // Reminders (WS-66 RM-5). A reminder is a point in time: it takes no
  // capacity and never enters the task store. `absent` (a 404 or a 403) draws
  // nothing at all: no pin, chip, panel, button or error (§9).
  const router = useRouter();
  const toast = useToast();
  const { list: remList, run: runReminder } = useReminders();
  const remShown = remList.status === "ready";
  // The grid draws on the browser's wall clock, so every reminder computation
  // uses the browser's zone. `settings.timezone` is "UTC" until settings load.
  const remZone = gridZone(browserTimeZone());
  // Google and Outlook events (CE-5a). Flag off: no read, an empty list.
  const [externalId, setExternalId] = useState<string | null>(null);
  const { views: read, note: externalNote, declined, refresh: readExternals, served: invitesServed } = useExternalEntries(
    mode === "month"
      ? visibleWindow(startOfMonthGrid(anchor), addDays(startOfMonthGrid(anchor), 42))
      : mode === "week"
        ? visibleWindow(startOfWeek(anchor), addDays(startOfWeek(anchor), 7))
        : visibleWindow(anchor, addDays(anchor, 1)),
  );
  // My own events (MEET-2): drawn at once, with the state of their send. The window of New event.
  const sayEvent = useCallback(
    (variant: "success" | "error", title: string) => toast.show({ key: "calendar-event", variant, title }),
    [toast],
  );
  const {
    views: externals,
    create: createEvent,
    retry: retryEvent,
    change: changeMeeting,
    cancel: cancelMeeting,
    preview: previewMeeting,
    unpreview: unpreviewMeeting,
  } = useCreatedEvents(read, readExternals, sayEvent);
  // MEET-3: the change window of a sent meeting, and the confirm of a drag.
  const [editMeeting, setEditMeeting] = useState<ExternalView | null>(null);
  const [moveAsk, setMoveAsk] = useState<{ view: ExternalView; patch: MeetingPatch } | null>(null);
  const [newEvent, setNewEvent] = useState<{ date: string; time: string } | null>(null);
  const eventsOffered = calendarEventsOn() && invitesServed;
  const openNewEvent = (at?: Date) =>
    setNewEvent(at ? wallInputs(at.getTime(), remZone) : defaultWhen(Date.now(), remZone));
  const copyCallLink = useCallback(
    async (url: string) => {
      try {
        await navigator.clipboard.writeText(url);
        sayEvent("success", "Link copied");
      } catch {
        sayEvent("error", "Could not copy the link. Open the event and copy it by hand.");
      }
    },
    [sayEvent],
  );
  const externalOpen = externalId ? externals.find((x) => x.id === externalId) : undefined;
  const [remForm, setRemForm] = useState<{ mode: "new"; title?: string } | { mode: "move"; id: string } | null>(null);
  // `/calendar?reminder=<id>` (RX-2): the Reminders panel marks this row.
  const [markReminder, setMarkReminder] = useState<string | null>(null);
  const [remSheet, setRemSheet] = useState(false);
  // The flag turned off (list "absent"): close the forms and the sheet.
  if (!remShown && remList.status === "absent" && (remForm || remSheet)) {
    setRemForm(null);
    setRemSheet(false);
  }
  const openReminder = (id: string) => router.push(reminderChatPath(id));
  const showWords = (variant: "success" | "error", title: string, action?: { label: string; onClick: () => void }) =>
    toast.show({ key: "calendar-reminder", variant, title, action });
  // A drag, an Alt+Arrow and "Move to…" all land here. A time at or before
  // now is refused, the rule of the form. A move of a scheduled reminder
  // offers Undo, which moves it back through `/reschedule` (`moveBack`).
  const moveReminderTo = async (id: string, to: ZonedTime): Promise<string | null> => {
    const refused = moveRefusal(to.ms, Date.now());
    if (refused) {
      showWords("error", refused);
      return refused;
    }
    const was = remList.rows.find((r) => r.id === id);
    const back = was ? moveBack(was, Date.now(), remZone) : null;
    const out = await runReminder(() => moveReminder(id, { fireAt: to.iso, tz: remZone }));
    if (!out.ok) {
      showWords("error", out.words);
      return out.words;
    }
    showWords(
      "success",
      `Moved to ${whenText(to.ms, remZone)}`,
      back ? { label: "Undo", onClick: () => void moveReminderBack(id, back) } : undefined,
    );
    return null;
  };
  // The Undo of a move. The old time may have passed while the toast showed.
  const moveReminderBack = async (id: string, back: MoveBack) => {
    const refused = moveRefusal(back.ms, Date.now());
    if (refused) return showWords("error", refused);
    const out = await runReminder(() => moveReminder(id, { fireAt: back.fireAt, tz: back.tz }));
    if (out.ok) showWords("success", `Moved back to ${whenText(back.ms, remZone)}`);
    else showWords("error", out.words);
  };
  // Done and Drop, and their Undo, go through the one client of `/resolve`
  // and `/reopen` (`runReminderAct`, shared with the chat chips). The toast
  // closes before its Undo runs, so the Undo shows its own result.
  const resolveReminderAs = async (id: string, action: "done" | "drop") => {
    const out = await runReminder(() => runReminderAct(id, action));
    if (!out.ok) return showWords("error", out.words);
    showWords("success", action === "done" ? "Reminder done" : "Reminder dropped", {
      label: "Undo",
      onClick: () => void reopenReminderAgain(id),
    });
  };
  const reopenReminderAgain = async (id: string) => {
    const out = await runReminder(() => runReminderAct(id, "undo"));
    if (out.ok) showWords("success", "The reminder is open again");
    else showWords("error", out.words);
  };
  const submitReminderForm = async (v: ReminderFormValue): Promise<string | null> => {
    if (!remForm) return null;
    if (remForm.mode === "move") {
      const words = await moveReminderTo(remForm.id, v.when);
      if (!words) setRemForm(null);
      return words;
    }
    const out = await runReminder(() =>
      createReminder({ title: v.title, kind: v.kind, fireAt: v.when.iso, tz: remZone }),
    );
    if (!out.ok) {
      showWords("error", out.words);
      return out.words;
    }
    showWords("success", createdWords(out, v.when, remZone));
    setRemForm(null);
    return null;
  };
  const moving = remForm?.mode === "move" ? remList.rows.find((r) => r.id === remForm.id) : undefined;
  // A link to one reminder: once the list is read, open the panel on it. A
  // phone opens the sheet. A reminder that is not in the open list (closed,
  // or not the member's) gets a plain toast, and nothing is marked. The mark
  // fades after a few seconds, so it never reads as a lasting selection.
  const linkedRow = markReminder ? remList.rows.find((r) => r.id === markReminder) : undefined;
  const linkedAnswered = !!markReminder && (remList.status === "ready" || remList.status === "absent");
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect -- the link is read once the list has answered */
    if (!markReminder || !linkedAnswered) return;
    if (!linkedRow) {
      if (remList.status === "ready") showWords("error", "That reminder is closed, or it is not yours.");
      setMarkReminder(null);
      return;
    }
    setAnchor(startOfDay(new Date(linkedRow.fireMs)));
    if (isMobile) setRemSheet(true);
    const fade = setTimeout(() => setMarkReminder(null), 6000);
    return () => clearTimeout(fade);
    /* eslint-enable react-hooks/set-state-in-effect */
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `showWords` is rebuilt each render and reads only the toast
  }, [markReminder, linkedAnswered, linkedRow?.id, isMobile]);
  // One live clock drives the now-line, the current-block ring and the Now/Next
  // countdowns so the whole surface ages in real time (30s tick).
  const now = useNow();
  // Focus Mode — the store-held session (F1): the room + its minimizable dock
  // live globally in AppShell now, so entering here survives navigation.
  // CC-4: the one start door. It also moves a to-do company task to In progress.
  const startFocusSession = useStartFocus();
  // Startup ritual (F0): the modal itself + the once-a-day offer banner. Both
  // resolve client-side from focusPrefs in an effect (localStorage isn't
  // available during SSR, and reading it in render would mismatch hydration).
  const [startupOpen, setStartupOpen] = useState(false);
  const [startupOffered, setStartupOffered] = useState(false);
  const [dayClosed, setDayClosed] = useState(false);
  // Today's ★ One Thing (per-day, prefs-backed). Re-read on the clock tick so
  // midnight rolls it over without a reload.
  const [oneThingId, setOneThingId] = useState<string | null>(null);
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect -- prefs live in
       localStorage (client-only); reading them in render would mismatch the
       SSR hydration, so they resolve here on mount + the clock tick. */
    const prefs = loadFocusPrefs();
    setOneThingId(oneThingIdFor(new Date(), prefs));
    setStartupOffered(prefs.startupDoneOn !== dayKey());
    setDayClosed(prefs.dayClosedOn === dayKey());
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [now]);
  // A link to a day and a time (WS-58 MD-3a, `/calendar?date=&at=`): the
  // reader below hands it here. It opens the day view on that day, and the
  // grid scrolls to the link's time. A bad part of the link is already gone
  // (`lib/calendarLink.ts`), so a bad date opens today.
  const [jumpAt, setJumpAt] = useState<ClockTime | null>(null);
  const openLink = useCallback((link: CalendarLink) => {
    setAnchor(link.date ?? startOfDay(new Date()));
    setMode("day");
    setJumpAt(link.at);
    setMarkReminder(link.reminder);
  }, []);
  // A change by hand ends the link's time, so day → week → day lands on the
  // current hour again, as it does with no link (MD-3a review). With no link
  // `jumpAt` is already null, and the set changes nothing.
  const pickMode = (m: Mode) => {
    setJumpAt(null);
    setMode(m);
  };
  const pickAnchor = (d: Date) => {
    setJumpAt(null);
    setAnchor(d);
  };
  // The 24h grid is tall, so on open (and when switching to day/week) scroll to
  // ~1h before the current time — you land where the action is, not at midnight.
  // A link's time wins over the current time.
  const gridScrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (mode === "month") return;
    const el = gridScrollRef.current;
    if (!el) return;
    const h = new Date().getHours();
    el.scrollTop = jumpAt ? scrollTopFor(jumpAt) : Math.max(0, (h - 1) * HOUR_PX);
  }, [mode, jumpAt]);
  const handleToggleOneThing = (id: string) => {
    const prev = oneThingIdFor(new Date());
    toggleOneThing(new Date(), id);
    const nextId = prev === id ? null : id;
    setOneThingId(nextId);
    // Sync to the server so the AI planner / chat agent / digest see it, and it
    // follows the user across devices. Best-effort — the local cache already
    // reflects it; a transient failure reconciles on next load.
    void apiSetDayState(dayKey(new Date()), { oneThingId: nextId ?? "" }).catch(
      () => {},
    );
  };
  // Hydrate the ★ One Thing from the server once on open (server is the source
  // of truth; reconcile the local cache so a cross-device change is reflected).
  useEffect(() => {
    let alive = true;
    void apiGetDayState(dayKey(new Date()))
      .then((s) => {
        if (!alive) return;
        const localId = oneThingIdFor(new Date());
        if (s.oneThingId && s.oneThingId !== localId) {
          saveFocusPrefs({
            oneThing: { date: dayKey(new Date()), itemId: s.oneThingId },
          });
          setOneThingId(s.oneThingId);
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
    // once per mount — the clock-tick effect handles midnight rollover
  }, []);
  const oneThingItem = items.find((i) => i.id === oneThingId) ?? null;

  // project outcome lookup — the outcome ribbon on blocks (§4.7).
  const outcomeById: OutcomeById = useMemo(
    () => new Map(projects.map((p) => [p.id, p.outcome])),
    [projects],
  );

  // Persist the user's real IANA timezone so the server-side nightly roll-over
  // computes their local-day boundary correctly (defaults to UTC otherwise).
  // RX-7: only when the saved zone is unset or the "UTC" default (`zoneToSave`,
  // the shell's one rule), and only once the saved settings were read. A zone
  // the member chose in the settings below stays.
  useEffect(() => {
    if (!settingsLoaded) return;
    const tz = browserTimeZone();
    const zone = zoneToSave(settings.timezone, tz);
    if (zone) void updateSettings({ timezone: zone });
  }, [settingsLoaded, settings.timezone, updateSettings]);

  // Pull DONE tasks into the store so COMPLETED time-blocks stay on the grid
  // (they're excluded from the normal hydrate). Keeps the sense of progress.
  useEffect(() => {
    void loadDone();
  }, [loadDone]);

  // Unscheduled, schedulable next actions: mine, NEXT, no block yet, and not
  // a parent with open steps of mine (D-PM-38 S4 — the steps are what I
  // schedule). The gateway planner reads the same rule (`plannerCandidates`).
  const unscheduled = useMemo(() => plannerCandidates(items), [items]);

  // The phone bar (MOB-12): Today, Schedule and Reminders. The bar holds what
  // the floating button and the top bell held. Month has no time to place a
  // task in, and a closed reminders flag draws no list. Reminders hides only
  // when the flag is off ("absent"). While the list loads the tab stays, so
  // the bar does not reflow, and its sheet shows a loading row.
  usePhoneBar({
    hide: [...(mode === "month" ? ["calendar-schedule"] : []), ...(remList.status === "absent" ? ["calendar-reminders"] : [])],
    counts: { "calendar-schedule": unscheduled.length, "calendar-reminders": remList.total },
  });
  useEffect(() => {
    const h = (e: Event) => {
      const tab = (e as CustomEvent<string>).detail;
      if (tab === "calendar-today") pickAnchor(startOfDay(new Date()));
      else if (tab === "calendar-schedule") setSheet({ day: mode === "week" ? startOfWeek(anchor) : anchor });
      else if (tab === "calendar-reminders" && remList.status !== "absent") setRemSheet(true);
    };
    window.addEventListener("cc-mobile-nav", h);
    return () => window.removeEventListener("cc-mobile-nav", h);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `pickAnchor` only sets state
  }, [mode, anchor, remList.status]);

  // Deadline radar: unscheduled next actions with a due date approaching (≤14d)
  // — the ones most likely to slip because they were never timeboxed.
  const dueSoon = useMemo(() => {
    // eslint-disable-next-line react-hooks/purity
    const nowMs = Date.now();
    const horizon = nowMs + 14 * 86400000;
    // Whole local days by RX-5's rule (`dueDays`): 0 is today, a negative
    // count is overdue. A rounded-up count of hours called a task due tonight
    // "due tomorrow", and a task three weeks late "due today".
    return unscheduled
      .filter((i) => i.dueAt && new Date(i.dueAt).getTime() <= horizon)
      .map((i) => ({ item: i, days: dueDays(i.dueAt, nowMs) ?? 0 }))
      .sort((a, b) => a.days - b.days);
  }, [unscheduled]);

  // Completed blocks on the focused day — the "done today" tally (progress).
  const doneStats = useMemo(() => {
    const done = blocksForDay(items, anchor).filter(
      (b) => b.item.disposition === "DONE",
    );
    return {
      count: done.length,
      mins: done.reduce(
        (n, b) => n + (b.end.getTime() - b.start.getTime()) / 60000,
        0,
      ),
    };
  }, [items, anchor]);

  // Every scheduling mutation goes through applySchedule so it lands in the
  // undo toast — a mis-drag or stray unschedule is always one tap from safe.
  // Without `at`, the task lands in the day's FIRST FREE SLOT (from now, when
  // the day is today). An already-scheduled item keeps its block length and
  // its own old block never counts as "busy".
  const schedule = (item: MyTask, day: Date, at?: Date, label = "Scheduled") => {
    const blockMins =
      item.scheduledStart && item.scheduledEnd
        ? Math.max(
            SNAP_MINS,
            Math.round(
              (new Date(item.scheduledEnd).getTime() -
                new Date(item.scheduledStart).getTime()) /
                60000,
            ),
          )
        : undefined;
    const mins = blockMins ?? item.timeEstimateMins ?? DEFAULT_BLOCK_MINS;
    const start =
      at ??
      firstFreeSlot(
        blocksForDay(items, day).filter((b) => b.item.id !== item.id),
        day,
        mins,
        workStart,
        workEnd,
      );
    const end = new Date(start.getTime() + mins * 60000);
    applySchedule(label, [
      {
        id: item.id,
        patch: {
          scheduledStart: start.toISOString(),
          scheduledEnd: end.toISOString(),
        },
      },
    ]);
  };
  // "Move to next free slot" — the one-gesture fix for an overdue block (and
  // the menu's home for the old Timebox-into-first-slot behavior).
  const moveToNextFree = (item: MyTask) =>
    schedule(item, startOfDay(new Date()), undefined, "Moved to next free slot");
  const unschedule = (item: MyTask) =>
    applySchedule("Removed from calendar", [
      { id: item.id, patch: { scheduledStart: "", scheduledEnd: "" } },
    ]);
  // Move/resize a block to an exact start+end (drag-drop + resize commit here).
  const reschedule = (
    id: string,
    start: Date,
    end: Date,
    label = "Moved block",
  ) =>
    applySchedule(label, [
      {
        id,
        patch: {
          scheduledStart: start.toISOString(),
          scheduledEnd: end.toISOString(),
        },
      },
    ]);

  // Focus timer: stamp when you actually START a block (clears any prior end so
  // it re-times cleanly). Actual work-time = actualEnd − actualStart.
  const startFocus = (item: MyTask) =>
    updateItem(item.id, { actualStart: new Date().toISOString(), actualEnd: "" });

  // Complete/uncomplete a block. Finishing a STARTED (timed) session stamps
  // actualEnd = now so planned-vs-actual is captured; reopening clears it.
  const completeBlock = (item: MyTask) => {
    const toDone = item.disposition !== "DONE";
    if (toDone) {
      if (item.actualStart && !item.actualEnd)
        updateItem(item.id, { actualEnd: new Date().toISOString() });
    } else if (item.actualEnd) {
      updateItem(item.id, { actualEnd: "" });
    }
    quickDispose(item.id, toDone ? "DONE" : "NEXT");
  };

  // Overdue = a past time-block whose task isn't done → offer a one-click
  // roll-over into today's open slots (the "fell behind → stale plan" failure).
  // The list itself feeds the startup ritual's carry-forward step.
  const overdueItems = useMemo(() => {
    // Real wall-clock is intentional here — the calendar is a live surface.
    // (Every task surface reads the real clock now; the frozen demo constant
    // this comment used to contrast against is gone.)
    // eslint-disable-next-line react-hooks/purity
    const nowMs = Date.now();
    return items.filter(
      (i) =>
        i.scheduledStart &&
        i.scheduledEnd &&
        i.disposition !== "DONE" &&
        new Date(i.scheduledEnd).getTime() < nowMs,
    );
  }, [items]);
  const overdueCount = overdueItems.length;

  // Leverage meter (80/20): of the focused day's booked focus-time, how much
  // sits on leveraged/important work (the ★ One Thing always counts — it IS
  // the 20%). Rendered beside the capacity meter.
  const leverageStats = useMemo(() => {
    const blocks = blocksForDay(items, anchor);
    const mins = (b: Block) => (b.end.getTime() - b.start.getTime()) / 60000;
    const total = blocks.reduce((n, b) => n + mins(b), 0);
    const lev = blocks
      .filter(
        (b) => b.item.leveraged || b.item.important || b.item.id === oneThingId,
      )
      .reduce((n, b) => n + mins(b), 0);
    return { totalMins: total, leveragedMins: lev };
  }, [items, anchor, oneThingId]);

  // Is there anything left to reorganize today? "Replan the rest of my day" only
  // makes sense with ≥1 flexible, not-done block still ahead (end ≥ now) — a
  // fixed meeting or a finished block isn't movable, so it wouldn't offer this.
  // "Fit what's left" is offered whenever there's ≥1 movable block ANYWHERE on
  // today (flexible + not done) — including ones whose time already slipped past
  // earlier today, since Fit sweeps those forward into the time remaining.
  const canReplan = useMemo(() => {
    return items.some(
      (i) =>
        i.scheduledStart &&
        i.disposition !== "DONE" &&
        (i.flexible ?? true) &&
        sameDay(new Date(i.scheduledStart), now),
    );
  }, [items, now]);

  // Anything scheduled today (done or not) → an end-of-day review has something
  // to reflect on. Independent of the browsed day (the review is about today).
  const hasTodayActivity = useMemo(
    () =>
      items.some(
        (i) => i.scheduledStart && sameDay(new Date(i.scheduledStart), now),
      ),
    [items, now],
  );

  // Roll-over now RETURNS unfinished tasks to the unscheduled list (clears their
  // schedule) instead of auto-cramming them onto today — you re-plan them
  // deliberately (drag, or Rebuild my day). Instant + undoable; they land in the
  // rail. (The nightly auto-return does the same server-side.)
  const rollOver = () => {
    if (!overdueItems.length) return;
    applySchedule(
      `Moved ${overdueItems.length} unfinished task${overdueItems.length === 1 ? "" : "s"} to your list`,
      overdueItems.map((i) => ({
        id: i.id,
        patch: { scheduledStart: "", scheduledEnd: "" },
      })),
    );
  };

  const step = (dir: 1 | -1) =>
    pickAnchor(
      mode === "month"
        ? addMonths(anchor, dir)
        : addDays(anchor, dir * (mode === "week" ? 7 : 1)),
    );

  const title =
    mode === "month"
      ? anchor.toLocaleDateString(undefined, { month: "long", year: "numeric" })
      : mode === "week"
        ? `Week of ${startOfWeek(anchor).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`
        : anchor.toLocaleDateString(undefined, {
            weekday: "long",
            month: "long",
            day: "numeric",
          });

  const days =
    mode === "week"
      ? Array.from({ length: 7 }, (_, i) => addDays(startOfWeek(anchor), i))
      : [anchor];

  // Back, Today and on. One group. On a phone the bottom bar holds Today, so
  // the arrows stay and Today leaves.
  const dayNav = (
    <div className="flex items-center gap-0.5">
      <Button variant="ghost" size="icon-xs" radius="keep" layout="" type="button" aria-label="Previous" onClick={() => step(-1)} className="rounded-md">
        <Icon name="ChevronLeft" className="h-4 w-4" />
      </Button>
      {/* On a phone the bar's Today tab holds it (MOB-12). */}
      {!isMobile && (
        <Button variant="ghost" size="none" radius="keep" layout="" type="button" onClick={() => pickAnchor(startOfDay(new Date()))} className="rounded-md px-2 py-1 text-xs">
          Today
        </Button>
      )}
      <Button variant="ghost" size="icon-xs" radius="keep" layout="" type="button" aria-label="Next" onClick={() => step(1)} className="rounded-md">
        <Icon name="ChevronRight" className="h-4 w-4" />
      </Button>
    </div>
  );

  // The day's tools: due soon, the rituals, the planner, the settings and
  // the mode switch. The settings popover anchors to the box that holds them.
  // Due soon, Start day, Review and "Fit what's left" show their words from
  // 2xl only, so the common 1280 to 1440 case stays one clean row with every
  // tool up. Each keeps its icon, its aria-label and its title. Narrower than
  // that, the app bar wraps its tools to a second line (`AppTopBar`).
  const dayTools = (
    <>
      {dueSoon.length > 0 && (
        <span
          title={`${dueSoon.length} unscheduled task(s) due within 2 weeks`}
          className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-warning/15 px-2 py-0.5 text-[11px] font-medium text-warning"
        >
          <Icon name="AlertTriangle" className="h-3 w-3" />
          {dueSoon.length}
          <span className="sr-only 2xl:not-sr-only">due soon</span>
        </span>
      )}
      {/* (Re)start the day — the ritual is never locked out: skipped the
          morning banner, or want to re-pick the One Thing? Run it again. */}
      {!dayClosed && (
        <button
          type="button"
          onClick={() => setStartupOpen(true)}
          title="Start (or restart) your day — breathe · review · commit the One Thing"
          aria-label="Start day"
          className="tech-transition inline-flex items-center gap-1.5 rounded-md bg-secondary px-2.5 py-1.5 text-xs font-medium text-muted-foreground hover:bg-secondary/70 hover:text-foreground"
        >
          <Icon name="Sun" className="h-3.5 w-3.5" />
          <span className="hidden 2xl:inline">Start day</span>
        </button>
      )}
      {hasTodayActivity && (
        <button
          type="button"
          onClick={() => setReviewOpen(true)}
          title="End-of-day review — what got done, what carries forward, estimate accuracy"
          aria-label="Review"
          className="tech-transition inline-flex items-center gap-1.5 rounded-md bg-secondary px-2.5 py-1.5 text-xs font-medium text-muted-foreground hover:bg-secondary/70 hover:text-foreground"
        >
          <Icon name="ClipboardCheck" className="h-3.5 w-3.5" />
          <span className="hidden 2xl:inline">Review</span>
        </button>
      )}
      {canReplan && (
        <button
          type="button"
          onClick={() => setPlanMode("replan")}
          title="Fit what's left: reshuffle today's not-done tasks into the time you have left, and move anything that no longer fits back to your list. Adds no new tasks."
          aria-label="Fit what's left"
          className="tech-transition inline-flex items-center gap-1.5 rounded-md bg-secondary px-2.5 py-1.5 text-xs font-medium text-muted-foreground hover:bg-secondary/70 hover:text-foreground"
        >
          <Icon name="CalendarClock" className="h-3.5 w-3.5" />
          <span className="hidden 2xl:inline">Fit what&apos;s left</span>
        </button>
      )}
      <button
        type="button"
        onClick={() => setPlanMode("plan")}
        title="Rebuild my day: reshuffle what's on your calendar into the time left, trim the overflow back to your list, and fill any remaining room from My tasks."
        className="tech-transition inline-flex items-center gap-1.5 rounded-md bg-primary/10 px-2.5 py-1.5 text-xs font-medium text-primary hover:bg-primary/20"
      >
        <Icon name="Wand2" className="h-3.5 w-3.5" />
        <span className="hidden sm:inline">Rebuild my day</span>
      </button>
      {remShown && !isMobile && (
        <button
          type="button"
          onClick={() => setRemForm({ mode: "new" })}
          title="New reminder: set a time and a title"
          aria-label="New reminder"
          className="tech-transition inline-flex items-center gap-1.5 rounded-md bg-secondary px-2.5 py-1.5 text-xs font-medium text-muted-foreground hover:bg-secondary/70 hover:text-foreground"
        >
          <Icon name="BellPlus" className="h-3.5 w-3.5" />
          <span className="hidden 2xl:inline">New reminder</span>
        </button>
      )}
      {eventsOffered && (
        <Button variant="secondary" size="sm" icon="CalendarPlus" type="button" onClick={() => openNewEvent()} aria-label="New event" title="New event: a title, a time and the people to invite">
          <span className="hidden sm:inline">New event</span>
        </Button>
      )}
      <button
        type="button"
        onClick={() => setSettingsOpen((v) => !v)}
        aria-label="Calendar settings"
        title="Day window, capacity, energy windows"
        className={[
          "tech-transition rounded-md p-1.5",
          settingsOpen
            ? "bg-secondary text-foreground"
            : "text-muted-foreground hover:bg-secondary hover:text-foreground",
        ].join(" ")}
      >
        <Icon name="Settings2" className="h-4 w-4" />
      </button>
      <div className="ml-auto flex rounded-lg bg-secondary p-0.5 text-xs sm:ml-0" {...(DESIGN_REFRESH ? { "data-rf-cal-modes": "" } : {})}>
        {(["day", "week", "month"] as Mode[]).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => pickMode(m)}
            {...(DESIGN_REFRESH ? { "data-rf-cal-mode": mode === m ? "on" : "" } : {})}
            className={[
              "tech-transition rounded-md px-2.5 py-1 font-medium capitalize",
              mode === m
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            ].join(" ")}
          >
            {m}
          </button>
        ))}
      </div>
      {settingsOpen && (
        <CalendarSettings
          settings={settings}
          onChange={async (patch) => {
            // The "Saved" mark of the window shows a failure only when this rejects.
            if (!(await updateSettings(patch))) throw new Error("That did not save. Try again.");
          }}
          onClose={() => {
            setSettingsOpen(false);
            setGuideOpen(false);
          }}
          guideOpen={guideOpen}
          connectNotice={connectNotice}
          onDismissConnectNotice={() => setConnectNotice(null)}
        />
      )}
    </>
  );

  return (
    <div className="relative isolate flex h-full min-h-0 flex-col bg-background">
      {/* The reader of `?date=&at=` (MD-3a). `useSearchParams` needs a
          Suspense boundary, and this one holds only the reader. */}
      <Suspense fallback={null}>
        <CalendarDeepLink onLink={openLink} />
        <CalendarConnectReturn onNotice={setConnectNotice} onOpenSettings={openConnectSettings} />
      </Suspense>
      {/* The command bar's "New reminder" job (RX-6, `?do=new-reminder`): it
          opens the form and saves nothing. A filled title is a suggestion. */}
      <ShellJob
        id="new-reminder"
        ready={remShown}
        onOpen={(fields) => setRemForm({ mode: "new", title: fields.title?.trim().slice(0, 200) || undefined })}
      />
      {/* The app's title bar (owner, 2026-10-10): the name, then the day
          you are on with its arrows, then the day's tools at the right end.
          The arrows sit BEFORE the date, so a press never moves them. The
          phone draws the compact bar with the date as its title, and the
          tools on a row of their own. */}
      {isMobile ? (
        <>
          <AppTopBar compact title={title} actions={dayNav} />
          <div className="relative flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-3 py-2">
            {dayTools}
          </div>
        </>
      ) : (
        <AppTopBar
          title="Calendar"
          actions={
            <>
              {dayNav}
              <span className="whitespace-nowrap text-xs font-medium text-foreground" {...(DESIGN_REFRESH ? { "data-rf-cal-date": "" } : {})}>{title}</span>
            </>
          }
          tools={<div className="relative flex flex-wrap items-center justify-end gap-2">{dayTools}</div>}
        />
      )}

      {/* Now / Next — always reflects the *real* current time (today), even when
          you're browsing another day/week. The antidote to time-blindness, and
          the one scheduling-aware surface that's also visible on mobile. */}
      <NowNextBar
        now={now}
        items={items}
        onOpen={openFocus}
        onComplete={completeBlock}
        onStart={(item) => {
          startFocus(item);
          void startFocusSession(item.id);
        }}
        onFillGap={() => {
          // idle gap → the Gap Filler sheet, anchored to right now
          const at = new Date(Math.ceil(Date.now() / 300000) * 300000);
          setSheet({ day: startOfDay(new Date()), at });
        }}
      />

      {/* CE-10c: offer Connect Google Calendar / Outlook when none is connected. Draws nothing
          until the gateway says the feature is on. */}
      <CalendarConnectPrompt
        onOpenGuide={() => {
          setGuideOpen(true);
          setSettingsOpen(true);
        }}
        onOpenSettings={openConnectSettings}
      />

      {/* Startup ritual offer — once per local day, dismissible. Habits form
          around rituals; the banner invites, it never ambushes. */}
      {startupOffered && !startupOpen && !dayClosed && (
        <div className="flex items-center gap-2 border-b border-border bg-warning/5 px-4 py-2 text-xs glass:mx-3 glass:mt-2 glass:rounded-xl glass:border-0">
          <Icon name="Sun" className="h-4 w-4 shrink-0 text-warning" />
          <span className="min-w-0 flex-1 text-foreground">
            Start your day — breathe · review · commit the One Thing.
          </span>
          <button
            type="button"
            onClick={() => setStartupOpen(true)}
            {...(DESIGN_REFRESH ? { "data-rf-cal-warn": "" } : {})}
            className="tech-transition shrink-0 rounded-md bg-warning/20 px-2.5 py-1 font-medium text-warning hover:bg-warning/30"
          >
            Begin (5 min)
          </button>
          <Button variant="text" size="none" radius="keep" layout="" type="button" onClick={() => {
              saveFocusPrefs({ startupDoneOn: dayKey() });
              setStartupOffered(false);
            }} className="shrink-0 rounded-md px-2 py-1">
            Skip
          </Button>
        </div>
      )}

      <NewInvites zone={remZone} served={invitesServed} onChanged={readExternals} />
      {declined && (
        <div className="flex justify-end border-b border-border px-4 py-1">
          <Button variant="ghost" size="sm" onClick={declined.toggle}>
            {declined.label}
          </Button>
        </div>
      )}

      {externalNote && (
        <div role="status" className="border-b border-border px-4 py-1.5 text-xs text-muted-foreground">
          {externalNote}
        </div>
      )}

      {overdueCount > 0 && (
        <div className="flex items-center gap-2 border-b border-warning/40 bg-warning/10 px-4 py-2 text-xs glass:mx-3 glass:mt-2 glass:rounded-xl glass:border-0">
          <Icon name="AlertTriangle" className="h-4 w-4 shrink-0 text-warning" />
          <span className="min-w-0 flex-1 text-foreground">
            {overdueCount} unfinished task{overdueCount === 1 ? "" : "s"} from
            earlier {overdueCount === 1 ? "is" : "are"} still on your calendar.
          </span>
          <button
            type="button"
            onClick={rollOver}
            {...(DESIGN_REFRESH ? { "data-rf-cal-warn": "" } : {})}
            title="Clear their times and move them back to your unscheduled list, so you can re-plan them (drag, or Rebuild my day)."
            className="tech-transition inline-flex shrink-0 items-center gap-1.5 rounded-md bg-warning/20 px-2.5 py-1 font-medium text-warning hover:bg-warning/30"
          >
            <Icon name="RotateCcw" className="h-3.5 w-3.5" />
            Move to my list
          </button>
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        <div ref={gridScrollRef} className="min-w-0 flex-1 overflow-auto">
          {mode === "month" ? (
            <MonthGrid
              anchor={anchor}
              eventsForDay={(day) =>
                monthEventsForDay(day, items, remShown ? remList.rows : [], remZone, externals)
              }
              onPickDay={(d) => {
                pickAnchor(d);
                setMode("day");
              }}
              onOpenEvent={(e) =>
                openMonthEvent(e, {
                  onOpen: openFocus,
                  onOpenReminder: openReminder,
                  onOpenExternal: setExternalId,
                })
              }
            />
          ) : (
            <TimeGrid
              days={days}
              items={items}
              now={now}
              dayStart={0}
              dayEnd={24}
              workStart={workStart}
              workEnd={workEnd}
              energyWindows={energyWindows}
              lunchStartHour={settings.lunchStartHour}
              lunchEndHour={settings.lunchEndHour}
              dayTemplates={settings.dayTemplates}
              oneThingId={oneThingId}
              outcomeById={outcomeById}
              onToggleOneThing={handleToggleOneThing}
              onFocusMode={(item) => {
                if (!item.actualStart || item.actualEnd) startFocus(item);
                void startFocusSession(item.id);
              }}
              onOpen={openFocus}
              onUnschedule={unschedule}
              onComplete={completeBlock}
              reschedule={reschedule}
              onPickSlot={(day, at) => setSheet({ day, at })}
              onSetFlexible={(item, flexible) =>
                updateItem(item.id, { flexible })
              }
              onReschedulePopup={openSchedule}
              onMoveToFree={moveToNextFree}
              onDelete={(id) => requestDelete([id])}
              reminders={remShown ? remList.rows : []}
              reminderZone={remZone}
              onOpenReminder={openReminder}
              onMoveReminder={(id, to) => void moveReminderTo(id, to)}
              onPickReminderMove={(id) => setRemForm({ mode: "move", id })}
              onResolveReminder={(id, action) => void resolveReminderAs(id, action)}
              externals={externals}
              reserveAllDay={calendarEventsOn()}
              onOpenExternal={setExternalId}
              onMeetingCopy={(url) => void copyCallLink(url)}
              onMoveMeeting={(id, to) => {
                const v = externals.find((x) => x.id === id);
                const patch = v ? movePatch(v, to.ms, to.iso, remZone) : null;
                if (!v || !patch) return;
                // The block moves at once, and goes back on "Keep as it was".
                previewMeeting(movedView(v, patch));
                setMoveAsk({ view: v, patch });
              }}
              onMeetingRetry={(id) => {
                const v = externals.find((x) => x.id === id);
                if (v) void retryEvent(id, v);
              }}
            />
          )}
        </div>

        {/* Unscheduled rail — click a task to timebox it into the focused day.
            Hidden in month mode. */}
        {(mode !== "month" || remShown) && (
          <div className="hidden min-h-0 shrink-0 flex-col md:flex">
            {/* Reminders panel — in every mode, so month mode keeps it. On a
                phone the title bar's Reminders button opens it as a sheet. */}
            {remShown && (
              <RemindersPanel
                rows={remList.rows}
                total={remList.total}
                zone={remZone}
                fill={mode === "month"}
                marked={markReminder}
                onNew={() => setRemForm({ mode: "new" })}
                onOpen={openReminder}
                onMove={(id) => setRemForm({ mode: "move", id })}
                onResolve={(id, action) => void resolveReminderAs(id, action)}
              />
            )}
            {mode !== "month" && (
              <div className="flex min-h-0 flex-1">
                <UnscheduledRail
                  tasks={unscheduled}
                  capacityMins={leverageStats.totalMins}
                  capacityTarget={capacityTarget}
                  leveragedMins={leverageStats.leveragedMins}
                  oneThingId={oneThingId}
                  onToggleOneThing={handleToggleOneThing}
                  dueSoon={dueSoon}
                  urgentWindowHours={settings.urgentWindowHours}
                  doneStats={doneStats}
                  onPlan={() => setPlanMode("plan")}
                  onOpen={openFocus}
                  onTimebox={(t) =>
                    schedule(t, mode === "week" ? startOfWeek(anchor) : anchor)
                  }
                  onReschedulePopup={openSchedule}
                  onDelete={(id) => requestDelete([id])}
                />
              </div>
            )}
          </div>
        )}
      </div>

      {remShown && remForm?.mode === "new" && (
        <ReminderFormModal
          mode="new"
          initialTitle={remForm.title}
          zone={remZone}
          onSubmit={submitReminderForm}
          onClose={() => setRemForm(null)}
        />
      )}
      {remShown && remForm?.mode === "move" && moving && (
        <ReminderFormModal
          mode="move"
          zone={remZone}
          heading={moving.title}
          initial={wallInputs(moving.fireMs, remZone)}
          onSubmit={submitReminderForm}
          onClose={() => setRemForm(null)}
        />
      )}
      {remSheet && remList.status !== "absent" && (
        <Modal open onClose={() => setRemSheet(false)} title="Reminders" icon="Bell" placement="sheet" size="md" className="max-h-[80dvh]">
          {!remShown ? (
            <p className="px-3 py-4 text-xs text-muted-foreground">Loading your reminders…</p>
          ) : (
          <RemindersSheetBody
            rows={remList.rows}
            total={remList.total}
            zone={remZone}
            marked={markReminder}
            onNew={() => {
              setRemSheet(false);
              setRemForm({ mode: "new" });
            }}
            onOpen={(id) => {
              setRemSheet(false);
              openReminder(id);
            }}
            onMove={(id) => {
              setRemSheet(false);
              setRemForm({ mode: "move", id });
            }}
            onResolve={(id, action) => void resolveReminderAs(id, action)}
          />
          )}
        </Modal>
      )}

      {externalOpen && (
        <ExternalSheet
          entry={externalOpen}
          zone={remZone}
          onClose={() => setExternalId(null)}
          onAnswered={readExternals}
          onCopy={(url) => void copyCallLink(url)}
          onRetry={(id) => void retryEvent(id, externalOpen)}
          onChange={(v) => {
            setExternalId(null);
            setEditMeeting(v);
          }}
          onCancelMeeting={(v) => {
            setExternalId(null);
            void cancelMeeting(v);
          }}
        />
      )}

      {eventsOffered && editMeeting && (
        <NewEventModal
          zone={remZone}
          at={defaultWhen(Date.now(), remZone)}
          busy={externals}
          edit={editMeeting}
          onClose={() => setEditMeeting(null)}
          onSave={() => setEditMeeting(null)}
          onUpdate={(v, patch) => {
            setEditMeeting(null);
            void changeMeeting(v, patch);
          }}
        />
      )}

      {moveAsk && (() => {
        const words = changeConfirm(moveAsk.view, moveAsk.patch);
        return (
          <ConfirmDialog
            open
            title={words.title}
            subject={words.subject}
            body={words.body}
            confirmLabel={words.confirmLabel}
            cancelLabel={words.cancelLabel}
            icon="Send"
            confirmVariant="primary"
            onConfirm={() => {
              unpreviewMeeting(moveAsk.view.id);
              setMoveAsk(null);
              void changeMeeting(moveAsk.view, moveAsk.patch);
            }}
            onCancel={() => {
              unpreviewMeeting(moveAsk.view.id);
              setMoveAsk(null);
            }}
          />
        );
      })()}

      {eventsOffered && newEvent && (
        <NewEventModal
          zone={remZone}
          at={newEvent}
          busy={externals}
          onClose={() => setNewEvent(null)}
          onSave={(body) => {
            setNewEvent(null);
            void createEvent(body);
          }}
        />
      )}

      {sheet && (
        <ScheduleSheet
          day={sheet.day}
          at={sheet.at}
          tasks={unscheduled}
          items={items}
          dueSoon={dueSoon}
          urgentWindowHours={settings.urgentWindowHours}
          dayEndHour={workEnd}
          onSchedule={(t, at) => {
            schedule(t, sheet.day, at);
            setSheet(null);
            // Scheduling INTO the live moment flows straight into the Focus
            // room — the Gap Filler's zero-ceremony start (§4.5).
            if (at && Math.abs(at.getTime() - Date.now()) < 5 * 60000) {
              startFocus(t);
              void startFocusSession(t.id);
            }
          }}
          onDoNow={(t) => quickDispose(t.id, "DONE")}
          onPlan={() => {
            setSheet(null);
            setPlanMode("plan");
          }}
          onNewEvent={
            eventsOffered
              ? (at) => {
                  setSheet(null);
                  openNewEvent(at);
                }
              : undefined
          }
          onClose={() => setSheet(null)}
        />
      )}

      {reviewOpen && (
        <EndOfDayReview
          now={now}
          items={items}
          oneThingId={oneThingId}
          urgentWindowHours={settings.urgentWindowHours}
          onOpen={openFocus}
          onCloseDay={() => {
            setDayClosed(true);
            setReviewOpen(false);
          }}
          onClose={() => setReviewOpen(false)}
        />
      )}

      {planMode && (
        <PlanDayPanel
          mode={planMode}
          target={
            planMode === "replan" || mode !== "day" ? startOfDay(now) : anchor
          }
          dayStart={workStart}
          dayEnd={workEnd}
          capacityMins={capacityTarget}
          bufferMins={settings.bufferMins ?? 0}
          energyWindows={energyWindows}
          onOpenSettings={() => setSettingsOpen(true)}
          extraNote={
            oneThingItem
              ? `The user's ONE Thing for today (top priority): "${oneThingItem.title}" — place it in the first high-energy window and protect it.`
              : undefined
          }
          onClose={() => setPlanMode(null)}
        />
      )}

      {startupOpen && (
        <StartupRitual
          items={items}
          urgentWindowHours={settings.urgentWindowHours}
          carryForward={overdueItems}
          onRollover={rollOver}
          onPlan={() => setPlanMode("plan")}
          onClose={() => {
            setStartupOpen(false);
            setStartupOffered(false);
            const committed = oneThingIdFor(new Date());
            setOneThingId(committed);
            // sync the ritual's One-Thing commit to the server for the planner
            void apiSetDayState(dayKey(new Date()), {
              oneThingId: committed ?? "",
            }).catch(() => {});
          }}
        />
      )}

      {/* Focus Mode renders globally (FocusSession in AppShell) — entering a
          block here just sets the store session, so the room and its
          minimized dock survive leaving the calendar. */}
    </div>
  );
}
