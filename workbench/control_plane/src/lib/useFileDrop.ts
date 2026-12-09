"use client";

/**
 * One drop zone for files (task 5783). The chat composer and the three mail
 * composers use it, so the rules sit in one place: a drag shows the overlay
 * only when it carries a file, a folder does nothing, a leave to a child does
 * not clear the overlay, and a pasted file goes the same way as a dropped one.
 */
import { useEffect, useRef, useState } from "react";
import { hasFiles } from "@/lib/chatAttachments";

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

type Options = {
  /** False while the zone cannot take files, for example while it sends. */
  enabled: boolean;
  /** Stop the browser from opening a file that drops outside the zone. Give
   *  true while a mail composer is open, also while it sends (item 4). */
  guardWindow?: boolean;
  /** Called with the files of a drop or of a paste. */
  onFiles: (files: File[], via: "drop" | "paste") => void;
};

export function useFileDrop({ enabled, guardWindow = false, onFiles }: Options) {
  const [over, setOver] = useState(false);
  const onFilesRef = useRef(onFiles);
  useEffect(() => { onFilesRef.current = onFiles; });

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

  /** For a text box. A pasted file attaches, and pasted text stays text. */
  const onPaste = (e: React.ClipboardEvent) => {
    const cd = e.clipboardData;
    if (!enabled || !cd || !hasFiles(cd.types) || cd.getData("text/plain")) return;
    const files = filesOf(cd);
    if (files.length === 0) return;
    e.preventDefault();
    onFilesRef.current(files, "paste");
  };

  return { over: over && enabled, zoneProps, onPaste };
}
