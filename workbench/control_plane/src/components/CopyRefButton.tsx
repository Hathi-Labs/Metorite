"use client";

/**
 * Copy on a file chip (task 5785). It stores a reference in the app clipboard
 * (`lib/appClipboard.ts`), writes the name to the OS clipboard as text, and
 * says "Copied <name>". A draft attaches the reference on a paste, with no
 * second upload.
 *
 * It is also keyboard-friendly: Ctrl+C or Cmd+C while the button has focus
 * does the same as the click. The label of the control names the file.
 */
import Icon from "@/components/Icon";
import { useToast } from "@/components/ui/Toast";
import { copyRef, refLabel, type ClipRef } from "@/lib/appClipboard";

async function writeOsClipboard(ref: ClipRef, imageUrl?: string): Promise<void> {
  try {
    if (typeof navigator === "undefined" || !navigator.clipboard) return;
    if (imageUrl && typeof ClipboardItem !== "undefined") {
      const res = await fetch(imageUrl);
      const blob = await res.blob();
      if (res.ok && blob.type === "image/png") {
        await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
        return;
      }
    }
    await navigator.clipboard.writeText(refLabel(ref));
  } catch {
    /* The OS clipboard is a courtesy. The app clipboard holds the reference. */
  }
}

export function CopyRefButton({
  refToCopy,
  imageUrl,
  className,
  size = 13,
}: {
  refToCopy: ClipRef;
  /** For a PNG image: the URL of its bytes, so a paste into another app works. */
  imageUrl?: string;
  className?: string;
  size?: number;
}) {
  const toast = useToast();
  const label = refLabel(refToCopy);
  const copy = () => {
    if (!copyRef(refToCopy)) {
      toast.show({ key: "app-clipboard", variant: "error", title: "Could not copy the file" });
      return;
    }
    void writeOsClipboard(refToCopy, imageUrl);
    toast.show({ key: "app-clipboard", variant: "success", title: `Copied ${label}` });
  };
  return (
    <button
      type="button"
      data-copy-ref=""
      title={`Copy ${label}`}
      aria-label={`Copy ${label}`}
      onClick={(e) => { e.stopPropagation(); copy(); }}
      onKeyDown={(e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
          e.preventDefault();
          copy();
        }
      }}
      className={className ?? "px-2 self-stretch flex items-center text-muted-foreground hover:text-foreground hover:bg-secondary/60 transition-colors flex-shrink-0"}
    >
      <Icon name="Copy" size={size} />
    </button>
  );
}
