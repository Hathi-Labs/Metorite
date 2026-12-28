"use client";

// The one dialog: for a form, and for the confirm step of a hard act.
//
// Mount it to open it: `{open && <Dialog … onClose={() => setOpen(false)} />}`.
// So each opening starts with empty fields and no old error.

import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import type { IconName } from "@/lib/icons";
import { typedMatches } from "@/lib/confirm";
import { Button, IconButton } from "./Button";
import { Field } from "./Form";
import { useModal } from "./modal";
import s from "./ui.module.css";

export type DialogAct = {
  label: string;
  icon?: IconName;
  danger?: boolean;
  /** Do the act. Return a sentence to show it as an error and stay open.
   *  Return "stay" to stay open with no error, such as to show a new key.
   *  Return null to close. */
  run: () => Promise<string | null>;
  /** Why the act cannot run yet. The button stays off, and the words show. */
  blocked?: string | null;
};

export function Dialog({
  title,
  target,
  line,
  children,
  act,
  typed,
  dirty,
  onClose,
  closeLabel,
}: {
  /** The act: "Suspend?" or "New customer". */
  title: string;
  /** The thing that the act changes. A hard act must name it. */
  target?: string;
  /** What happens, in at most ten words. */
  line?: ReactNode;
  children?: ReactNode;
  /** Absent: the dialog only shows something, and it has a Close button. */
  act?: DialogAct;
  /** The worst acts: the person types this name first. */
  typed?: string;
  /** Escape and the X must ask first, such as while a new key shows once. A form with
   *  typed text asks by itself. */
  dirty?: boolean;
  onClose: () => void;
  closeLabel?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [touched, setTouched] = useState(false);
  const [asking, setAsking] = useState(false);
  const shut = () => {
    if (!busy) onClose();
  };
  // A thing that shows once is gone for good, so the X asks too.
  const close = () => (dirty && !busy ? setAsking(true) : shut());
  // The Close button is a choice. Escape can be a slip, so it asks before it
  // drops text that a person typed.
  const ref = useModal(() => {
    if (!busy && (dirty || (children && touched))) setAsking((a) => !a);
    else shut();
  });
  const off = Boolean(act?.blocked) || (typed !== undefined && !typedMatches(name, typed));

  async function submit() {
    if (!act || busy || off || asking) return;
    setBusy(true);
    setError(null);
    let said: string | null;
    try {
      said = await act.run();
    } catch {
      said = "The act did not finish. Reload to see its result.";
    }
    setBusy(false);
    if (said === null) onClose();
    else if (said === "stay") {
      setTouched(false);
      setAsking(false);
    }
    else setError(said.trim() || "Refused, with no reason given.");
  }

  // 🔴 Enter may never run an act that nobody read. The Enter that opened the
  // dialog can repeat, or come twice, and the focus is in the first field by
  // then. And in a hard act only the button confirms, unless the person typed
  // the name of the target.
  const opened = useRef(0);
  useEffect(() => {
    opened.current = performance.now();
  }, []);
  const onEnter = (e: KeyboardEvent) => {
    // In a text area Enter is a new line, and it submits nothing.
    if (e.key !== "Enter" || (e.target as Element).tagName === "TEXTAREA") return;
    const slip = e.repeat || performance.now() - opened.current < 400;
    const field = (e.target as Element).tagName === "INPUT";
    if (slip || (field && (asking || (act?.danger && typed === undefined)))) e.preventDefault();
  };

  // The button was off during the write, so the focus fell out of the form.
  // Put it back, or the keyboard has no place after a refusal.
  useEffect(() => {
    const d = ref.current;
    const at = document.activeElement;
    if (error && d && (at === d || at === document.body)) {
      d.querySelector<HTMLElement>("button[type=submit]")?.focus();
    }
  }, [error, ref]);
  // "Keep" leaves with its question, and the focus with it.
  useEffect(() => {
    if (!asking && ref.current && document.activeElement === document.body) ref.current.focus();
  }, [asking, ref]);

  return (
    <dialog ref={ref} className={s.dialog} aria-label={target ? `${title} ${target}` : title}>
      <form
        onInput={() => setTouched(true)}
        onKeyDown={onEnter}
        onSubmit={(e) => {
          e.preventDefault();
          // A dialog inside a form of the page must not submit that form too.
          e.stopPropagation();
          void submit();
        }}
      >
        <header>
          <div>
            <h2>{title}</h2>
            {target && <span className={s["text-muted"]}>{target}</span>}
          </div>
          <IconButton icon="close" label="Close" onClick={close} />
        </header>
        {line && <p>{line}</p>}
        {children}
        {typed !== undefined && (
          <Field
            label={`Type ${typed}`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoComplete="off"
            spellCheck={false}
          />
        )}
        {error && (
          <p className={s["text-danger"]} role="alert">
            {error}
          </p>
        )}
        {asking ? (
          <footer role="alert">
            <span className={s["text-muted"]}>Discard?</span>
            <Button onClick={() => setAsking(false)}>Keep</Button>
            <Button kind="danger" onClick={shut}>
              Discard
            </Button>
          </footer>
        ) : (
        <footer>
          {act?.blocked && <span className={s["text-muted"]}>{act.blocked}</span>}
          {act ? (
            <Button type="submit" kind={act.danger ? "danger" : "main"} icon={act.icon} disabled={busy || off}>
              {act.label}
            </Button>
          ) : (
            <Button onClick={shut}>{closeLabel ?? "Close"}</Button>
          )}
        </footer>
        )}
      </form>
    </dialog>
  );
}
