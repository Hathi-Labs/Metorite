"use client";

// A panel over the end of the page, to read or edit one row while the list
// stays in place. Mount it to open it, the same as `Dialog`.

import { useEffect, useState, type ReactNode } from "react";

import { Button, IconButton } from "./Button";
import { useModal } from "./modal";
import s from "./ui.module.css";

export function Drawer({
  title,
  sub,
  children,
  foot,
  dirty,
  busy,
  onClose,
}: {
  title: string;
  sub?: ReactNode;
  children: ReactNode;
  /** The buttons: a test at the start, Save at the end. */
  foot?: ReactNode;
  /** There are changes that nobody saved. Closing then asks first. */
  dirty?: boolean;
  /** 🔴 A Save runs. Nothing closes the panel, or its later writes would go
   *  out after "Discard" and nobody would see a refusal. */
  busy?: boolean;
  onClose: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const shut = () => {
    if (busy) return;
    // A second Escape keeps the changes. Only the Discard button drops them.
    if (dirty) setAsking((a) => !a);
    else onClose();
  };
  const ref = useModal(shut, "panel");
  // The fields were off during the save, or "Keep" left with its question. So
  // the focus fell out of the panel.
  // Without it, Escape goes past our own question.
  useEffect(() => {
    if (!busy && ref.current && document.activeElement === document.body) ref.current.focus();
  }, [busy, asking, ref]);
  return (
    <dialog
      ref={ref}
      className={s.drawer}
      aria-label={title}
      // The page behind belongs to the dialog element. A press that starts and
      // ends there closes the panel. A drag out of a field does not.
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) shut();
      }}
      // 🔴 A link leaves the page. During a save the later writes would never
      // go out, and with changes on screen nobody would be asked.
      onClickCapture={(e) => {
        if (!(busy || dirty) || !(e.target as Element).closest("a")) return;
        e.preventDefault();
        if (!busy) setAsking(true);
      }}
    >
      <div className={s.drawerIn}>
        <header>
          <div>
            <h2>{title}</h2>
            {sub && <span className={s["text-muted"]}>{sub}</span>}
          </div>
          <IconButton icon="close" label="Close" onClick={shut} />
        </header>
        <div className={s.drawerBody}>{children}</div>
        {asking && dirty && !busy ? (
          <footer role="alert">
            <span>Discard changes?</span>
            <span className={s.end} />
            <Button onClick={() => setAsking(false)}>Keep</Button>
            <Button kind="danger" onClick={onClose}>
              Discard
            </Button>
          </footer>
        ) : (
          foot && <footer>{foot}</footer>
        )}
      </div>
    </dialog>
  );
}
