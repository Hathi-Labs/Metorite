"use client";

/**
 * Projects · look at an attachment without leaving the task.
 *
 * Before this, every attachment was a link that opened a new tab. That is
 * fine for a spreadsheet and wrong for the common case: a screenshot pasted
 * onto a bug, which you want to glance at beside the description you are
 * reading — not in a tab that loses the task.
 *
 * ## What it will render, and what it refuses
 *
 * `previewKind` owns that, and it is a SAFELIST for a security reason rather
 * than a design one: previewing means rendering member-uploaded bytes on this
 * origin with this session attached. `image/svg+xml` is excluded even though
 * the server calls it an image, because an SVG may carry `<script>`.
 *
 * An un-previewable file still opens this dialog. It gets the same header and
 * the same actions, and says plainly that it will download — which is a
 * better answer than a link that silently does something different depending
 * on the type.
 *
 * ## The PDF is the browser's own viewer
 *
 * An `<iframe>` pointed at the attachment URL, which works only because the
 * server now sends `Content-Disposition: inline` for safelisted types. Under
 * `attachment` the frame renders nothing at all. We do not ship a PDF
 * renderer; the browser has one.
 */

import dynamic from "next/dynamic";

import Button from "@/components/ui/Button";
import { ImageStage, SWIPE_MIN_PX, neighbours } from "@/components/ImageStage";
import Modal from "@/components/ui/Modal";

import type { AttachmentRow } from "../lib/api";
import { appViewerKind, previewKind, readableSize } from "../lib/preview";

// FORGE-W5: the app's own viewer for a sheet, a deck and a Word file. It is
// heavy, so it loads only when a member opens such a file.
const ArtifactViewerModal = dynamic(() => import("@/components/ArtifactViewerModal"), { ssr: false });

interface Props {
  /** The attachment to show. `null` closes the dialog. */
  file: AttachmentRow | null;
  onClose: () => void;
  /** Detach it from this task. The panel owns the call and the refresh. */
  onRemove?: (attachmentId: string) => void;
  busy?: boolean;
  /**
   * The pictures of one question, in order. With two or more, the viewer
   * draws Back and Next, and the arrow keys and a swipe move between them.
   */
  siblings?: readonly AttachmentRow[];
  /** Show another picture of `siblings`. */
  onNavigate?: (file: AttachmentRow) => void;
}

// The picture viewer body is shared with the chat (`@/components/ImageStage`, task 6230).
export { ImageStage, neighbours, SWIPE_MIN_PX };

export function AttachmentViewer({ file, onClose, onRemove, busy, siblings, onNavigate }: Props) {
  if (!file) return null;

  if (appViewerKind(file.name, file.mime)) {
    return (
      <ArtifactViewerModal
        sessionId=""
        entry={{
          path: file.name,
          name: file.name,
          size: file.size,
          modified_at: file.created_at ?? "",
          mime_type: file.mime || "application/octet-stream",
        }}
        downloadUrl={file.url}
        readOnly
        onClose={onClose}
      />
    );
  }

  const kind = previewKind(file.mime);
  const size = readableSize(file.size);
  const { index, total, prev, next } = neighbours(file, siblings);
  const wide = kind === "image" || kind === "document";

  return (
    <Modal
      open
      onClose={onClose}
      title={file.name}
      icon={kind === "image" ? "Image" : kind === "document" ? "FileText" : "Paperclip"}
      size={wide ? "6xl" : "lg"}
      // Nearly the whole window on a PC. On a phone the dialog fills the viewport of the Modal.
      className={wide ? "h-[92dvh] max-h-[92dvh] max-w-[96vw]! max-sm:h-full max-sm:max-h-full max-sm:max-w-full!" : ""}
      description={[total > 1 ? `Picture ${index + 1} of ${total}` : "", file.mime, size].filter(Boolean).join(" · ")}
    >
      {kind === "image" ? (
        <ImageStage file={file} prev={prev} next={next} onNavigate={onNavigate} />
      ) : kind === "document" ? (
        <div className="min-h-0 flex-1 p-3">
          <iframe
            src={file.url}
            title={file.name}
            className="h-full w-full rounded-md border border-border bg-card"
          />
        </div>
      ) : (
        <div className="p-3">
          <p className="rounded-md border border-border bg-card p-4 text-xs text-muted-foreground">
            This kind of file cannot be shown here, so Open downloads it.
            {file.mime === "image/svg+xml"
              ? " An SVG can carry a script, so it is never rendered in the app."
              : ""}
          </p>
        </div>
      )}

      <div className="flex flex-wrap justify-end gap-2 px-3 pb-3">
        {onRemove ? (
          <Button
            variant="destructive"
            size="sm"
            icon="Trash2"
            disabled={busy}
            // Detaches from THIS task. The file itself survives, which is why
            // the word is Remove and not Delete — the same wording the row
            // in the panel uses.
            title="Removes it from this task; the file itself is kept"
            onClick={() => onRemove(file.attachment_id)}
          >
            Remove
          </Button>
        ) : null}
        <Button variant="secondary" size="sm" onClick={onClose} disabled={busy}>
          Close
        </Button>
        <Button
          size="sm"
          icon="ExternalLink"
          onClick={() => window.open(file.url, "_blank", "noopener,noreferrer")}
        >
          Open
        </Button>
      </div>
    </Modal>
  );
}

export default AttachmentViewer;
