"use client";

/**
 * "Paste <name>" (task 5785). While the app clipboard holds a file, a draft
 * shows this one chip. A phone has no Ctrl+V for a file, so one tap attaches
 * it. The "x" clears the clipboard. The chip hides when the file is already in
 * the draft. It reads the clipboard again when another tab changes it, when
 * this tab gets focus back, and each 30 seconds, so an expired file goes.
 */
import { useEffect, useState, useSyncExternalStore } from "react";
import Icon from "@/components/Icon";
import { CLIP_EVENT, clearRef, readRef, refLabel, refToArtifact, type ClipRef } from "@/lib/appClipboard";

function subscribe(onChange: () => void): () => void {
  window.addEventListener(CLIP_EVENT, onChange);
  window.addEventListener("storage", onChange);
  window.addEventListener("focus", onChange);
  const timer = window.setInterval(onChange, 30_000);
  return () => {
    window.removeEventListener(CLIP_EVENT, onChange);
    window.removeEventListener("storage", onChange);
    window.removeEventListener("focus", onChange);
    window.clearInterval(timer);
  };
}

/** The held reference of this member. The snapshot is the reference's identity string. */
export function useClipRef(): ClipRef | null {
  const snap = useSyncExternalStore(
    subscribe,
    () => {
      const r = readRef();
      return r ? JSON.stringify(r) : "";
    },
    () => "",
  );
  const [ref, setRef] = useState<ClipRef | null>(null);
  useEffect(() => { setRef(snap ? (JSON.parse(snap) as ClipRef) : null); }, [snap]);
  return ref;
}

export function PasteRefChip({
  attachedPaths,
  onPaste,
  className = "",
}: {
  /** The `path` of each entry that the draft already holds. */
  attachedPaths: readonly string[];
  onPaste: (ref: ClipRef) => void;
  className?: string;
}) {
  const ref = useClipRef();
  if (!ref || attachedPaths.includes(refToArtifact(ref).path)) return null;
  const label = refLabel(ref);
  return (
    <div className={`flex min-w-0 ${className}`}>
    <span
      data-paste-ref=""
      className="inline-flex min-w-0 max-w-full items-center overflow-hidden rounded-md border border-primary/40 bg-primary/10 text-[11px] text-primary"
    >
      <button
        type="button"
        onClick={() => onPaste(ref)}
        aria-label={`Paste ${label}`}
        className="flex min-h-8 min-w-0 items-center gap-1 px-2 py-1 hover:bg-primary/15 tech-transition"
      >
        <Icon name="ClipboardPaste" size={12} />
        <span className="truncate">Paste {label}</span>
      </button>
      <button
        type="button"
        onClick={() => clearRef()}
        aria-label={`Clear the copied file ${label}`}
        title="Clear the copied file"
        className="flex min-h-8 items-center px-1.5 hover:bg-primary/15 tech-transition"
      >
        <Icon name="X" size={12} />
      </button>
    </span>
    </div>
  );
}
