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
 * An org on `STUDIO_CODE_ADMINS_ORGS` (dark, task 5540) gets the row "Admins
 * (default)" first in the list. Its Remove sends the list with
 * `admins_default: false`.
 *
 * Focus: a control is off while a call runs, so the browser drops the focus.
 * After each call the card puts it back. Add and Remove put it on the add
 * field. Pause and Resume put it on the switch button. A read that failed puts
 * it on "Try again".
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
import { fetchDirectory } from "@/lib/rooms";
import {
  pauseCode,
  readCodeSetting,
  resumeCode,
  saveCodeWriters,
  type CodeReply,
} from "@/lib/studio/codeRightApi";
import {
  ADMINS_DEFAULT_HINT,
  ADMINS_DEFAULT_LABEL,
  EMPTY_LIST,
  EMPTY_LIST_HINT,
  PICK_PLACEHOLDER,
  checkWriter,
  lastChangeLine,
  leavesNoControls,
  listAfterAdd,
  listAfterRemove,
  nobodyWrites,
  showsAdminsDefault,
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
  /** The words under the add field. */
  fieldError: string | null;
  /** The words of a failed call that is not about the field. */
  failure: string | null;
  /** The words of a call that worked. */
  notice: string | null;
  /** The admin picked a hit: its id is the writer to add. */
  onPick: (writer: string) => void;
  onRemove: (writer: string) => void;
  /** Remove the row "Admins (default)". */
  onRemoveAdmins: () => void;
  onToggle: () => void;
  onRetry: () => void;
}

/** The raised panel that every Studio section sits on (DESIGN_SYSTEM §3 `bg-card`). */
const PANEL = "rounded-xl border border-border bg-card overflow-hidden shrink-0";
const FIELD_ID = "code-right-writer";
const FIELD_ERROR_ID = "code-right-writer-error";
const TOGGLE_ID = "code-right-toggle";
const RETRY_ID = "code-right-retry";
/** The touch target of each control on a phone (44 px at the default density). */
const TOUCH = "max-sm:min-h-11 pointer-coarse:min-h-11";

const focusById = (id: string) => document.getElementById(id)?.focus();

export function CodeRightView(p: CodeRightViewProps) {
  return (
    <section aria-labelledby="code-right-title" className={PANEL}>
      <div className="flex flex-col gap-1 border-b border-border p-3 sm:p-4">
        <h2 id="code-right-title" className="text-sm font-medium text-foreground">Who can write code</h2>
        <p className="text-xs text-muted-foreground">
          A person or group on this list writes code in Studio. Every other member builds with blocks.
        </p>
      </div>
      <Body {...p} />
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

      {nobodyWrites(s) ? (
        <EmptyState icon="Users" message={EMPTY_LIST} hint={EMPTY_LIST_HINT} className="p-4" />
      ) : (
        <ul aria-label="Who can write code" className="flex flex-col divide-y divide-border rounded-lg border border-border">
          {showsAdminsDefault(s) ? (
            <li key="admins-default" className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
              <span className="flex min-w-0 items-center gap-2">
                <Icon name="ShieldCheck" className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                <span className="min-w-0">
                  <span className="block break-words text-sm text-foreground">{ADMINS_DEFAULT_LABEL}</span>
                  <span className="block text-xs text-muted-foreground">{ADMINS_DEFAULT_HINT}</span>
                </span>
              </span>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className={TOUCH}
                icon="X"
                aria-label={`Remove ${ADMINS_DEFAULT_LABEL}`}
                disabled={p.busy}
                onClick={p.onRemoveAdmins}
              >
                Remove
              </Button>
            </li>
          ) : null}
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
          value={null}
          onChange={(hit) => { if (hit && !p.busy) p.onPick(hit.id); }}
          disabled={p.busy}
          invalid={Boolean(p.fieldError)}
          describedBy={p.fieldError ? FIELD_ERROR_ID : undefined}
          // The danger border and the danger focus ring (`globals.css`).
          refused={Boolean(p.fieldError)}
          className={TOUCH}
        />
        {p.fieldError ? (
          <p id={FIELD_ERROR_ID} role="alert" className="break-words text-xs text-destructive">{p.fieldError}</p>
        ) : null}
      </div>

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
  // A second Enter or click before the first call ends must not send twice (M3).
  const running = useRef(false);
  // Where the focus goes when the call or the read ends. Null: leave it.
  const focusWant = useRef<"field" | "toggle" | null>(null);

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
    else if (load.kind === "ready") focusById(want === "toggle" ? TOGGLE_ID : FIELD_ID);
  }, [busy, load]);

  const setting = load.kind === "ready" ? load.setting : null;

  /**
   * Run one call, then show the server answer. Answers true when it worked.
   * `focus` is the control that gets the focus when the call ends.
   */
  async function run(call: () => Promise<CodeReply>, focus: "field" | "toggle"): Promise<boolean> {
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
    if (r.current) setLoad({ kind: "ready", setting: r.current });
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

  function removeAdmins() {
    if (!setting) return;
    void run(() => saveCodeWriters([...setting.writers], setting, { adminsDefault: false }), "field");
  }

  // The hits of one query. A failed read throws, and the picker shows its own words.
  const writers = setting?.writers ?? [];
  const search = (query: string) => fetchDirectory(query).then((entries) => writerHits(entries, query, writers));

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
      fieldError={fieldError}
      failure={failure}
      notice={notice}
      onPick={add}
      onRemove={remove}
      onRemoveAdmins={removeAdmins}
      onToggle={toggle}
      onRetry={() => {
        focusWant.current = "field";
        setLoad({ kind: "loading" });
        setSeq((n) => n + 1);
      }}
    />
  );
}
