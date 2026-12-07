"use client";

/**
 * The card "Who can write code" (WS-STU J7-UI, `ai_studio_rows/J7.md`).
 *
 * An admin sees the list of the people and groups that may write code in
 * Studio, adds one, removes one and pauses all code for the org. Each act
 * calls the server and then shows the SERVER answer. The card never shows a
 * list that the server did not send. A write sends `If-Match` with the time of
 * the last read, so a stale page cannot undo the change of another admin. A
 * 412 shows the server's message and the current list.
 *
 * A 403 and a 404 leave words and no control. The gateway holds the real
 * checks, and this page only reads its answers.
 *
 * The add field is the shared people-and-group picker (`components/ui/SearchPicker.tsx`,
 * task 5540). The admin types, the list under the box shows the people and the
 * groups of the org with a name and an email or a count, and a pick adds the
 * writer at once. The search is `fetchDirectory`, the one client of
 * `/api/chat/directory`. A typed email or `group:<slug>` that the directory
 * does not hold is one more hit, so it can still be added. `checkWriter`
 * still checks each pick before the call.
 *
 * When the read of the directory fails, the typed row still shows, and a line
 * under the field says that a whole email or `group:<slug>` can be typed.
 * The focus that comes back after a save does not open the list
 * (`openOnFocus` false), so the list never covers "Saved.".
 *
 * An org on `STUDIO_CODE_OPEN_ORGS` (dark, task 5540, D258) gets `restricted`
 * in each answer. While it is false, the card says "Everyone who can use AI
 * Studio" in place of the list and the picker, with "Restrict to named
 * people". That act narrows access, so it runs at once. While it is true, the
 * card shows the list and the picker, with "Allow everyone again". That act
 * widens access, so the shared `ConfirmDialog` asks first (DESIGN_SYSTEM §11,
 * the `primary` question with no loss). With no `restricted` key, the card is
 * as before.
 *
 * Focus: a control is off while a call runs, so the browser drops the focus.
 * After each call the card puts it back. Add, Remove and Restrict put it on
 * the add field. Allow everyone puts it on "Restrict to named people". Pause
 * and Resume put it on the switch button. A read that failed puts it on "Try
 * again".
 *
 * Touch: each control is at least `min-h-11` on a phone and under a coarse
 * pointer. The desktop look stays compact.
 *
 * Two parts. `CodeRightView` draws one state from props and has no hook that
 * calls out, so a test draws each state. `CodeRightCard` holds the state and
 * the calls (`lib/studio/codeRightApi.ts`, the one client).
 *
 * Fence: `CodeRightCard.test.ts`. The rules are in `lib/studio/codeRightModel.ts`.
 */

import { useEffect, useRef, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { SkeletonRows } from "@/components/ui/Skeleton";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { fetchDirectory } from "@/lib/rooms";
import {
  pauseCode,
  readCodeSetting,
  resumeCode,
  saveCodeWriters,
  type CodeReply,
} from "@/lib/studio/codeRightApi";
import {
  EMPTY_LIST,
  EMPTY_LIST_HINT,
  EMPTY_RESTRICTED,
  EMPTY_RESTRICTED_HINT,
  OPEN_AGAIN_LABEL,
  OPEN_CONFIRM_BODY,
  OPEN_CONFIRM_LABEL,
  OPEN_CONFIRM_TITLE,
  OPEN_HINT,
  OPEN_LABEL,
  PICK_PLACEHOLDER,
  RESTRICT_LABEL,
  RESTRICTED_LINE,
  SEARCH_FAILED_HINT,
  canOpenAgain,
  checkWriter,
  introLine,
  keptListLine,
  lastChangeLine,
  leavesNoControls,
  listAfterAdd,
  listAfterRemove,
  nobodyWrites,
  openToEveryone,
  switchLabel,
  switchLine,
  writerHits,
  writerLabel,
  type CodeSetting,
} from "@/lib/studio/codeRightModel";

/** What the card is doing. `refused` is a 403 or a 404: words, no control. */
export type CodeRightLoad =
  | { kind: "loading" }
  | { kind: "refused"; words: string }
  | { kind: "error"; words: string }
  | { kind: "ready"; setting: CodeSetting };

export interface CodeRightViewProps {
  load: CodeRightLoad;
  /** A call runs, so each button is off. */
  busy: boolean;
  /** The search of the add field: the hits of one query. */
  search: (query: string) => Promise<SearchHit[]>;
  /** The last read of the directory failed. */
  searchFailed?: boolean;
  /** The words under the add field. */
  fieldError: string | null;
  /** The words of a failed call that is not about the field. */
  failure: string | null;
  /** The words of a call that worked. */
  notice: string | null;
  /** The admin picked a hit: its id is the writer to add. */
  onPick: (writer: string) => void;
  onRemove: (writer: string) => void;
  /** Restrict code to the people and groups on the list (D258). */
  onRestrict?: () => void;
  /** Ask to open code to each member who can use AI Studio (D258). */
  onOpenAll?: () => void;
  /** The dialog that asks before code opens to everyone is open. */
  asking?: boolean;
  /** The admin said yes in the dialog. */
  onConfirmOpen?: () => void;
  /** The admin said no in the dialog. */
  onCancelOpen?: () => void;
  onToggle: () => void;
  onRetry: () => void;
}

/** The raised panel that every Studio section sits on (DESIGN_SYSTEM §3 `bg-card`). */
const PANEL = "rounded-xl border border-border bg-card overflow-hidden shrink-0";
const FIELD_ID = "code-right-writer";
const FIELD_ERROR_ID = "code-right-writer-error";
const SEARCH_NOTE_ID = "code-right-search-note";
const TOGGLE_ID = "code-right-toggle";
const RETRY_ID = "code-right-retry";
const RESTRICT_ID = "code-right-restrict";
/** The touch target of each control on a phone (44 px at the default density). */
const TOUCH = "max-sm:min-h-11 pointer-coarse:min-h-11";

const focusById = (id: string) => document.getElementById(id)?.focus();

export function CodeRightView(p: CodeRightViewProps) {
  return (
    <section aria-labelledby="code-right-title" className={PANEL}>
      <div className="flex flex-col gap-1 border-b border-border p-3 sm:p-4">
        <h2 id="code-right-title" className="text-sm font-medium text-foreground">Who can write code</h2>
        <p className="text-xs text-muted-foreground">
          {introLine(p.load.kind === "ready" ? p.load.setting : null)}
        </p>
      </div>
      <Body {...p} />
      {p.asking ? (
        <ConfirmDialog
          open
          title={OPEN_CONFIRM_TITLE}
          body={OPEN_CONFIRM_BODY}
          confirmLabel={OPEN_CONFIRM_LABEL}
          confirmVariant="primary"
          icon="Users"
          busy={p.busy}
          onConfirm={() => p.onConfirmOpen?.()}
          onCancel={() => p.onCancelOpen?.()}
        />
      ) : null}
    </section>
  );
}

function Body(p: CodeRightViewProps) {
  const { load } = p;
  if (load.kind === "loading") {
    return (
      <div className="flex flex-col gap-2 p-3 sm:p-4">
        <p role="status" className="text-xs text-muted-foreground">Loading who can write code...</p>
        <SkeletonRows count={2} label="Loading who can write code" />
      </div>
    );
  }
  if (load.kind === "refused") {
    return <p role="alert" className="break-words p-3 text-sm text-foreground sm:p-4">{load.words}</p>;
  }
  if (load.kind === "error") {
    return (
      <div className="flex flex-col items-start gap-2 p-3 sm:p-4">
        <p role="alert" className="break-words text-sm text-destructive">{load.words}</p>
        <Button id={RETRY_ID} variant="secondary" size="sm" className={TOUCH} onClick={p.onRetry}>Try again</Button>
      </div>
    );
  }
  const s = load.setting;
  const last = lastChangeLine(s);
  return (
    <div className="flex flex-col gap-4 p-3 sm:p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p role="status" className="min-w-0 break-words text-sm text-foreground">{switchLine(s)}</p>
        <Button
          id={TOGGLE_ID}
          type="button"
          className={TOUCH}
          variant={s.paused ? "primary" : "secondary"}
          size="sm"
          icon={s.paused ? "Play" : "Pause"}
          disabled={p.busy}
          onClick={p.onToggle}
        >
          {switchLabel(s.paused)}
        </Button>
      </div>

      {openToEveryone(s) ? (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2">
            <span className="flex min-w-0 items-center gap-2">
              <Icon name="Users" className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0">
                <span className="block break-words text-sm text-foreground">{OPEN_LABEL}</span>
                <span className="block text-xs text-muted-foreground">{OPEN_HINT}</span>
              </span>
            </span>
            <Button
              id={RESTRICT_ID}
              type="button"
              variant="secondary"
              size="sm"
              className={TOUCH}
              icon="Lock"
              disabled={p.busy}
              onClick={p.onRestrict}
            >
              {RESTRICT_LABEL}
            </Button>
          </div>
          {keptListLine(s) ? <p className="break-words text-xs text-muted-foreground">{keptListLine(s)}</p> : null}
        </div>
      ) : (
        <>
          {nobodyWrites(s) ? (
            <EmptyState
              icon="Users"
              message={canOpenAgain(s) ? EMPTY_RESTRICTED : EMPTY_LIST}
              hint={canOpenAgain(s) ? EMPTY_RESTRICTED_HINT : EMPTY_LIST_HINT}
              className="p-4"
            />
          ) : (
            <ul aria-label="Who can write code" className="flex flex-col divide-y divide-border rounded-lg border border-border">
              {s.writers.map((w) => {
                const who = writerLabel(w);
                return (
                  <li key={w} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                    <span className="flex min-w-0 items-center gap-2">
                      <Icon name={who.kind === "group" ? "Users" : "User"} className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                      <span className="min-w-0">
                        <span className="block break-words text-sm text-foreground">{who.name}</span>
                        <span className="block text-xs text-muted-foreground">{who.kind === "group" ? "Group" : "Person"}</span>
                      </span>
                    </span>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className={TOUCH}
                      icon="X"
                      aria-label={`Remove ${w}`}
                      disabled={p.busy}
                      onClick={() => p.onRemove(w)}
                    >
                      Remove
                    </Button>
                  </li>
                );
              })}
            </ul>
          )}

          <div className="flex flex-col gap-1">
            <label htmlFor={FIELD_ID} className="text-xs text-muted-foreground">Add a person or a group</label>
            <SearchPicker
              id={FIELD_ID}
              label="People and groups"
              placeholder={PICK_PLACEHOLDER}
              search={p.search}
              // A new list asks again, so a writer that was just added leaves the hits.
              searchKey={s.writers.join(",")}
              searchEmpty
              // The focus comes back after each save. Only a key, a click or Down opens the list.
              openOnFocus={false}
              value={null}
              onChange={(hit) => { if (hit && !p.busy) p.onPick(hit.id); }}
              disabled={p.busy}
              invalid={Boolean(p.fieldError)}
              describedBy={[p.fieldError ? FIELD_ERROR_ID : "", p.searchFailed ? SEARCH_NOTE_ID : ""].filter(Boolean).join(" ") || undefined}
              // The danger border and the danger focus ring (`globals.css`).
              refused={Boolean(p.fieldError)}
              className={TOUCH}
            />
            {p.fieldError ? (
              <p id={FIELD_ERROR_ID} role="alert" className="break-words text-xs text-destructive">{p.fieldError}</p>
            ) : null}
            {p.searchFailed ? (
              <p id={SEARCH_NOTE_ID} role="status" className="break-words text-xs text-muted-foreground">{SEARCH_FAILED_HINT}</p>
            ) : null}
          </div>
            {canOpenAgain(s) ? (
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="min-w-0 break-words text-xs text-muted-foreground">{RESTRICTED_LINE}</p>
                <Button type="button" variant="secondary" size="sm" className={TOUCH} icon="Users"
                  disabled={p.busy} onClick={p.onOpenAll}>
                  {OPEN_AGAIN_LABEL}
                </Button>
              </div>
            ) : null}
        </>
      )}

      {p.failure ? <p role="alert" className="break-words text-xs text-destructive">{p.failure}</p> : null}
      {p.notice ? <p role="status" className="text-xs text-muted-foreground">{p.notice}</p> : null}
      {last ? <p className="break-words text-xs text-muted-foreground">{last}</p> : null}
    </div>
  );
}

/** The card, with its state and its calls. It takes no prop: the session names the org and the admin. */
export default function CodeRightCard() {
  const [load, setLoad] = useState<CodeRightLoad>({ kind: "loading" });
  const [busy, setBusy] = useState(false);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [seq, setSeq] = useState(0);
  const [searchFailed, setSearchFailed] = useState(false);
  // The dialog that asks before code opens to every Studio member (D258).
  const [asking, setAsking] = useState(false);
  // A second Enter or click before the first call ends must not send twice (M3).
  const running = useRef(false);
  // Where the focus goes when the call or the read ends. Null: leave it.
  const focusWant = useRef<"field" | "toggle" | "restrict" | null>(null);

  useEffect(() => {
    let live = true;
    void readCodeSetting().then((r) => {
      if (!live) return;
      if (r.ok) setLoad({ kind: "ready", setting: r.data });
      else if (leavesNoControls(r.status)) setLoad({ kind: "refused", words: r.words });
      else setLoad({ kind: "error", words: r.words });
    });
    return () => { live = false; };
  }, [seq]);

  // It runs after the render that turns the controls on again.
  useEffect(() => {
    const want = focusWant.current;
    if (!want || busy || load.kind === "loading") return;
    focusWant.current = null;
    if (load.kind === "error") focusById(RETRY_ID);
    else if (load.kind === "ready") {
      // A target that this state does not draw falls back to the switch, which each state draws.
      const id = want === "toggle" ? TOGGLE_ID : want === "restrict" ? RESTRICT_ID : FIELD_ID;
      if (document.getElementById(id)) focusById(id);
      else focusById(TOGGLE_ID);
    }
  }, [busy, load]);

  const setting = load.kind === "ready" ? load.setting : null;

  /**
   * Run one call, then show the server answer. Answers true when it worked.
   * `focus` is the control that gets the focus when the call ends.
   */
  async function run(call: () => Promise<CodeReply>, focus: "field" | "toggle" | "restrict"): Promise<boolean> {
    if (running.current) return false;
    running.current = true;
    focusWant.current = focus;
    setBusy(true);
    setFailure(null);
    setFieldError(null);
    setNotice(null);
    const r = await call();
    running.current = false;
    setBusy(false);
    if (r.ok) {
      setLoad({ kind: "ready", setting: r.data });
      // The switch line says the new state itself, so a switch needs no "Saved.".
      if (r.data.changed === false) setNotice("Nothing changed. The server held that already.");
      else if (focus !== "toggle") setNotice("Saved.");
      return true;
    }
    if (leavesNoControls(r.status)) {
      setLoad({ kind: "refused", words: r.words });
      return false;
    }
    // A 412 brings the list that the server holds now. It replaces the old one.
    if (r.current) {
      setLoad({ kind: "ready", setting: r.current });
    }
    if (r.status === 422) setFieldError(r.words);
    else setFailure(r.words);
    return false;
  }

  function add(picked: string) {
    if (!setting) return;
    const check = checkWriter(picked, setting.writers);
    if (!check.ok) {
      setNotice(null);
      setFailure(null);
      setFieldError(check.message);
      focusById(FIELD_ID);
      return;
    }
    void run(() => saveCodeWriters(listAfterAdd(setting.writers, check.writer), setting), "field");
  }

  /** Restrict code to the list. It narrows access, so it runs at once. */
  function restrict() {
    if (!setting) return;
    void run(() => saveCodeWriters([...setting.writers], setting, { restricted: true }), "field");
  }

  /** Open code to each member who can use AI Studio, after the dialog. */
  function openAll() {
    setAsking(false);
    if (!setting) return;
    void run(() => saveCodeWriters([...setting.writers], setting, { restricted: false }), "restrict");
  }

  // The hits of one query. A failed read keeps the typed row, and the card says the search failed.
  const writers = setting?.writers ?? [];
  const search = (query: string) =>
    fetchDirectory(query).then(
      (entries) => {
        setSearchFailed(false);
        return writerHits(entries, query, writers);
      },
      () => {
        setSearchFailed(true);
        return writerHits([], query, writers);
      },
    );

  function remove(writer: string) {
    if (!setting) return;
    void run(() => saveCodeWriters(listAfterRemove(setting.writers, writer), setting), "field");
  }

  function toggle() {
    if (!setting) return;
    void run(setting.paused ? resumeCode : pauseCode, "toggle");
  }

  return (
    <CodeRightView
      load={load}
      busy={busy}
      search={search}
      searchFailed={searchFailed}
      fieldError={fieldError}
      failure={failure}
      notice={notice}
      onPick={add}
      onRemove={remove}
      onRestrict={restrict}
      onOpenAll={() => setAsking(true)}
      asking={asking}
      onConfirmOpen={openAll}
      onCancelOpen={() => setAsking(false)}
      onToggle={toggle}
      onRetry={() => {
        focusWant.current = "field";
        setLoad({ kind: "loading" });
        setSeq((n) => n + 1);
      }}
    />
  );
}
