"use client";

/**
 * One drop zone for files (task 5783). The chat composer and the three mail
 * composers use it, so the rules sit in one place: a drag shows the overlay
 * only when it carries a file, a folder does nothing, a leave to a child does
 * not clear the overlay, and a pasted file goes the same way as a dropped one.
 */
import { useEffect, useRef, useState } from "react";
import { hasFiles } from "@/lib/chatAttachments";
import { pasteIsTheRef, type ClipRef } from "@/lib/appClipboard";

export { hasFiles };

type Types = ReadonlyArray<string> | DOMStringList | undefined;

/** The files of a drop or a paste. A folder is not a file, so it is left out. */
export function filesOf(dt: DataTransfer | null | undefined): File[] {
  if (!dt) return [];
  const items = Array.from(dt.items ?? []);
  const isFolder = (i: DataTransferItem) => {
    const entry = (i as DataTransferItem & { webkitGetAsEntry?: () => { isDirectory: boolean } | null })
      .webkitGetAsEntry?.();
    return !!entry && entry.isDirectory;
  };
  if (items.length > 0 && items.some((i) => i.kind === "file")) {
    return items
      .filter((i) => i.kind === "file" && !isFolder(i))
      .map((i) => i.getAsFile())
      .filter((f): f is File => !!f);
  }
  return Array.from(dt.files ?? []);
}

/** True when a drag leaves the zone itself, and not when it moves onto a child. */
export function leavesZone(zone: Element, related: EventTarget | null): boolean {
  return !zone.contains(related as Node | null);
}

/** A drag that holds at least one file, as the types say before the drop. */
export function dragHasFiles(types: Types): boolean {
  return hasFiles(types);
}

type PasteAction = { kind: "ref"; ref: ClipRef } | { kind: "files"; files: File[] };

/**
 * What a paste does. Pasted text stays text (null), except the exact name that
 * Copy wrote while its reference is held. A file on the clipboard, with no
 * text, attaches as a file.
 */
export function pasteAction(cd: DataTransfer | null | undefined, held: ClipRef | null): PasteAction | null {
  if (!cd) return null;
  const text = cd.getData("text/plain");
  if (!hasFiles(cd.types) && text && pasteIsTheRef(text, held)) return { kind: "ref", ref: held as ClipRef };
  if (!hasFiles(cd.types) || text) return null;
  const files = filesOf(cd);
  return files.length > 0 ? { kind: "files", files } : null;
}

type Options = {
  /** False while the zone cannot take files, for example while it sends. */
  enabled: boolean;
  /** Stop the browser from opening a file that drops outside the zone. Give
   *  true while a mail composer is open, also while it sends (item 4). */
  guardWindow?: boolean;
  /** The app clipboard (task 5785). A paste with no OS file, whose text is the
   *  name that Copy wrote, attaches the held reference. Other text stays text. */
  reference?: { read: () => ClipRef | null; onRef: (ref: ClipRef) => void };
  /** Called with the files of a drop or of a paste. */
  onFiles: (files: File[], via: "drop" | "paste") => void;
};

export function useFileDrop({ enabled, guardWindow = false, reference, onFiles }: Options) {
  const [over, setOver] = useState(false);
  const onFilesRef = useRef(onFiles);
  const referenceRef = useRef(reference);
  useEffect(() => { onFilesRef.current = onFiles; referenceRef.current = reference; });

  // A drop outside the zone must not open the file in the tab (item 4).
  useEffect(() => {
    if (!guardWindow) return;
    const stop = (e: DragEvent) => {
      if (!dragHasFiles(e.dataTransfer?.types)) return;
      // A native file input fills itself from a drop: leave that alone.
      if (e.target instanceof Element && e.target.closest('input[type="file"]')) return;
      e.preventDefault();
    };
    window.addEventListener("dragover", stop);
    window.addEventListener("drop", stop);
    return () => {
      window.removeEventListener("dragover", stop);
      window.removeEventListener("drop", stop);
    };
  }, [guardWindow]);

  const zoneProps = {
    onDragOver: (e: React.DragEvent) => {
      if (!enabled || !dragHasFiles(e.dataTransfer?.types)) return;
      e.preventDefault();
      setOver(true);
    },
    onDragLeave: (e: React.DragEvent) => {
      if (leavesZone(e.currentTarget, e.relatedTarget)) setOver(false);
    },
    onDrop: (e: React.DragEvent) => {
      setOver(false);
      if (!enabled || !dragHasFiles(e.dataTransfer?.types)) return;
      e.preventDefault();
      const files = filesOf(e.dataTransfer);
      if (files.length > 0) onFilesRef.current(files, "drop");
    },
  };

  /** For a text box. A pasted file attaches, a pasted reference attaches, and
   *  pasted text stays text. */
  const onPaste = (e: React.ClipboardEvent) => {
    if (!enabled) return;
    const action = pasteAction(e.clipboardData, referenceRef.current?.read() ?? null);
    if (!action) return;
    e.preventDefault();
    if (action.kind === "ref") referenceRef.current?.onRef(action.ref);
    else onFilesRef.current(action.files, "paste");
  };

  return { over: over && enabled, zoneProps, onPaste };
}
