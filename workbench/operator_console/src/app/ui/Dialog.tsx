"use client";

// The one dialog: for a form, and for the confirm step of a hard act.
//
// Mount it to open it: `{open && <Dialog … onClose={() => setOpen(false)} />}`.
// So each opening starts with empty fields and no old error.

import { useState, type ReactNode } from "react";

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
  onClose: () => void;
  closeLabel?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const shut = () => {
    if (!busy) onClose();
  };
  const ref = useModal(shut);
  const off = Boolean(act?.blocked) || (typed !== undefined && !typedMatches(name, typed));

  async function submit() {
    if (!act || busy || off) return;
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
    else if (said !== "stay") setError(said);
  }

  return (
    <dialog ref={ref} className={s.dialog} aria-label={target ? `${title} ${target}` : title}>
      <form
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
          <IconButton icon="close" label="Close" onClick={shut} />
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
      </form>
    </dialog>
  );
}
