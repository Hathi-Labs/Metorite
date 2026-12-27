"use client";

import { useCloseOnBarTap } from "@/lib/phoneBarTap";
import Button from "@/components/ui/Button";
import AppIcon, { themedIcon, type ThemedIcon } from "@/components/Icon";
import { useEffect, useRef, useState } from "react";
import { useTaskStore } from "../lib/taskStore";
import { apiAtomize } from "../lib/api";
import { snoozeOptions, detectDateHint, matchWhere, browserTimeZone } from "../lib/utils";
import { CAPTURE_TRIGGERS } from "../lib/mockData";
import { AttachmentComposer } from "./AttachmentComposer";
import { CaptureLine } from "./CaptureLine";
import { CaptureRows, type RowsNow } from "./CaptureRows";
import { useCaptureLine } from "../lib/useCaptureLine";
import type { TaskAttachment } from "../lib/types";
import { useVisualViewport } from "../lib/useVisualViewport";
import { captureDestinations, destinations, useCompanyTree } from "../lib/companyTree";
import { parseProjectToken } from "../lib/quickAdd";
import { dueDayOf, dueInstantForDay } from "@/app/projects/lib/quickAdd";
import { PAST_FIELD_WORDS, gridZone, instantIso } from "@/lib/reminderClock";
import { createReminder, createdWords } from "@/lib/reminderWrite";
import { TASK_WORDS, VIEW_TITLES } from "../lib/viewTitles";

// Ubiquitous capture (C2) + Mind Sweep (C3/C4). A global palette openable from
// any Tasks view via a hotkey (C) or a button. Single mode = rapid-fire
// quick add; Sweep mode = multi-line brain dump (one item per line) with the
// GTD Incompletion Trigger List as memory-joggers. Capture stays PURE — no
// clarify here (GTD keeps the two stages separate).
// Gate: mounts the panel fresh each time the palette opens, so its local state
// starts clean without a reset-in-effect.
// Cheap "is this really several tasks?" pre-check for a single capture. Short
// lines never trigger (almost always one action); only longer text with joining
// words / list separators is worth an atomizer round-trip. The atomizer is the
// real arbiter — this only decides whether to spend the call.
function looksMultiTask(t: string): boolean {
  if (t.includes("\n")) return true; // several lines pasted into the single box
  const words = t.split(/\s+/).filter(Boolean).length;
  if (words < 6) return false;
  if (/[;•]/.test(t)) return true;
  if (/\b(?:and then|then|also|as well as|followed by)\b/i.test(t)) return true;
  if (/,\s*(?:and|then)\b/i.test(t)) return true;
  if (t.length > 80 && /\band\b/i.test(t)) return true;
  return false;
}

export function QuickCapture() {
  const open = useTaskStore((s) => s.quickCaptureOpen);
  if (!open) return null;
  return <QuickCapturePanel />;
}

function QuickCapturePanel() {
  const storeMode = useTaskStore((s) => s.quickCaptureMode);
  const close = useTaskStore((s) => s.closeQuickCapture);
  const captureLine = useTaskStore((s) => s.captureLine);
  const captureMany = useTaskStore((s) => s.captureMany);
  // S6g — `#Name` files straight onto a project, the way the Inbox box does,
  // through the store's one capture-line flow (`captureLine`).
  const areas = useTaskStore((s) => s.areas);
  const projects = useTaskStore((s) => s.projects);
  const liveBackend = useTaskStore((s) => s.backend) === "live";
  const { roots } = useCompanyTree(liveBackend);
  const targets = captureDestinations({ areas, tree: destinations(roots), projects });

  const vp = useVisualViewport();
  const [mode, setMode] = useState<"single" | "sweep">(storeMode);
  // The coordinator's words, when it opened Capture (NS-4b). Read once, as
  // the box opens; the member edits them before anything is filed.
  const [value, setValue] = useState(() => useTaskStore.getState().quickCaptureSeed ?? "");
  const seedFromAI = useState(() => useTaskStore.getState().quickCaptureSeedFromAI)[0];
  // My Day's Shift+Enter opens the box on the AI split of its words (CC-1).
  const openOnReview = useState(() => useTaskStore.getState().quickCaptureReview)[0];
  const [added, setAdded] = useState(0);
  const [pendingAtts, setPendingAtts] = useState<TaskAttachment[]>([]);
  // Optional capture-time date: a "remind" (RX-6: a REAL reminder at a date and
  // a time, on the Calendar, and no task) or a "due" deadline (due_at + hard
  // date). A due date is a day. A reminder is a moment.
  const [dateIso, setDateIso] = useState("");
  const [remindError, setRemindError] = useState("");
  const [remindSaving, setRemindSaving] = useState(false);
  const [dateKind, setDateKind] = useState<"remind" | "due">("remind");
  // Sweep has a review gate: write → review the parsed items → add.
  const [phase, setPhase] = useState<"write" | "review">("write");
  /** Review candidates. Verdicts come from the AI atomizer: "duplicate"
   *  (confident same — excluded by default), "similar" (asks the user),
   *  "new". The instant line-split shows first; the atomizer upgrades the
   *  list in place unless the user already edited it. */
  const [reviewItems, setReviewItems] = useState<
    { title: string; include: boolean; verdict: "new" | "similar" | "duplicate"; matchTitle?: string; matchDisposition?: string; matchSource?: string }[]
  >([]);
  const [atomizing, setAtomizing] = useState(false);
  // Single-capture smart-breakdown: `verifying` = the atomizer round-trip is in
  // flight; `splitFromSingle` = the review being shown was reached by splitting
  // a single capture (so we also offer "keep as one").
  const [verifying, setVerifying] = useState(false);
  const [splitFromSingle, setSplitFromSingle] = useState(false);
  const reviewEditedRef = useRef(false);
  const backend = useTaskStore((s) => s.backend);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // PF-3 — the shared line under the box. A reminder makes no task, so it has none.
  const goes = useCaptureLine({ text: mode === "single" ? value : "", setText: setValue });
  const reminding = Boolean(dateIso) && dateKind === "remind";
  /** PF-3b — the lines of a paste, one row for each. */
  const [pasted, setPasted] = useState<string[] | null>(null);
  const rowsNow = useRef<RowsNow>({ lines: [], busy: false });

  const switchMode = (m: "single" | "sweep") => {
    goes.dropPaste();
    // The rows of a paste are saved right now. A switch would show them again.
    if (rowsNow.current.busy) return;
    if (pasted && m === "sweep") {
      // The lines that are not in yet go along, as the member left them.
      setValue(rowsNow.current.lines.join("\n"));
      setPasted(null);
    }
    setMode(m);
    setPhase("write");
    setSplitFromSingle(false);
  };

  // A tap on a tab of the phone's bar closes it, and the tab then acts.
  useCloseOnBarTap(close);

  // Escape closes.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close]);

  const lineCount = value
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean).length;

  // "Remind me" makes a real reminder through the reminder route (RX-6). The
  // line is its title, and no task is made. The time is read in the browser
  // zone, as the Calendar reads it. A refusal stays in the box, with the words.
  const setReminderFrom = async (t: string) => {
    const ms = Date.parse(dateIso);
    if (Number.isNaN(ms) || ms <= Date.now()) {
      setRemindError(PAST_FIELD_WORDS);
      return;
    }
    if (t.length > 200) {
      setRemindError("Keep the title to 200 characters.");
      return;
    }
    const zone = gridZone(browserTimeZone());
    setRemindSaving(true);
    setRemindError("");
    const got = await createReminder({ title: t, kind: "action", fireAt: instantIso(ms, zone), tz: zone });
    setRemindSaving(false);
    if (!got.ok) {
      setRemindError(got.words);
      return;
    }
    if (got.already) {
      // RX-7: a repeat wrote nothing. Say so, and keep the line, so the member
      // does not think a second reminder was made.
      setRemindError(createdWords(got, { ms }, zone));
      return;
    }
    setValue("");
    setDateIso("");
    setAdded((a) => a + 1);
    inputRef.current?.focus();
  };

  const doCaptureSingle = (t: string) => {
    if (dateIso && dateKind === "remind") {
      void setReminderFrom(t);
      return;
    }
    if (goes.on) {
      // A due date that was set before the line showed still counts.
      void goes.file({
        attachments: pendingAtts.length ? pendingAtts : undefined,
        day: dateIso ? dueDayOf(dateIso) : undefined,
      });
      setValue("");
      setPendingAtts([]);
      setDateIso("");
      setAdded((a) => a + 1);
      inputRef.current?.focus();
      return;
    }
    // A captured "due" date rides along (due_at + hard date). No date → pure
    // capture, unchanged.
    const dates = dateIso ? { dueAt: dateIso, isHardDate: true } : undefined;
    captureLine(t, {
      targets,
      attachments: pendingAtts.length ? pendingAtts : undefined,
      dates,
    });
    setValue("");
    setPendingAtts([]);
    setDateIso("");
    setAdded((a) => a + 1);
    inputRef.current?.focus();
  };

  // Before filing a single item, sanity-check whether it's actually several
  // distinct tasks — if so, drop into the mind-sweep review to split it rather
  // than burying multiple actions in one inbox line. One task → files as-is.
  const verifyAndMaybeSplit = async (t: string) => {
    setVerifying(true);
    try {
      const { items } = await apiAtomize(t);
      const distinct = items.filter((i) => i.title.trim());
      if (distinct.length > 1) {
        reviewEditedRef.current = false;
        setSplitFromSingle(true);
        setReviewItems(distinct.map((it) => ({
          title: it.title,
          include: it.verdict !== "duplicate",
          verdict: it.verdict,
          matchTitle: it.matchTitle,
          matchDisposition: it.matchDisposition,
          matchSource: it.matchSource,
        })));
        setMode("sweep");
        setPhase("review");
      } else {
        doCaptureSingle(t); // one task after all
      }
    } catch {
      doCaptureSingle(t); // atomizer unavailable — just file it
    } finally {
      setVerifying(false);
    }
  };

  const submitSingle = () => {
    goes.dropPaste();
    const t = value.trim();
    if (!t || verifying || remindSaving) return;
    // Multi-task detection only when it's worth it: live backend, no per-item
    // date/attachment already chosen (those signal a single item), and the text
    // reads like several actions. Everything else files instantly.
    // A line that already has its project is one task, and Enter files it (PF-3).
    if (backend === "live" && !pendingAtts.length && !dateIso && !(goes.on && goes.line.project) && looksMultiTask(t)) {
      void verifyAndMaybeSplit(t);
      return;
    }
    doCaptureSingle(t);
  };

  // Sweep → review gate (the §2.1 AI seam, now live). The instant line-split
  // renders immediately; the server atomizer (LLM splitting + duplicate
  // check against open items, deterministic fallback) upgrades the list in
  // place — unless the user already started editing (their edits win).
  const goToReview = () => {
    const lines = value
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (!lines.length) return;
    reviewEditedRef.current = false;
    setSplitFromSingle(false); // a genuine sweep, not a single-capture split
    setReviewItems(lines.map((t) => ({ title: t, include: true, verdict: "new" as const })));
    setPhase("review");
    if (backend !== "live") return;
    setAtomizing(true);
    apiAtomize(value)
      .then(({ items }) => {
        if (reviewEditedRef.current || !items.length) return;
        setReviewItems(items.map((it) => ({
          title: it.title,
          // Confident duplicates are excluded by default (still listed, one
          // tap re-includes); "similar" stays included but flagged.
          include: it.verdict !== "duplicate",
          verdict: it.verdict,
          matchTitle: it.matchTitle,
          matchDisposition: it.matchDisposition,
          matchSource: it.matchSource,
        })));
      })
      .catch(() => { /* keep the line split — atomizer is an upgrade */ })
      .finally(() => setAtomizing(false));
  };
  // Opened for the AI split: go to its review at once. The instant line split
  // shows first, and the atomizer upgrades it, as for a sweep.
  const reviewOpened = useRef(false);
  useEffect(() => {
    if (!openOnReview || reviewOpened.current) return;
    reviewOpened.current = true;
    goToReview();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on mount
  }, []);
  const reviewCount = reviewItems.filter((l) => l.include && l.title.trim()).length;
  const commitReview = () => {
    const clean = reviewItems
      .filter((l) => l.include)
      .map((l) => l.title.trim())
      .filter(Boolean);
    if (!clean.length) return;
    captureMany(clean.join("\n"));
    close();
  };

  const appendTrigger = (trigger: string) => {
    setValue((v) => {
      const sep = v.length && !v.endsWith("\n") ? "\n" : "";
      return `${v}${sep}${trigger}: `;
    });
    areaRef.current?.focus();
  };

  return (
    <div
      className="chat-fade-in fixed inset-x-0 bottom-0 top-0 z-[80] flex items-end justify-center bg-black/50 p-0 pt-0 sm:items-start sm:p-4 sm:pt-[10vh]"
      style={vp ? { top: vp.top, height: vp.height, bottom: "auto" } : undefined}
      onClick={close}
    >
      <div
        className="flex max-h-full w-full max-w-xl flex-col overflow-hidden rounded-t-2xl border-t border-border bg-card shadow-2xl pb-safe sm:max-h-[85vh] sm:rounded-2xl sm:border sm:pb-0"
        onClick={(e) => e.stopPropagation()}
      >
        {/* header: mode toggle + close */}
        <div className="flex items-center gap-2 border-b border-border px-3 py-2">
          <div className="flex rounded-lg bg-secondary p-0.5 text-xs">
            <ModeTab active={mode === "single"} onClick={() => switchMode("single")} icon={themedIcon("Plus")}>
              Quick
            </ModeTab>
            <ModeTab active={mode === "sweep"} onClick={() => switchMode("sweep")} icon={themedIcon("Wind")}>
              {TASK_WORDS.addMany}
            </ModeTab>
          </div>
          {/* Under `sm` the two tabs fill the row, so the line stays off. */}
          <span className="ml-auto hidden text-[11px] text-muted-foreground sm:inline">
            {TASK_WORDS.captureLine}
          </span>
          <Button variant="ghost" size="icon-xs" radius="keep" layout="" type="button" onClick={close} aria-label="Close" className="ml-auto sm:ml-0 rounded-md">
            <AppIcon name="X" className="h-4 w-4" />
          </Button>
        </div>

        {mode === "single" ? (
          <div className="p-4">
            {/* §6.4 rule 2: a filled field says who filled it. */}
            {seedFromAI ? (
              <p className="mb-2 flex items-center gap-1.5 text-xs text-muted-foreground">
                <AppIcon name="Sparkles" className="h-3.5 w-3.5 shrink-0 text-primary" />
                Filled by AI. Check it, then press Enter to add it.
              </p>
            ) : null}
            <div className="tech-transition flex items-center gap-3 rounded-xl border border-border bg-background/60 px-4 py-3 focus-within:border-primary/50">
              <AppIcon name="Plus" className="h-5 w-5 shrink-0 text-muted-foreground" />
              <input
                ref={inputRef}
                value={value}
                onChange={(e) => setValue(e.target.value)}
                onKeyDown={(e) => {
                  if (!reminding && goes.onTab(e)) return;
                  if (e.key === "Enter") {
                    e.preventDefault();
                    submitSingle();
                  }
                }}
                onPaste={(e) => {
                  if (reminding) return;
                  goes.onPaste(e, (lines) => {
                    setPasted(lines);
                    setValue("");
                  });
                }}
                readOnly={pasted !== null}
                autoFocus
                placeholder="What's on your mind? (# for a project)"
                aria-label={`Capture to ${VIEW_TITLES.inbox}`}
                className="flex-1 bg-transparent text-base text-foreground placeholder:text-muted-foreground focus:outline-none"
              />
              <button
                type="button"
                onClick={submitSingle}
                disabled={!value.trim() || verifying}
                aria-label={`Add to ${VIEW_TITLES.inbox}`}
                className={[
                  "tech-transition inline-flex shrink-0 items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium",
                  value.trim() && !verifying
                    ? "bg-primary text-primary-foreground hover:bg-primary-hover"
                    : "cursor-not-allowed bg-secondary text-muted-foreground",
                ].join(" ")}
              >
                {verifying ? (
                  <>
                    Checking… <AppIcon name="Loader2" className="h-3.5 w-3.5 animate-spin" />
                  </>
                ) : (
                  <>
                    Add <AppIcon name="CornerDownLeft" className="h-3.5 w-3.5" />
                  </>
                )}
              </button>
            </div>
            {(() => {
              // S6g — say where the line goes, before Enter: the project of a
              // `#` token, else To sort. A reminder makes no task, so it gets
              // no line here. Its own chip says "Remind".
              if (pasted) {
                return (
                  <CaptureRows
                    lines={pasted}
                    nowRef={rowsNow}
                    layer="top"
                    className="mt-2"
                    onFiled={(n) => setAdded((a) => a + n)}
                    onClose={() => {
                      setPasted(null);
                      requestAnimationFrame(() => inputRef.current?.focus());
                    }}
                  />
                );
              }
              if (reminding) return null;
              if (goes.on) {
                return goes.show ? (
                  <CaptureLine control={goes} layer="top" onDone={() => inputRef.current?.focus()} className="mt-1.5" />
                ) : null;
              }
              // A token with no title is a plain capture (`captureLine`).
              const parsed = parseProjectToken(value.trim(), targets);
              const hit = parsed.title ? parsed.match : null;
              return (
                <p className={`mt-1.5 flex items-center gap-1 px-1 text-[11px] ${hit ? "text-primary" : "text-muted-foreground"}`}>
                  <AppIcon name={hit ? (hit.kind === "area" ? "Lock" : "FolderKanban") : "Inbox"} className="h-3 w-3" />
                  Goes to {hit ? hit.name : VIEW_TITLES.inbox}
                </p>
              );
            })()}
            <AttachmentComposer attachments={pendingAtts} onChange={setPendingAtts} compact />
            <CaptureWhen
              iso={dateIso}
              kind={dateKind}
              hint={detectDateHint(value)}
              error={remindError}
              remindOnly={goes.on}
              onChange={(iso, k) => { setDateIso(iso); setDateKind(k); }}
              onClear={() => setDateIso("")}
            />
            <div className="mt-2 flex items-center justify-between px-1 text-[11px] text-muted-foreground">
              <span>Enter to add · keep going · Esc to close</span>
              {added > 0 && (
                <span className="inline-flex items-center gap-1 text-success">
                  <AppIcon name="Check" className="h-3 w-3" />
                  {added} captured
                </span>
              )}
            </div>
          </div>
        ) : phase === "write" ? (
          <div className="p-4">
            <p className="mb-2 text-xs text-muted-foreground">
              Empty your head — one thought per line. Use the prompts to jog your memory.
            </p>
            <textarea
              ref={areaRef}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              autoFocus
              rows={7}
              placeholder={"Call the lab about calibration\nBook flights for Bangalore\nAsk Priya about the vendor review\n…"}
              className="w-full resize-none rounded-xl border border-border bg-background/60 px-3 py-2.5 text-base leading-relaxed text-foreground placeholder:text-muted-foreground focus:border-primary/50 focus:outline-none sm:text-sm"
            />
            <div className="mt-2.5">
              <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                {TASK_WORDS.memoryIdeas}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {CAPTURE_TRIGGERS.map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => appendTrigger(t)}
                    className="tech-transition rounded-full border border-border px-2.5 py-1 text-[11px] text-muted-foreground hover:border-primary/40 hover:bg-primary/5 hover:text-foreground"
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>
            <div className="mt-3 flex items-center justify-between">
              <span className="text-[11px] text-muted-foreground">
                {lineCount} item{lineCount === 1 ? "" : "s"}
              </span>
              <button
                type="button"
                disabled={!lineCount}
                onClick={goToReview}
                className={[
                  "tech-transition inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium",
                  lineCount
                    ? "bg-primary text-primary-foreground hover:bg-primary-hover"
                    : "cursor-not-allowed bg-secondary text-muted-foreground",
                ].join(" ")}
              >
                Review {lineCount || ""} item{lineCount === 1 ? "" : "s"}
                <AppIcon name="ArrowRight" className="h-4 w-4" />
              </button>
            </div>
          </div>
        ) : (
          <div className="p-4">
            <div className="mb-2.5 flex items-start gap-1.5 rounded-lg border border-primary/20 bg-primary/5 px-2.5 py-2 text-[11px] text-muted-foreground">
              {atomizing ? (
                <AppIcon name="Loader2" className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-primary" />
              ) : (
                <AppIcon name="Sparkles" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
              )}
              <span>
                {atomizing
                  ? "AI is splitting your dump into atomic items and checking for duplicates…"
                  : splitFromSingle
                    ? "This looks like several tasks — review and split them, or keep it as one below. Nothing is filed until you confirm."
                    : "Review before adding — edit, remove, or re-include any item. Nothing is filed until you confirm."}
              </span>
            </div>
            <div className="flex max-h-[42vh] flex-col gap-1.5 overflow-y-auto pr-1">
              {reviewItems.map((item, i) => (
                <div key={i} className="flex flex-col gap-0.5">
                  <div className={`flex items-center gap-2 ${item.include ? "" : "opacity-45"}`}>
                    <button
                      type="button"
                      aria-label={item.include ? "Skip this item" : "Include this item"}
                      onClick={() => {
                        reviewEditedRef.current = true;
                        setReviewItems((ls) =>
                          ls.map((l, idx) => (idx === i ? { ...l, include: !l.include } : l)),
                        );
                      }}
                      className={`tech-transition flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded border ${
                        item.include
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border text-transparent"
                      }`}
                    >
                      <AppIcon name="Check" className="h-3 w-3" />
                    </button>
                    <input
                      value={item.title}
                      onChange={(e) => {
                        reviewEditedRef.current = true;
                        setReviewItems((ls) =>
                          ls.map((l, idx) => (idx === i ? { ...l, title: e.target.value } : l)),
                        );
                      }}
                      className="tech-transition flex-1 rounded-md border border-border bg-background/60 px-2.5 py-1.5 text-base text-foreground focus:border-primary/50 focus:outline-none sm:text-sm"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        reviewEditedRef.current = true;
                        setReviewItems((ls) => ls.filter((_, idx) => idx !== i));
                      }}
                      aria-label="Remove item"
                      className="tech-transition rounded-md p-1 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                    >
                      <AppIcon name="Trash2" className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  {item.verdict !== "new" && (
                    <div className="ml-6 flex items-center gap-1 text-[10px]">
                      <AppIcon name="CopyX" className={`h-3 w-3 ${item.verdict === "duplicate" ? "text-warning" : "text-muted-foreground"}`} />
                      <span className={item.verdict === "duplicate" ? "text-warning" : "text-muted-foreground"}>
                        {item.verdict === "duplicate"
                          ? `Already ${matchWhere(item.matchDisposition, item.matchSource)}: "${item.matchTitle}" — skipped (tap the box to add anyway)`
                          : `Similar to ${matchWhere(item.matchDisposition, item.matchSource)}: "${item.matchTitle}" — same item? Untick to skip.`}
                      </span>
                    </div>
                  )}
                </div>
              ))}
            </div>
            <button
              type="button"
              onClick={() => {
                reviewEditedRef.current = true;
                setReviewItems((ls) => [...ls, { title: "", include: true, verdict: "new" }]);
              }}
              className="tech-transition mt-2 inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
            >
              <AppIcon name="Plus" className="h-3 w-3" /> Add another
            </button>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPhase("write")}
                  className="tech-transition inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-2 text-sm text-muted-foreground hover:text-foreground"
                >
                  <AppIcon name="ArrowLeft" className="h-4 w-4" /> Back
                </button>
                {splitFromSingle && (
                  <button
                    type="button"
                    onClick={() => { doCaptureSingle(value.trim()); close(); }}
                    title="Keep the text as one item"
                    className="tech-transition inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-2 text-sm text-muted-foreground hover:text-foreground"
                  >
                    Keep as one
                  </button>
                )}
              </div>
              <button
                type="button"
                disabled={!reviewCount}
                onClick={commitReview}
                className={[
                  "tech-transition inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium",
                  reviewCount
                    ? "bg-primary text-primary-foreground hover:bg-primary-hover"
                    : "cursor-not-allowed bg-secondary text-muted-foreground",
                ].join(" ")}
              >
                <AppIcon name="ListPlus" className="h-4 w-4" />
                Add {reviewCount} to {VIEW_TITLES.inbox}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function ModeTab({
  active,
  onClick,
  icon: Icon,
  children,
}: {
  active: boolean;
  onClick: () => void;
  icon: ThemedIcon;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={[
        "tech-transition inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium",
        active
          ? "bg-card text-foreground shadow-sm"
          : "text-muted-foreground hover:text-foreground",
      ].join(" ")}
    >
      <Icon className="h-3.5 w-3.5" />
      {children}
    </button>
  );
}

// Optional capture-time date. "Remind me" makes a REAL reminder at a date and a
// time (RX-6): it shows on the Calendar, it asks the member at that moment, and
// it makes no task. "Due date" sets a hard due_at, a day, on a task. Capture
// stays fast: this is tucked below the input and never required. A detected
// date phrase in the title surfaces a one-tap hint.
/** "HH:MM" on the browser's wall clock, for the time field. */
function clockOf(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function CaptureWhen({
  iso,
  kind,
  hint,
  error,
  remindOnly = false,
  onChange,
  onClear,
}: {
  iso: string;
  kind: "remind" | "due";
  hint: string | null;
  /** The words of a refused reminder, under the controls. */
  error: string;
  /** PF-3 — the capture line holds the due date, so this offers the reminder only. */
  remindOnly?: boolean;
  onChange: (iso: string, kind: "remind" | "due") => void;
  onClear: () => void;
}) {
  const [open, setOpen] = useState(false);
  const opts = snoozeOptions();
  const dateLabel = iso
    ? kind === "remind"
      ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })
      : new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" })
    : "";

  if (iso && !open) {
    return (
      <div className="mt-2 flex items-center gap-2 px-1">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-primary/40 bg-primary/10 px-2.5 py-1 text-[11px] font-medium text-primary">
          {kind === "remind" ? <AppIcon name="Bell" className="h-3 w-3" /> : <AppIcon name="CalendarClock" className="h-3 w-3" />}
          {kind === "remind" ? "Remind" : "Due"} {dateLabel}
        </span>
        <Button variant="text" size="none" layout="" type="button" onClick={() => setOpen(true)} className="text-[11px]">
          Change
        </Button>
        <button type="button" onClick={onClear} className="text-[11px] text-muted-foreground hover:text-destructive">
          Clear
        </button>
      </div>
    );
  }

  if (!open) {
    return (
      <div className="mt-2 flex items-center gap-2 px-1">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="tech-transition inline-flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-[11px] font-medium text-muted-foreground hover:border-primary/40 hover:text-foreground"
        >
          <AppIcon name="Bell" className="h-3 w-3" /> {remindOnly ? "Remind me at a time" : "Remind me at a time / due date"}
        </button>
        {hint && !remindOnly && (
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-[10.5px] font-medium text-primary"
            title="Set a date for this capture"
          >
            <AppIcon name="Sparkles" className="h-3 w-3" /> “{hint}” — set a date?
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="mt-2 flex flex-col gap-2 rounded-lg border border-border bg-background/50 p-2.5">
      <div className="flex items-center gap-1.5">
        {(remindOnly ? (["remind"] as const) : (["remind", "due"] as const)).map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => onChange(iso, k)}
            className={[
              "tech-transition inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium",
              kind === k
                ? "border-primary bg-primary/10 text-primary"
                : "border-border text-muted-foreground hover:bg-secondary",
            ].join(" ")}
          >
            {k === "remind" ? <AppIcon name="Bell" className="h-3 w-3" /> : <AppIcon name="CalendarClock" className="h-3 w-3" />}
            {k === "remind" ? "Remind me" : "Due date"}
          </button>
        ))}
        <Button variant="text" size="none" layout="" type="button" onClick={() => setOpen(false)} className="ml-auto text-[11px]">
          Done
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {opts.map((o) => (
          <button
            key={o.label}
            type="button"
            onClick={() => onChange(o.iso, kind)}
            className={[
              "tech-transition rounded-full border px-2.5 py-1 text-[11px]",
              iso === o.iso
                ? "border-primary bg-primary/10 text-primary"
                : "border-border text-muted-foreground hover:bg-secondary",
            ].join(" ")}
          >
            {o.label}
          </button>
        ))}
        <input
          type="date"
          value={iso ? iso.slice(0, 10) : ""}
          onChange={(e) => {
            if (!e.target.value) return onClear();
            const d = new Date(dueInstantForDay(e.target.value));
            d.setHours(9, 0, 0, 0);
            onChange(d.toISOString(), kind);
          }}
          className="rounded-md border border-border bg-background/60 px-2 py-1 text-[11px] text-foreground focus:border-primary/50 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
        {kind === "remind" && iso && (
          <input
            type="time"
            aria-label="Time"
            value={clockOf(iso)}
            onChange={(e) => {
              const m = /^(\d{2}):(\d{2})$/.exec(e.target.value);
              if (!m) return;
              const d = new Date(iso);
              d.setHours(Number(m[1]), Number(m[2]), 0, 0);
              onChange(d.toISOString(), kind);
            }}
            className="rounded-md border border-border bg-background/60 px-2 py-1 text-[11px] text-foreground focus:border-primary/50 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        )}
      </div>
      <p className="text-[10px] text-muted-foreground">
        {kind === "remind"
          ? "A reminder at this date and time. It shows on your Calendar and makes no task."
          : "A deadline — a day. It shows on the Calendar and flags when it's due."}
      </p>
      {error && (
        <p role="alert" className="text-[11px] text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
